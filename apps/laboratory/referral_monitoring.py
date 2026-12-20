from collections import defaultdict
from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q, Sum
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from apps.home.models import Referral_Criteria, SiteData
from apps.receiving.models import LaboratoryIsolate, LaboratoryReceiving, LaboratoryReferralTag
from .permissions import lab_worklist_required
from .referral_tags import can_edit_stage, referral_tag_context, replace_referral_tags
from .report_exports import export_table

# The four scheduled site groups in the supplied 2026 SUMMARY, not calendar weeks.
SITE_GROUPS = (
    ("Week 1", ("CRH", "ONP", "RTH", "ZPH", "ZMC")),
    ("Week 2", ("JLM", "NMC", "PGH", "RMC", "SLH", "STU")),
    ("Week 3", ("DMC", "EVR", "FEU", "GMH", "LCP", "MAR", "NKI")),
    ("Week 4", ("APM", "BGH", "BRH", "BRT", "CVM", "CMC", "DLS", "MMH", "VSM")),
)
RECEIPT = "accession_range__laboratory_receiving__receipt"
STAGE = LaboratoryReferralTag.Stage


def filters(request):
    try:
        year = int(request.GET.get("year", timezone.localdate().year))
        if not 1900 <= year <= 2100:
            raise ValueError
    except (TypeError, ValueError):
        year = timezone.localdate().year
    stage = request.GET.get("stage", STAGE.REFERRAL)
    if stage not in STAGE.values:
        stage = STAGE.REFERRAL
    return {
        "year": year, "stage": stage,
        "site": request.GET.get("site", "").strip()[:100],
        "organism": request.GET.get("organism", "").strip()[:20],
        "q": request.GET.get("q", "").strip()[:100],
        "tag_status": request.GET.get("tag_status", ""),
        "criterion": request.GET.get("criterion", ""),
    }


def cohort(f):
    qs = LaboratoryIsolate.objects.filter(**{RECEIPT + "__lab_date_received__year": f["year"]})
    if f["site"]:
        qs = qs.filter(**{RECEIPT + "__site__SiteCode__iexact": f["site"]})
    return qs


def site_groups(f, site_codes):
    known = {code for _, codes in SITE_GROUPS for code in codes}
    groups = [(label, [code for code in codes if not f["site"] or code.upper() == f["site"].upper()])
              for label, codes in SITE_GROUPS] if f["year"] == 2026 else []
    if f["year"] != 2026:
        known = set()
    extras = sorted({code for code in site_codes if code not in known and
                     (not f["site"] or code.upper() == f["site"].upper())})
    if extras:
        groups.append(("Other sites" if f["year"] == 2026 else "Sites", extras))
    return [(label, codes) for label, codes in groups if codes]


def summary_data(f, site_codes):
    groups = site_groups(f, site_codes)
    sites = [code for _, codes in groups for code in codes]
    receipts = LaboratoryReceiving.objects.filter(receipt__lab_date_received__year=f["year"])
    if f["site"]:
        receipts = receipts.filter(receipt__site__SiteCode__iexact=f["site"])
    totals = {row["receipt__site__SiteCode"]: row for row in receipts.values("receipt__site__SiteCode").annotate(
        received=Sum("total_isolates_received"), rejected=Sum("isolates_rejected"), accepted=Sum("isolates_accepted"))}
    rows = []
    for key, label in (("received", "Overall Received"), ("rejected", "Overall Rejected"), ("accepted", "Overall Accepted")):
        counts = [totals.get(code, {}).get(key, 0) or 0 for code in sites]
        rows.append({"label": label, "counts": counts, "total": sum(counts)})

    tags = LaboratoryReferralTag.objects.filter(isolate__in=cohort(f), stage=f["stage"])
    by_criterion = defaultdict(lambda: defaultdict(set))
    by_category = defaultdict(lambda: defaultdict(set))
    # Criterion PK is stable if report labels are edited; count distinct isolates, not tag rows.
    for criterion, category, site, isolate in tags.values_list(
            "criterion_id", "criterion__category_id", "isolate__" + RECEIPT + "__site__SiteCode", "isolate_id"):
        by_criterion[criterion][site].add(isolate)
        by_category[category][site].add(isolate)

    availability = "available_for_referral" if f["stage"] == STAGE.REFERRAL else "available_for_confirmatory"
    criteria = Referral_Criteria.objects.filter(
        Q(is_active=True, **{availability: True}) | Q(pk__in=by_criterion.keys())
    ).select_related("category", "organism").order_by("category__label", "organism__Whonet_Org_Code", "report_label", "pk")
    categories = {}
    for criterion in criteria:
        category = criterion.category
        if category.code not in categories:
            counts = [len(by_category[category.code][code]) for code in sites]
            categories[category.code] = {"label": category.label, "counts": counts, "total": sum(counts), "rows": []}
        code = criterion.organism.Whonet_Org_Code if criterion.organism else criterion.Ref_Org_Code
        counts = [len(by_criterion[criterion.pk][site]) for site in sites]
        categories[category.code]["rows"].append({
            "id": criterion.pk, "organism": (code or "").upper(),
            "label": criterion.report_label or criterion.Ref_Crit_Code or str(criterion.pk),
            "quota": criterion.annual_quota, "counts": counts, "cells": list(zip(sites, counts)), "total": sum(counts),
        })
    all_ids = defaultdict(set)
    for group in by_category.values():
        for site, ids in group.items():
            all_ids[site].update(ids)
    unique_counts = [len(all_ids[site]) for site in sites]
    return groups, sites, rows, list(categories.values()), unique_counts


@login_required
@lab_worklist_required
@require_GET
def monitoring(request):
    f = filters(request)
    tab = "classify" if request.GET.get("tab") == "classify" else "summary"
    sites = list(SiteData.objects.order_by("SiteCode").values_list("SiteCode", flat=True).distinct())
    site_codes = sorted(set(code for code in sites if code) |
                        {code for code in cohort(f).values_list(RECEIPT + "__site__SiteCode", flat=True).distinct() if code})
    context = {**f, "tab": tab, "site_codes": site_codes, "can_edit": can_edit_stage(request.user, f["stage"])}
    common = {key: f[key] for key in ("year", "stage", "site") if f[key]}
    context["common_query"] = urlencode(common)
    if tab == "summary":
        groups, columns, rows, categories, unique_counts = summary_data(f, site_codes)
        if request.GET.get("export"):
            def export_rows():
                for row in rows:
                    yield ("Receiving", "", row["label"], None, row["total"], *row["counts"])
                for category in categories:
                    yield (category["label"], "", "Distinct isolates", None, category["total"], *category["counts"])
                    for row in category["rows"]:
                        yield (category["label"], row["organism"], row["label"], row["quota"], row["total"], *row["counts"])
                yield ("All classifications", "", "Distinct isolates", None, sum(unique_counts), *unique_counts)
            return export_table(f"referral-summary-{f['year']}-{f['stage']}", request.GET["export"],
                                ["Category", "Organism", "Criterion", "Annual quota", "Total", *columns], export_rows())
        context.update(groups=groups, columns=columns, receiving_rows=rows, categories=categories,
                       unique_counts=unique_counts, unique_total=sum(unique_counts))
    else:
        qs = cohort(f).select_related("accession_range__laboratory_receiving__receipt__site").prefetch_related("referral_tags__criterion", "referral_tags__tagged_by")
        org_field = "site_organism_code" if f["stage"] == STAGE.REFERRAL else "approved_organism_code"
        if f["stage"] == STAGE.CONFIRMATORY:
            qs = qs.filter(Q(identification_source="main_lab") | Q(referral_tags__stage=STAGE.CONFIRMATORY)).distinct()
        if f["organism"]:
            if f["stage"] == STAGE.CONFIRMATORY:
                qs = qs.filter(identification_source="main_lab")
            qs = qs.filter(**{org_field + "__iexact": f["organism"]})
        if f["q"]:
            qs = qs.filter(Q(accession_number__icontains=f["q"]) | Q(accession_range__batch__bat_Batch_Code__icontains=f["q"]))
        tagged = LaboratoryReferralTag.objects.filter(stage=f["stage"])
        if f["tag_status"] == "tagged":
            qs = qs.filter(pk__in=tagged.values("isolate_id"))
        elif f["tag_status"] == "untagged":
            qs = qs.exclude(pk__in=tagged.values("isolate_id"))
        if f["criterion"].isdecimal() and len(f["criterion"]) <= 18:
            qs = qs.filter(pk__in=tagged.filter(criterion_id=int(f["criterion"])).values("isolate_id"))
        page = Paginator(qs.order_by("accession_number"), 25).get_page(request.GET.get("page"))
        context["page"] = page
        context["class_rows"] = [
            {"isolate": item, **referral_tag_context(item, f["stage"], context["can_edit"])}
            for item in page.object_list
        ]
        query = request.GET.copy()
        query.pop("page", None)
        query.pop("export", None)
        context["class_query"] = urlencode({**f, "tab": "classify", "page": page.number})
        context["page_query"] = urlencode({**f, "tab": "classify"})
        organism_qs = cohort(f)
        if f["stage"] == STAGE.CONFIRMATORY:
            organism_qs = organism_qs.filter(identification_source="main_lab")
        context["organisms"] = sorted(set(organism_qs.exclude(**{org_field: ""}).values_list(org_field, flat=True)))
    return render(request, "laboratory/referral_monitoring.html", context)


@login_required
@require_POST
@transaction.atomic
def save_monitoring_tags(request, isolate_id):
    f = filters(request)
    if not can_edit_stage(request.user, f["stage"]):
        return HttpResponseForbidden()
    isolate = get_object_or_404(cohort(f).select_for_update(), pk=isolate_id)
    try:
        replace_referral_tags(isolate, f["stage"], [value for value in request.POST.getlist("criterion") if value], request.user)
    except ValidationError as exc:
        messages.error(request, exc.messages[0])
    else:
        messages.success(request, f"Criteria saved for {isolate.accession_number}.")
    query = urlencode({**f, "tab": "classify", "page": request.GET.get("page", "1")})
    return redirect(reverse("laboratory_referral_monitoring") + "?" + query)
