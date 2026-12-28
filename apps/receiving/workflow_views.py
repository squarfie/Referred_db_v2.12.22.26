"""Unified receiving dashboard for new batch-level handoffs.

Courier intake and laboratory worksheets remain in their existing applications.
Custody transitions do not replace scientific checking or report approval.
"""
from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django import forms
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db.models import BooleanField, Case, Count, Exists, F, OuterRef, Q, Value, When
from django.http import Http404
from django.urls import reverse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.home.permissions import ROLE_ADMIN, ROLE_SECRETARIAT, ROLE_ENCODER, ROLE_LAB_ENCODER
from apps.laboratory.permissions import can_read_laboratory_receiving, can_confirm_lab_receipt
from apps.receiving.permissions import receiving_read_required
from apps.verification.models import VerificationCase
from .dashboard import handoff_queue_url
from .handoffs import (
    DESTINATION_ROLES, confirm_batch_receipt, custody_roles,
    endorse_batch, undo_batch_endorsement,
)
from .models import BatchCustody, ReferralReceipt, LaboratoryBatchHandoff
from .services import can_recall_courier_receipt

TABS = (
    ("pending", "Pending"),
    ("received", "Received"),
    ("processing", "Processing"),
    ("completed", "Completed"),
    ("all", "All Records"),
)


def visible_custodies(user):
    roles = custody_roles(user)
    records = BatchCustody.objects.select_related("batch", "endorsed_by")
    if ROLE_ADMIN in roles:
        return records
    return records.filter(
        Q(current_role__in=roles)
        | Q(pending_role__in=roles)
        | Q(events__from_role__in=roles)
        | Q(events__to_role__in=roles)
    ).distinct()


def _tab_filter(queryset, tab, user):
    roles = custody_roles(user)
    if tab == "pending":
        return queryset.exclude(pending_role="") if ROLE_ADMIN in roles else queryset.filter(pending_role__in=roles).exclude(pending_role="")
    if tab == "received":
        # A generated batch is already in its downstream data workflow.
        # Received is reserved for newly received physical courier shipments
        # that are awaiting Secretariat endorsement.
        return queryset.none()
    if tab == "processing":
        active = queryset.filter(
            pending_role=""
        ).exclude(
            Q(batch__tat_entry__tat_Status_Release="Released")
            | Q(batch__verification_cases__status="released")
        ).distinct()
        return active if ROLE_ADMIN in roles else active.filter(current_role__in=roles)
    if tab == "completed":
        # Only explicitly released records belong in the Completed tab.
        # Laboratory work completion and Head signing do not equal release.
        return queryset.filter(
            Q(batch__tat_entry__tat_Status_Release="Released")
            | Q(batch__verification_cases__status="released")
        ).distinct()
    return queryset


def visible_receipts(user):
    """Existing physical receipts, never cloned into batch custody.

    Lab Encoders receive the laboratory queue; Secretariat receives courier
    intake records. Other workflow roles see only their authorized batches.
    """
    roles = custody_roles(user)
    qs = ReferralReceipt.objects.select_related("site", "received_by", "endorsed_by")
    if ROLE_ADMIN in roles:
        return qs
    if can_read_laboratory_receiving(user):
        return qs.filter(status__in=(
            ReferralReceipt.Status.ENDORSED, ReferralReceipt.Status.LAB_RECEIVED,
        ))
    if ROLE_SECRETARIAT in roles:
        return qs
    return qs.none()


def endorseable_receipt_custodies(receipt, user):
    """Only linked batches the current user can actually endorse.

    A confirmed courier shipment may have no generated batches yet. Its
    laboratory-processing queue is not itself a transferable data batch.
    """
    roles = custody_roles(user)
    queryset = visible_custodies(user).filter(
        batch__laboratory_accession__laboratory_receiving__receipt=receipt,
        pending_role="",
    ).select_related("batch")
    if ROLE_ADMIN not in roles:
        queryset = queryset.filter(current_role__in=roles)
    return queryset.exclude(
        Q(batch__tat_entry__tat_Status_Release="Released")
        | Q(batch__verification_cases__status="released")
    ).distinct()


def visible_prebatch_handoffs(user):
    """Pre-batch custody stays linked to a real accession range."""
    roles = custody_roles(user)
    qs = LaboratoryBatchHandoff.objects.select_related(
        "accession__laboratory_receiving__receipt__site",
        "endorsed_by", "confirmed_by", "created_by",
    ).prefetch_related("accession__isolate_records")
    if ROLE_ADMIN in roles or ROLE_ENCODER in roles:
        return qs
    if ROLE_LAB_ENCODER in roles:
        return qs.filter(endorsed_by=user)
    return qs.none()


def _prebatch_tab_filter(queryset, tab, user):
    roles = custody_roles(user)
    if tab == "pending":
        return queryset.filter(status=LaboratoryBatchHandoff.Status.PENDING) if ROLE_ENCODER in roles or ROLE_ADMIN in roles else queryset.none()
    if tab == "received":
        return queryset.filter(status=LaboratoryBatchHandoff.Status.CONFIRMED) if ROLE_ENCODER in roles or ROLE_ADMIN in roles else queryset.none()
    if tab == "all":
        return queryset
    return queryset.none()


def _receipt_release_counts(receipts):
    """Use recorded release results, not lab completion, for courier progress."""
    return receipts.annotate(
        tracked_ranges=Count(
            "laboratory_receiving__accession_ranges", distinct=True
        ),
        released_ranges=Count(
            "laboratory_receiving__accession_ranges",
            filter=(
                Q(laboratory_receiving__accession_ranges__batch__tat_entry__tat_Status_Release="Released")
                | Q(laboratory_receiving__accession_ranges__batch__verification_cases__status="released")
            ),
            distinct=True,
        ),
    )


def _receipt_tab_filter(receipts, tab, user):
    roles = custody_roles(user)
    lab = can_read_laboratory_receiving(user)
    if tab == "pending":
        # Physical Laboratory receipt is the pending incoming endorsement.
        return receipts.filter(status=ReferralReceipt.Status.ENDORSED) if lab else receipts.none()
    if tab == "received":
        # An unendorsed courier delivery is in Secretariat custody.
        # Laboratory confirmation advances it to Processing, not Received.
        if ROLE_ADMIN in roles or ROLE_SECRETARIAT in roles:
            return receipts.filter(status=ReferralReceipt.Status.RECEIVED)
        return receipts.none()
    if tab == "processing":
        # A laboratory-confirmed shipment can contain multiple isolate ranges.
        # Keep it here until every generated batch is officially released.
        # If no batch has been generated, processing is still ongoing.
        return _receipt_release_counts(
            receipts.filter(status=ReferralReceipt.Status.LAB_RECEIVED)
        ).filter(Q(tracked_ranges=0) | Q(tracked_ranges__gt=F("released_ranges")))
    if tab == "completed":
        # All linked accession ranges must have an officially released batch.
        # A receipt without accession ranges is not complete.
        return _receipt_release_counts(
            receipts.filter(status=ReferralReceipt.Status.LAB_RECEIVED)
        ).filter(tracked_ranges__gt=0, tracked_ranges=F("released_ranges"))
    return receipts


@login_required
@receiving_read_required
def workflow_dashboard(request):
    """Role-scoped batch custody dashboard; original courier intake stays available."""
    tab = (request.GET.get("tab") or "pending").strip()
    # Old bookmarked Endorsed links now open the full, authorized history.
    if tab == "endorsed":
        tab = "all"
    if tab not in dict(TABS):
        tab = "pending"
    per_page_str = (request.GET.get("per_page") or "25").strip()
    per_page = int(per_page_str) if per_page_str in ("10", "25", "50") else 25
    query = (request.GET.get("q") or "").strip()
    current_year = timezone.localdate().year
    base = visible_custodies(request.user)
    physical_receipts = visible_receipts(request.user)
    prebatch_base = visible_prebatch_handoffs(request.user)
    roles = custody_roles(request.user)
    role_handoff_allowed = bool(roles - {ROLE_SECRETARIAT})
    section = "receiving"
    if role_handoff_allowed and request.GET.get("section") == "handoffs":
        section = "handoffs"
        role_rows = BatchCustody.objects.select_related("batch", "endorsed_by")
        if ROLE_ADMIN not in roles:
            role_rows = role_rows.filter(
                Q(current_role__in=roles) | Q(pending_role__in=roles)
            )
        year_sources = (role_rows.dates("batch__bat_Referral_Date", "year"),)
    else:
        year_sources = (
            base.dates("batch__bat_Referral_Date", "year"),
            physical_receipts.dates("date_received", "year"),
            prebatch_base.dates("accession__date_referred", "year"),
        )
    years = sorted(
        {value.year for source in year_sources for value in source} | {current_year},
        reverse=True,
    )
    year_param = (request.GET.get("year") or "").strip()
    selected_year = current_year
    if year_param == "all":
        selected_year = "all"
    elif year_param.isascii() and year_param.isdecimal() and int(year_param) in years:
        selected_year = int(year_param)
    if selected_year != "all":
        base = base.filter(batch__bat_Referral_Date__year=selected_year)

    # Physical courier and Bench A receipts are surfaced alongside batch
    # handoffs. A receipt exists before a downstream batch can be generated.
    receipt_base = visible_receipts(request.user)
    if selected_year != "all":
        receipt_base = receipt_base.filter(date_received__year=selected_year)
    receipt_counts = {
        key: _receipt_tab_filter(receipt_base, key, request.user).count()
        for key, _ in TABS
    }
    if selected_year != "all":
        prebatch_base = prebatch_base.filter(accession__date_referred__year=selected_year)
    prebatch_counts = {
        key: _prebatch_tab_filter(prebatch_base, key, request.user).count()
        for key, _ in TABS
    }
    prebatch_rows = _prebatch_tab_filter(prebatch_base, tab, request.user)
    if query:
        prebatch_rows = prebatch_rows.filter(
            Q(accession__laboratory_receiving__receipt__tracking_number__icontains=query)
            | Q(accession__laboratory_receiving__receipt__site__SiteCode__icontains=query)
            | Q(accession__laboratory_receiving__receipt__site__SiteName__icontains=query)
        )
    prebatch_page_obj = Paginator(
        prebatch_rows.order_by("-endorsed_at", "-pk"), per_page,
    ).get_page(request.GET.get("handoff_page"))
    for handoff in prebatch_page_obj:
        # Show the exact accessions that Raw Data creation will generate.
        # These come from LaboratoryAccession.accession_numbers, which shares
        # the same year/site/number format as the batch creation service.
        expected_accessions = handoff.accession.accession_numbers
        handoff.expected_accession_display = (
            expected_accessions[0]
            if len(expected_accessions) == 1
            else f"{expected_accessions[0]} – {expected_accessions[-1]}"
        )
        handoff.can_confirm_here = bool(
            tab == "pending"
            and (ROLE_ADMIN in roles or ROLE_ENCODER in roles)
            and (ROLE_ADMIN in roles or handoff.endorsed_by_id != request.user.pk)
        )
        handoff.can_create_here = bool(
            tab == "received" and (ROLE_ADMIN in roles or ROLE_ENCODER in roles)
        )
        handoff.can_recall_here = bool(
            tab == "all"
            and handoff.status == LaboratoryBatchHandoff.Status.PENDING
            and (ROLE_ADMIN in roles or handoff.endorsed_by_id == request.user.pk)
            and (ROLE_ADMIN in roles or ROLE_LAB_ENCODER in roles)
        )

    courier_rows = _receipt_tab_filter(receipt_base, tab, request.user)
    if query:
        courier_rows = courier_rows.filter(
            Q(tracking_number__icontains=query)
            | Q(site__SiteCode__icontains=query)
            | Q(site__SiteName__icontains=query)
        )
    courier_page_obj = Paginator(
        courier_rows.order_by("-created_at", "-pk"), per_page,
    ).get_page(request.GET.get("courier_page"))
    is_lab_receiving = can_read_laboratory_receiving(request.user)
    for receipt in courier_page_obj:
        receipt.can_confirm_unified = (
            tab == "pending"
            and is_lab_receiving
            and can_confirm_lab_receipt(request.user)
            and receipt.status == ReferralReceipt.Status.ENDORSED
        )
        # Only Secretariat (or Admin) endorses a *courier receipt* here.
        # Generated-batch handoffs belong to the owner's Role Handoffs queue.
        receipt.can_endorse_unified = bool(
            tab == "received"
            and receipt.status == ReferralReceipt.Status.RECEIVED
            and (ROLE_SECRETARIAT in roles or ROLE_ADMIN in roles)
        )
        receipt.can_recall_unified = bool(
            can_recall_courier_receipt(receipt, request.user)
        )
    counts = {
        key: _tab_filter(base, key, request.user).count() + receipt_counts[key] + prebatch_counts[key]
        for key, _ in TABS
    }
    rows = _tab_filter(base, tab, request.user)
    if query:
        rows = rows.filter(
            Q(batch__bat_Batch_Code__icontains=query)
            | Q(batch__bat_SiteCode__icontains=query)
            | Q(batch__bat_RefNo__icontains=query)
        )
    page_obj = Paginator(rows.order_by("-updated_at", "-pk"), per_page).get_page(request.GET.get("page"))
    # Render an undo action inline beside a pending generated-batch endorsement.
    # Other custody transitions remain in the role-owned handoff workspace.
    for custody in page_obj:
        custody.can_recall_inline = bool(
            custody.pending_role
            and (ROLE_ADMIN in roles or custody.endorsed_by_id == request.user.pk)
        )

    role_page_obj = None
    handoff_category = request.GET.get("category", "all")
    if handoff_category not in ("all", "ready", "endorsed"):
        handoff_category = "all"
    if section == "handoffs":
        role_rows = role_rows.select_related("batch__laboratory_accession__laboratory_receiving__receipt").annotate(
            verification_released=Exists(VerificationCase.objects.filter(
                final_batch_id=OuterRef("batch_id"), status=VerificationCase.STATUS_RELEASED,
            )),
        )
        if selected_year != "all":
            role_rows = role_rows.filter(batch__bat_Referral_Date__year=selected_year)
        if query:
            role_rows = role_rows.filter(
                Q(batch__bat_Batch_Code__icontains=query)
                | Q(batch__bat_SiteCode__icontains=query)
                | Q(batch__bat_RefNo__icontains=query)
            )
        ready_for_endorsement = Q(pending_role="", verification_released=False) & ~Q(
            batch__tat_entry__tat_Status_Release="Released"
        )
        if ROLE_ADMIN not in roles:
            ready_for_endorsement &= Q(current_role__in=roles) & ~Q(current_role=ROLE_SECRETARIAT)
        role_rows = role_rows.annotate(can_endorse_here=Case(
            When(ready_for_endorsement, then=Value(True)),
            default=Value(False),
            output_field=BooleanField(),
        ))
        if handoff_category == "ready":
            role_rows = role_rows.filter(can_endorse_here=True)
        elif handoff_category == "endorsed":
            role_rows = role_rows.exclude(pending_role="")
        role_page_obj = Paginator(role_rows.order_by("-updated_at", "-pk"), per_page).get_page(
            request.GET.get("role_page")
        )
        for item in role_page_obj:
            item.can_confirm_here = bool(
                item.pending_role and (
                    ROLE_ADMIN in roles or (
                        item.pending_role in roles and item.endorsed_by_id != request.user.pk
                    )
                )
            )
            item.can_recall_here = bool(
                item.pending_role and (
                    ROLE_ADMIN in roles or item.endorsed_by_id == request.user.pk
                )
            )

    queue_filters = {"section": "handoffs", "year": selected_year, "per_page": per_page, "q": query}
    return render(request, "receiving/workflow_dashboard.html", {
        "section": section,
        "role_handoff_allowed": role_handoff_allowed,
        "role_page_obj": role_page_obj,
        "handoff_category": handoff_category,
        "handoff_tab_filters": urlencode(queue_filters),
        "handoff_filters": urlencode(
            {**queue_filters, "category": handoff_category} if handoff_category != "all" else queue_filters
        ),
        "page_obj": page_obj,
        "courier_page_obj": courier_page_obj,
        "prebatch_page_obj": prebatch_page_obj,
        "prebatch_count": prebatch_page_obj.paginator.count,
        "courier_count": courier_page_obj.paginator.count,
        "is_lab_receiving": is_lab_receiving,
        "can_create_receipt": bool(request.user.is_authenticated),
        "tabs": [{"key": key, "label": label, "count": counts[key], "active": key == tab} for key, label in TABS],
        "active_tab": tab,
        "active_tab_label": dict(TABS)[tab],
        "q": query,
        "per_page": per_page,
        "allowed_page_sizes": (10, 25, 50),
        "selected_year": selected_year,
        "available_years": years,
        "destination_roles": DESTINATION_ROLES,
        "is_admin": ROLE_ADMIN in roles,
    })


HISTORY_PAGE_SIZES = ("10", "25", "50")


def _history_page_size(request):
    value = request.GET.get("per_page", "25")
    return int(value) if value in HISTORY_PAGE_SIZES else 25


@login_required
@receiving_read_required
def tracking_history_index(request):
    """Read-only directory across all batches, regardless of custody role."""
    query = (request.GET.get("q") or "").strip()[:120]
    receipt_date = "batch__laboratory_accession__laboratory_receiving__receipt__date_received"
    records = BatchCustody.objects.select_related(
        "batch__laboratory_accession__laboratory_receiving__receipt"
    ).order_by(
        F(receipt_date).desc(nulls_last=True), "-batch__bat_Date_of_Entry", "-batch_id"
    )
    if query:
        records = records.filter(
            Q(batch__bat_Batch_Code__icontains=query)
            | Q(batch__bat_Batch_Name__icontains=query)
            | Q(batch__bat_SiteCode__icontains=query)
            | Q(batch__bat_RefNo__icontains=query)
        )
    date_form = TrackingHistoryDateRange(request.GET or None)
    if date_form.is_valid():
        start, end = (date_form.cleaned_data[key] for key in ("received_from", "received_to"))
        if start:
            records = records.filter(**{f"{receipt_date}__gte": start})
        if end:
            records = records.filter(**{f"{receipt_date}__lte": end})
        if request.GET.get("download") == "xlsx":
            if start and end:
                from .history_export import history_workbook
                return history_workbook(records, start, end)
            date_form.add_error(None, "Enter both dates to download an Excel history log.")
    page_obj = Paginator(records, _history_page_size(request)).get_page(request.GET.get("page"))
    query_params = request.GET.copy()
    for key in ("page", "download"):
        query_params.pop(key, None)
    return render(request, "receiving/tracking_history_index.html", {
        "page_obj": page_obj, "q": query, "date_form": date_form,
        "history_query": query_params.urlencode(),
    })


@login_required
@receiving_read_required
def workflow_detail(request, batch_id):
    # Tracking history is read-only and shared with every authenticated role.
    # Do not use visible_custodies(): that queryset is for actionable role queues.
    custody = get_object_or_404(
        BatchCustody.objects.select_related("batch"), batch_id=batch_id
    )
    from .activity import batch_full_activity
    all_activity = batch_full_activity(custody.batch)
    categories = [
        ("all", "All activity"), ("Receiving", "Receiving"),
        ("Bench A", "Bench A"), ("Main Laboratory", "Main Laboratory"),
        ("Laboratory", "Laboratory"), ("Biobank", "Biobank"),
        ("DMU Handoff", "DMU Handoff"), ("Custody", "Custody"),
        ("Raw Data", "Raw Data"), ("Final Data", "Final Data"),
        ("Verification", "Verification"),
    ]
    requested_source = request.GET.get("source", "all")
    valid_sources = {value for value, _ in categories}
    source = requested_source if requested_source in valid_sources else "all"
    activity = (
        all_activity if source == "all"
        else [event for event in all_activity if event["source"] == source]
    )
    event_counts = {
        value: (len(all_activity) if value == "all"
                else sum(event["source"] == value for event in all_activity))
        for value, _ in categories
    }
    source_filters = [
        {"value": value, "label": label, "count": event_counts[value]}
        for value, label in categories if value == "all" or event_counts[value]
    ]
    linked_accession = getattr(custody.batch, "laboratory_accession", None)
    receipt = linked_accession.laboratory_receiving.receipt if linked_accession else None
    query = request.GET.get("q", "").strip()[:120]
    selected_activity = request.GET.get("activity", "")
    activity_options = sorted({event["label"] for event in activity})
    if selected_activity not in activity_options:
        selected_activity = ""
    reference = custody.batch.bat_Batch_Code or custody.batch.bat_Batch_Name
    activity = [
        event for event in activity
        if (not selected_activity or event["label"] == selected_activity)
        and (not query or query.casefold() in " ".join((
            reference or "", event["label"], event["source"], event["description"] or "",
            (event["actor"].get_full_name() + " " + event["actor"].get_username()) if event["actor"] else "",
            receipt.tracking_number if receipt else "",
        )).casefold())
    ]
    page_obj = Paginator(list(reversed(activity)), _history_page_size(request)).get_page(request.GET.get("page"))
    navigation = request.GET.copy()
    navigation.pop("page", None)
    return render(request, "receiving/workflow_detail.html", {
        "custody": custody, "activity": activity,
        "source_filters": source_filters, "selected_source": source,
        "total_events": len(all_activity), "receipt": receipt,
        "event_page": page_obj, "history_query": navigation.urlencode(),
        "activity_options": activity_options, "selected_activity": selected_activity,
        "q": query, "reference": reference,
        "history_export_url": reverse("receiving_tracking_history_index"),
        "history_reset_query": urlencode({
            key: value for key, value in navigation.items()
            if key not in {"q", "activity", "source"}
        }),
        "history_return_params": [
            (key, value) for key, value in navigation.items()
            if key not in {"q", "activity", "source", "per_page"}
        ],
        "handoff_return_url": (
            handoff_queue_url(request.GET) if request.GET.get("section") == "handoffs" else ""
        ),
    })


class TrackingHistoryDateRange(forms.Form):
    received_from = forms.DateField(required=False, label="Received from", widget=forms.DateInput(attrs={"type": "date", "class": "form-control"}, format="%Y-%m-%d"))
    received_to = forms.DateField(required=False, label="Received through", widget=forms.DateInput(attrs={"type": "date", "class": "form-control"}, format="%Y-%m-%d"))

    def clean(self):
        values = super().clean()
        start, end = values.get("received_from"), values.get("received_to")
        if start and end and start > end:
            self.add_error("received_to", "Enter a date on or after the start date.")
        return values



@login_required
@receiving_read_required
def role_handoffs(request):
    """Action worklist for generated-batch custody, separate from intake."""
    roles = custody_roles(request.user)
    if not (roles - {ROLE_SECRETARIAT}):
        raise PermissionDenied("Your role does not handle generated-batch custody.")
    rows = visible_custodies(request.user).filter(
        Q(current_role__in=roles) | Q(pending_role__in=roles)
    ).select_related("batch", "endorsed_by").order_by("-updated_at", "-pk").distinct()
    if ROLE_ADMIN in roles:
        rows = BatchCustody.objects.select_related(
            "batch", "endorsed_by",
        ).order_by("-updated_at", "-pk")
    page_obj = Paginator(rows, 25).get_page(request.GET.get("page"))
    for custody in page_obj:
        # Evaluate permission for each row in the view; no client-side assumptions.
        custody.can_confirm_here = bool(
            custody.pending_role and
            (ROLE_ADMIN in roles or (
                custody.pending_role in roles and custody.endorsed_by_id != request.user.pk
            ))
        )
        custody.can_recall_here = bool(
            custody.pending_role and
            (ROLE_ADMIN in roles or custody.endorsed_by_id == request.user.pk)
        )
    return render(request, "receiving/role_handoffs.html", {
        "page_obj": page_obj,
        "destination_roles": DESTINATION_ROLES,
    })


@login_required
@receiving_read_required
def role_handoff_detail(request, batch_id):
    """Keep bookmarked handoff links working after retiring the action page."""
    roles = custody_roles(request.user)
    if not (roles - {ROLE_SECRETARIAT}):
        raise PermissionDenied("Your role does not handle generated-batch custody.")
    custody = get_object_or_404(
        visible_custodies(request.user).select_related(
            "batch__laboratory_accession__laboratory_receiving__receipt"
        ),
        batch_id=batch_id,
    )
    if ROLE_ADMIN not in roles and custody.current_role == ROLE_SECRETARIAT:
        raise PermissionDenied("Secretariat endorsements belong to courier intake.")
    accession = getattr(custody.batch, "laboratory_accession", None)
    if accession is not None:
        receipt = accession.laboratory_receiving.receipt
        target = reverse("receiving_detail", kwargs={"receiving_id": receipt.receiving_id})
    else:
        target = reverse("receiving_workflow_detail", kwargs={"batch_id": batch_id})
    params = request.GET.copy()
    params["section"] = "handoffs"
    return redirect(f"{target}?{params.urlencode()}")


def _transition(request, batch_id, action):
    get_object_or_404(visible_custodies(request.user), batch_id=batch_id)
    return_filters = request.GET.copy()
    try:
        if action == "endorse":
            destination_role = (request.POST.get("destination_role") or "").strip()
            endorse_batch(
                batch_id=batch_id, user=request.user, destination_role=destination_role,
                remarks=(request.POST.get("remarks") or "").strip(),
            )
            messages.success(request, "Batch endorsed. The recipient must confirm receipt.")
            if return_filters.get("category") == "ready":
                return_filters["category"] = "endorsed"
                return_filters.pop("role_page", None)
        elif action == "confirm":
            confirm_batch_receipt(batch_id=batch_id, user=request.user)
            messages.success(request, "Receipt confirmed.")
        elif action == "undo":
            undo_batch_endorsement(
                batch_id=batch_id, user=request.user,
                remarks=(request.POST.get("remarks") or "").strip(),
            )
            messages.success(request, "Unconfirmed endorsement recalled.")
            if return_filters.get("category") == "endorsed":
                return_filters["category"] = "ready"
                return_filters.pop("role_page", None)
        else:
            raise Http404
    except ValidationError as exc:
        messages.error(request, "; ".join(exc.messages))
    # PermissionDenied intentionally returns HTTP 403.
    if request.POST.get("next") == "receiving_handoffs":
        return redirect(handoff_queue_url(return_filters))
    if request.POST.get("next") == "receiving":
        return redirect(f"{reverse('receiving_workflow_dashboard')}?tab=all")
    detail_url = reverse("receiving_role_handoff_detail", kwargs={"batch_id": batch_id})
    query = request.GET.urlencode()
    return redirect(f"{detail_url}?{query}" if query else detail_url)


@login_required
@receiving_read_required
@require_POST
def workflow_endorse(request, batch_id):
    return _transition(request, batch_id, "endorse")


@login_required
@receiving_read_required
@require_POST
def workflow_confirm(request, batch_id):
    return _transition(request, batch_id, "confirm")


@login_required
@receiving_read_required
@require_POST
def workflow_undo(request, batch_id):
    return _transition(request, batch_id, "undo")
