from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Q
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.home.models import Referral_Criteria
from apps.receiving.models import LaboratoryIsolate, LaboratoryReferralTag, ReceivingEvent
from .navigation import detail_url
from .permissions import can_access_main_lab, can_review_id_results


def stage_organism(isolate, stage):
    if stage == LaboratoryReferralTag.Stage.REFERRAL:
        return isolate.site_organism_code
    if isolate.identification_source == "main_lab":
        return isolate.approved_organism_code
    return ""


def matching_criteria(isolate, stage):
    code = stage_organism(isolate, stage)
    if not code:
        return Referral_Criteria.objects.none()
    availability = ("available_for_referral" if stage == LaboratoryReferralTag.Stage.REFERRAL
                    else "available_for_confirmatory")
    return Referral_Criteria.objects.filter(
        Q(organism__Whonet_Org_Code__iexact=code)
        | Q(organism__isnull=True, Ref_Org_Code__iexact=code),
        is_active=True, **{availability: True},
    ).select_related("category").order_by("category", "report_label", "Ref_Crit_Code")


def referral_tag_context(isolate, stage, can_edit):
    tags = {tag.stage: tag for tag in isolate.referral_tags.all()}
    choices = list(matching_criteria(isolate, stage))
    saved = tags.get(stage)
    return {
        "tagging_stage": stage,
        "tagging_stage_title": LaboratoryReferralTag.Stage(stage).label,
        "tagging_organism_code": stage_organism(isolate, stage),
        "tagging_choices": choices,
        "saved_referral_tag": saved,
        "saved_tag_available": saved and any(item.pk == saved.criterion_id for item in choices),
        "other_referral_tag": next((tag for key, tag in tags.items() if key != stage), None),
        "can_edit_referral_tag": can_edit,
    }


@login_required
@require_POST
@transaction.atomic
def save_referral_tag(request, isolate_id, stage):
    if stage not in LaboratoryReferralTag.Stage.values:
        return HttpResponseForbidden()
    confirmatory = stage == LaboratoryReferralTag.Stage.CONFIRMATORY
    allowed = can_access_main_lab(request.user) if confirmatory else can_review_id_results(request.user)
    if not allowed:
        return HttpResponseForbidden()
    isolate = get_object_or_404(LaboratoryIsolate.objects.select_for_update(), pk=isolate_id)
    destination = detail_url(request, isolate_id, main_lab=confirmatory)
    old = isolate.referral_tags.filter(stage=stage).first()
    selection = request.POST.get("criterion", "").strip()
    if selection:
        if not selection.isdecimal():
            messages.error(request, "Select a valid referral criterion.")
            return redirect(destination)
        if old and old.criterion_id == int(selection):
            return redirect(destination)
        criterion = matching_criteria(isolate, stage).filter(pk=selection).first()
        if criterion is None:
            messages.error(request, "This criterion is unavailable for the organism or tagging stage.")
            return redirect(destination)
        saved, _ = LaboratoryReferralTag.objects.update_or_create(
            isolate=isolate, stage=stage,
            defaults={
                "criterion": criterion, "organism_code": stage_organism(isolate, stage),
                "criterion_code": criterion.Ref_Crit_Code or "",
                "report_label": criterion.report_label or criterion.Ref_Crit_Code or "",
                "tagged_by": request.user, "tagged_at": timezone.now(),
            },
        )
        new_label = f"{saved.organism_code}: {saved.criterion_code} — {saved.report_label}"
    elif old:
        old.delete()
        new_label = "Not tagged"
    else:
        return redirect(destination)
    previous_label = f"{old.organism_code}: {old.criterion_code} — {old.report_label}" if old else "Not tagged"
    ReceivingEvent.objects.create(
        receipt=isolate.accession_range.laboratory_receiving.receipt,
        event_type=ReceivingEvent.EventType.CORRECTED, performed_by=request.user,
        remarks=f"{LaboratoryReferralTag.Stage(stage).label} tag for {isolate.accession_number}: {previous_label} → {new_label}",
    )
    messages.success(request, "Referral criterion tag saved.")
    return redirect(destination)
