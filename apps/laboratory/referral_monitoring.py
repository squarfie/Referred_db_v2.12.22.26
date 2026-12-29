from collections import defaultdict
from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Q, Sum
from django.db.models.functions import Upper, Trim
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from apps.home.models import Referral_Criteria, SiteData
from apps.receiving.models import LaboratoryIsolate, LaboratoryReceiving, LaboratoryReferralTag, ReceivingEvent
from .permissions import lab_worklist_required
from .referral_tags import can_edit_stage, organism_criteria, referral_tag_context, replace_referral_tags
from .report_exports import export_table
from .pan_s import automatic_pan_s, raw_cohort
from .panel_count_edits import save_panel_count_changes
from .criterion_dates import effective_manual_tags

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
    week = request.GET.get("week", "")
    if year != 2026 or week not in {label for label, _ in SITE_GROUPS} | {"Other sites"}:
        week = ""
    page_size = request.GET.get('page_size', '25')
    page_size = int(page_size) if page_size in ('25', '50', '100') else 25
    return {
        "year": year, "stage": stage, "week": week,
        "site": request.GET.get("site", "").strip()[:100],
        "organism": request.GET.get("organism", "").strip()[:20],
        "q": request.GET.get("q", "").strip()[:100],
        "tag_status": request.GET.get("tag_status", ""),
        "automatic_rule": request.GET.get("automatic_rule", "").strip()[:60],
        "criterion": request.GET.get("criterion", ""),
        "category": request.GET.get("category", "").strip()[:100],
        "open_card": request.GET.get("open_card", "").strip()[:40],
        'page_size': page_size,
    }


def restrict_week(qs, f, site_field):
    week = f.get("week")
    if f["year"] != 2026 or not week:
        return qs
    if week == "Other sites":
        return qs.exclude(**{site_field + "__in": [code for _, codes in SITE_GROUPS for code in codes]})
    codes = dict(SITE_GROUPS).get(week)
    return qs.filter(**{site_field + "__in": codes}) if codes else qs


def cohort(f):
    qs = LaboratoryIsolate.objects.filter(**{RECEIPT + "__lab_date_received__year": f["year"]})
    if f["site"]:
        qs = qs.filter(**{RECEIPT + "__site__SiteCode__iexact": f["site"]})
    return restrict_week(qs, f, RECEIPT + "__site__SiteCode")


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
    return [(label, codes) for label, codes in groups
            if codes and (not f.get("week") or label == f["week"])]


def summary_data(f, site_codes):
    auto_rows, auto_records = automatic_pan_s(f)
    organism_field = 'Site_Org' if f['stage'] == STAGE.REFERRAL else 'ars_OrgCode'
    inventory_counts = list(raw_cohort(f).annotate(inventory_organism=Upper(Trim(organism_field)))
                            .order_by().values('monitoring_site', 'inventory_organism').annotate(total=Count('pk')))
    site_codes = set(site_codes) | {record['site'] for record in auto_records} | {row['monitoring_site'] for row in inventory_counts}
    groups = site_groups(f, site_codes)
    sites = [code for _, codes in groups for code in codes]
    receipts = LaboratoryReceiving.objects.filter(receipt__lab_date_received__year=f["year"])
    if f["site"]:
        receipts = receipts.filter(receipt__site__SiteCode__iexact=f["site"])
    receipts = restrict_week(receipts, f, "receipt__site__SiteCode")
    totals = {row["receipt__site__SiteCode"]: row for row in receipts.values("receipt__site__SiteCode").annotate(
        received=Sum("total_isolates_received"), rejected=Sum("isolates_rejected"), accepted=Sum("isolates_accepted"))}
    rows = []
    for key, label in (("received", "Overall Received"), ("rejected", "Overall Rejected"), ("accepted", "Overall Accepted")):
        counts = [totals.get(code, {}).get(key, 0) or 0 for code in sites]
        rows.append({"label": label, "counts": counts, "total": sum(counts)})

    # Raw Data includes historical encoded isolates without receiving records.
    raw_by_site = defaultdict(int)
    for item in inventory_counts:
        raw_by_site[item["monitoring_site"]] += item["total"]
    raw_counts = [raw_by_site[code] for code in sites]
    rows.append({"label": "Total Raw Data Isolates", "counts": raw_counts,
                 "total": sum(raw_counts), "export_category": "Raw Data",
                 "raw_inventory": True})

    site_field = RECEIPT + "__site__SiteCode"
    manual_by_site = dict(cohort(f).filter(for_n439=True).order_by().values(site_field)
                          .annotate(total=Count("pk")).values_list(site_field, "total"))
    manual_counts = [manual_by_site.get(code, 0) for code in sites]
    rows.append({"label": "FOR N439 - Tagged Isolates", "counts": manual_counts,
                 "total": sum(manual_counts), "export_category": "N439"})

    tags = LaboratoryReferralTag.objects.filter(isolate__in=cohort(f), stage=f["stage"], criterion__antibiotic_panel__isnull=True)
    by_criterion = defaultdict(lambda: defaultdict(set))
    tags = effective_manual_tags(tags)
    by_category = defaultdict(lambda: defaultdict(set))
    # Criterion PK is stable if report labels are edited; count distinct isolates, not tag rows.
    for criterion, category, site, isolate in tags.values_list(
            "criterion_id", "criterion__category_id", "isolate__" + RECEIPT + "__site__SiteCode", "isolate_id"):
        by_criterion[criterion][site].add(isolate)
        by_category[category][site].add(isolate)

    availability = "available_for_referral" if f["stage"] == STAGE.REFERRAL else "available_for_confirmatory"
    criteria = Referral_Criteria.objects.filter(
        Q(is_active=True, **{availability: True}) | Q(pk__in=by_criterion.keys())
    ).filter(antibiotic_panel__isnull=True).select_related("category", "organism").order_by("category__label", "organism__Whonet_Org_Code", "report_label", "pk")
    inventory_by_org = defaultdict(lambda: defaultdict(int))
    for count in inventory_counts:
        inventory_by_org[count['inventory_organism'] or 'Not encoded'][count['monitoring_site']] += count['total']
    inventory_rows = []
    for code, counts_by_site in sorted(inventory_by_org.items()):
        counts = [counts_by_site[site] for site in sites]
        inventory_rows.append({'id': 'raw:' + code, 'organism': code, 'label': 'Site ID' if f['stage'] == STAGE.REFERRAL else 'Main Lab ID',
                               'quota': None, 'counts': counts, 'total': sum(counts)})
    inventory_totals = [sum(row['counts'][index] for row in inventory_rows) for index in range(len(sites))]
    categories = {}
    for criterion in criteria:
        category = criterion.category
        if category.code not in categories:
            counts = [len(by_category[category.code][code]) for code in sites]
            categories[category.code] = {"id": category.code, "label": category.label, "counts": counts, "total": sum(counts), "rows": []}
        code = criterion.organism.Whonet_Org_Code if criterion.organism else criterion.Ref_Org_Code
        counts = [len(by_criterion[criterion.pk][site]) for site in sites]
        categories[category.code]["rows"].append({
            "id": criterion.pk, "organism": (code or "").upper(),
            "label": criterion.report_label or criterion.Ref_Crit_Code or str(criterion.pk),
            "quota": criterion.annual_quota, "quota_period": criterion.quota_period,
            "counts": counts, "cells": list(zip(sites, counts)), "total": sum(counts),
        })
    all_ids = defaultdict(set)
    for group in by_category.values():
        for site, ids in group.items():
            all_ids[site].update(ids)
    unique_counts = [len(all_ids[site]) for site in sites]
    if auto_rows:
        automatic = {'id': 'automatic_pan_s', 'label': 'Automatic panel-based criteria', 'automatic': True,
                     'rows': auto_rows}
        for row in auto_rows:
            row['counts'] = [len(row['by_site'].get(site, ())) for site in sites]
            row['cells'] = list(zip(sites, row['counts']))
            row['total'] = sum(row['counts'])
        automatic['counts'] = [len({record['id'] for record in auto_records if record['site'] == site}) for site in sites]
        automatic['total'] = sum(automatic['counts'])
        categories['automatic_pan_s'] = automatic
    categories['raw_inventory'] = {'id': 'raw_inventory', 'label': 'Raw organism inventory', 'raw_inventory': True,
                                   'automatic': False, 'rows': inventory_rows, 'counts': inventory_totals,
                                   'total': sum(inventory_totals)}
    return groups, sites, rows, list(categories.values()), unique_counts


def classification_matrix(class_rows, stage):
    """Expose configured criteria for the page's organisms, not invented classifications."""
    columns = {}
    availability = "available_for_referral" if stage == STAGE.REFERRAL else "available_for_confirmatory"
    by_code = {}
    for row in class_rows:
        code = row["tagging_organism_code"].strip().lower()
        if code not in by_code:
            by_code[code] = list(organism_criteria(code))
        configured = {item.pk: item for item in by_code[code]}
        columns.update(configured)
        for tag in row["saved_referral_tags"]:
            columns[tag.criterion_id] = tag.criterion
        row["configured"] = configured
        row["can_save"] = bool(row["tagging_choice_ids"] or row["saved_tag_ids"])
        if not code:
            row["criterion_status"] = "No organism identification for this stage."
        elif not configured:
            row["criterion_status"] = f"No referral criteria configured for {code.upper()}."
        elif not row["tagging_choice_ids"]:
            row["criterion_status"] = f"Criteria for {code.upper()} are inactive or not enabled for this stage."
        else:
            row["criterion_status"] = ""
        row["original_ids"] = ",".join(str(pk) for pk in sorted(row["saved_tag_ids"]))

    # Show every active criterion for the selected stage, even when the current
    # page has no matching organism. New configured categories then get their own
    # card immediately. Keep historical (and matching inactive) columns above.
    columns.update({item.pk: item for item in Referral_Criteria.objects.filter(
        is_active=True, antibiotic_panel__isnull=True, **{availability: True}
    ).select_related("category", "organism")})

    def column_code(item):
        return ((item.organism.Whonet_Org_Code if item.organism_id else item.Ref_Org_Code) or "").strip().upper()

    matrix_columns = [
        {"id": item.pk, "organism": column_code(item),
         "label": item.report_label or item.Ref_Crit_Code or str(item.pk),
         "code": item.Ref_Crit_Code, "category": item.category.label,
         "category_id": item.category_id,
         "total": sum(item.pk in row["saved_tag_ids"] for row in class_rows)}
        for item in sorted(columns.values(), key=lambda item: (
            item.category.label.casefold(), item.category_id, column_code(item),
            item.report_label or item.Ref_Crit_Code or "", item.pk))
    ]
    for row in class_rows:
        row["cells"] = []
        for col in matrix_columns:
            pk = col["id"]
            checked = pk in row["saved_tag_ids"]
            eligible = pk in row["tagging_choice_ids"]
            reason = ""
            if checked and not eligible:
                reason = "Saved criterion no longer available; untick to remove."
            elif pk in row["configured"] and not eligible:
                item = row["configured"][pk]
                reason = "Inactive criterion" if not item.is_active else (
                    "Not enabled for this stage" if not getattr(item, availability) else "Criterion unavailable")
            elif not eligible:
                reason = "Not applicable to this organism."
            row["cells"].append({"id": pk, "checked": checked, "eligible": eligible,
                                 "editable": eligible or checked, "reason": reason,
                                 "label": col["label"]})
    return matrix_columns


def classification_cards(columns, class_rows):
    """Partition the matrix into category cards without duplicating inputs.

    Every card uses the same paginated isolates and the same criterion IDs.
    A category total counts distinct isolates, not checked criteria.
    """
    categories = {}
    for col in columns:
        group = categories.setdefault(col["category_id"], {
            "id": col["category_id"], "label": col["category"], "columns": [],
            "rows": [], "total": 0,
        })
        group["columns"].append(col)
    for group in categories.values():
        ids = {col["id"] for col in group["columns"]}
        group["colspan"] = len(ids) + 5
        for row in class_rows:
            cells = [cell for cell in row["cells"] if cell["id"] in ids]
            saved = [tag for tag in row["saved_referral_tags"] if tag.criterion_id in ids]
            unavailable = any(tag.criterion_id in ids for tag in row["unavailable_tags"])
            group["rows"].append({
                "isolate": row["isolate"], "cells": cells,
                "saved_referral_tags": saved, "unavailable_tags": unavailable,
                "has_eligible": any(cell["eligible"] for cell in cells),
                "criterion_status": row["criterion_status"],
            })
            group["total"] += bool(saved)
    return list(categories.values())


@login_required
@lab_worklist_required
@require_GET
def monitoring(request):
    f = filters(request)
    if request.GET.get('tab') == 'pan_s':
        _, records = automatic_pan_s(f)
        panel = request.GET.get('panel', '')
        rule = request.GET.get('rule', '')
        if rule:
            records = [record for record in records if record['rule_id'] == rule]
        if panel:
            records = [record for record in records if str(record['panel_id']) == panel]
        records.sort(key=lambda record: (record['site'], record['accession']))
        page = Paginator(records, 50).get_page(request.GET.get('page'))
        params = {key: f[key] for key in ('year', 'stage', 'site', 'week') if f[key]}
        return render(request, 'laboratory/pan_s_detail.html', {
            'page': page, 'year': f['year'], 'stage': f['stage'],
            'back_url': '?' + urlencode(params),
            'page_query': urlencode({**params, 'tab': 'pan_s', 'panel': panel, 'rule': rule}),
        })
    tab = request.GET.get("tab", "summary")
    if tab not in ("classify", "summary", "inventory"):
        tab = "summary"
    sites = list(SiteData.objects.order_by("SiteCode").values_list("SiteCode", flat=True).distinct())
    site_codes = sorted(set(code for code in sites if code) |
                        {code for code in cohort(f).values_list(RECEIPT + "__site__SiteCode", flat=True).distinct() if code})
    context = {**f, "tab": tab, "site_codes": site_codes, "can_edit": can_edit_stage(request.user, f["stage"])}
    context['page_size_options'] = (25, 50, 100)
    common = {key: f[key] for key in ("year", "stage", "site", "week") if f[key]}
    context["common_query"] = urlencode(common)
    context["week_options"] = [label for label, _ in SITE_GROUPS] + ["Other sites"] if f["year"] == 2026 else []
    if tab in ("summary", "inventory"):
        groups, columns, rows, categories, unique_counts = summary_data(f, site_codes)
        if tab == "inventory":
            rows = [row for row in rows if row.get("raw_inventory")]
            categories = [category for category in categories if category.get("raw_inventory")]
        else:
            categories = [category for category in categories if not category.get("raw_inventory")]
        if request.GET.get("export"):
            def export_rows():
                for row in rows:
                    yield (row.get("export_category", "Receiving"), "", row["label"], None, row["total"], *row["counts"])
                for category in categories:
                    yield (category["label"], "", "Distinct isolates", None, category["total"], *category["counts"])
                    for row in category["rows"]:
                        limit = f"{row['quota']}/{row.get('quota_period', 'year')}" if row['quota'] else None
                        yield (category["label"], row["organism"], row["label"], limit, row["total"], *row["counts"])
                if tab == "summary":
                    yield ("All classifications", "", "Distinct isolates", None, sum(unique_counts), *unique_counts)
            return export_table(f"referral-{tab}-{f['year']}-{f['stage']}", request.GET["export"],
                                ["Category", "Organism", "Criterion", "Limit per site", "Total", *columns], export_rows())
        def drilldown(row, selection=None, stage=None):
            """Use exactly the visible summary cohort; links are generated only for nonzero counts."""
            params = {**common, "tab": "classify", **(selection or {})}
            if stage:
                params["stage"] = stage
            row["total_url"] = "?" + urlencode(params) if selection and row["total"] else ""
            row["display_cells"] = [
                {"code": code, "count": count,
                 "url": "?" + urlencode({**params, "site": code}) if selection and count else ""}
                for code, count in zip(columns, row["counts"])
            ]

        for row in rows:
            is_n439 = row.get("export_category") == "N439"
            # N439 is isolate-level and also includes isolates awaiting confirmatory ID.
            drilldown(row, {"tag_status": "n439"} if is_n439 else None,
                      STAGE.REFERRAL if is_n439 else None)
        for category in categories:
            if category.get('raw_inventory'):
                for item in [category, *category['rows']]:
                    drilldown(item)
                continue
            if category.get('automatic'):
                for item in [category, *category['rows']]:
                    params = {**common, 'tab': 'classify', 'tag_status': 'automatic'}
                    if item is not category:
                        params['automatic_rule'] = item['id']
                    item['total_url'] = '?' + urlencode(params) if item['total'] else ''
                    item['display_cells'] = [{'code': code, 'count': count,
                        'url': '?' + urlencode({**params, 'site': code}) if count else ''}
                        for code, count in zip(columns, item['counts'])]
                continue
            drilldown(category, {"category": category["id"]})
            for row in category["rows"]:
                drilldown(row, {"criterion": row["id"]})
        unique = {"total": sum(unique_counts), "counts": unique_counts}
        drilldown(unique, {"tag_status": "manual"})
        context.update(groups=groups, columns=columns, receiving_rows=rows, categories=categories,
                       unique_counts=unique_counts, unique_total=sum(unique_counts), unique_row=unique)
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
        tagged = effective_manual_tags(LaboratoryReferralTag.objects.filter(stage=f["stage"]))
        if f["tag_status"] == "n439":
            qs = qs.filter(for_n439=True)
        if f["category"]:
            qs = qs.filter(pk__in=tagged.filter(criterion__category_id=f["category"]).values("isolate_id"))
        if f["criterion"].isdecimal() and len(f["criterion"]) <= 18:
            qs = qs.filter(pk__in=tagged.filter(criterion_id=int(f["criterion"])).values("isolate_id"))
        auto_qs = raw_cohort(f)
        if f['organism']:
            auto_qs = auto_qs.filter(**{('Site_Org' if f['stage'] == STAGE.REFERRAL else 'ars_OrgCode') + '__iexact': f['organism']})
        if f['q']:
            auto_qs = auto_qs.filter(Q(AccessionNo__icontains=f['q']) | Q(Batch_Code__icontains=f['q']))
        if f['tag_status'] == 'n439' or f['category'] or f['criterion']:
            auto_qs = auto_qs.filter(AccessionNo__in=qs.values('accession_number'))
        if f['tag_status'] == 'manual':
            # The manual Summary total excludes all automatic-only matches.
            qs = qs.filter(pk__in=tagged.values('isolate_id'))
            auto_qs = auto_qs.filter(AccessionNo__in=qs.values('accession_number'))
        elif f['tag_status'] in ('tagged', 'untagged', 'automatic'):
            # Evaluate the same full reporting cohort as Summary before pagination.
            # A search, selected rule, or page must not restart quota selection.
            _, matches = automatic_pan_s(f)
            if f['tag_status'] == 'automatic' and f['automatic_rule']:
                matches = [record for record in matches if record['rule_id'] == f['automatic_rule']]
            matched_ids = {record['id'] for record in matches}
            manual_keys = qs.filter(pk__in=tagged.values('isolate_id')).values('accession_number')
            auto_keys = auto_qs.filter(pk__in=matched_ids).values('AccessionNo')
            if f['tag_status'] == 'automatic':
                qs = qs.filter(accession_number__in=auto_keys)
                auto_qs = auto_qs.filter(pk__in=matched_ids)
            elif f['tag_status'] == 'tagged':
                qs = qs.filter(Q(pk__in=tagged.values('isolate_id')) | Q(accession_number__in=auto_keys))
                auto_qs = auto_qs.filter(Q(pk__in=matched_ids) | Q(AccessionNo__in=manual_keys))
            else:
                qs = qs.exclude(pk__in=tagged.values('isolate_id')).exclude(accession_number__in=auto_keys)
                auto_qs = auto_qs.exclude(pk__in=matched_ids).exclude(AccessionNo__in=manual_keys)
        accessions = qs.order_by().values_list('accession_number', flat=True).union(
            auto_qs.order_by().values_list('AccessionNo', flat=True)).order_by('accession_number')
        page = Paginator(accessions, f['page_size']).get_page(request.GET.get('page'))
        keys = list(page.object_list)
        manual_items = list(qs.filter(accession_number__in=keys).order_by('accession_number', 'pk'))
        raw_items = list(auto_qs.filter(AccessionNo__in=keys).order_by('AccessionNo', 'pk'))
        auto_columns, _, auto_rows = automatic_pan_s(f, matrix=True, raw_ids=[row.pk for row in raw_items])
        context.update(automatic_columns=auto_columns, automatic_rows=auto_rows, automatic_page=page)
        if f['tag_status'] == 'automatic':
            context['automatic_rule_label'] = next(
                (column['label'] for column in auto_columns if column['id'] == f['automatic_rule']), '')
            if not f['organism'] and not f['q']:
                context['automatic_detail_query'] = urlencode(
                    {**common, 'tab': 'pan_s', 'rule': f['automatic_rule']})
        context["page"] = page
        context["class_rows"] = [
            {"isolate": item, **referral_tag_context(item, f["stage"], context["can_edit"])}
            for item in manual_items
        ]
        context["matrix_columns"] = classification_matrix(context["class_rows"], f["stage"])
        manual_by_accession = defaultdict(list)
        raw_by_accession = defaultdict(list)
        for row in context["class_rows"]:
            manual_by_accession[row["isolate"].accession_number].append(row)
        for row in auto_rows:
            raw_by_accession[row["accession"]].append(row)
        unified = []
        for key in keys:
            manual = manual_by_accession[key]
            raw = raw_by_accession[key]
            # Do not silently discard duplicate source records.
            for index in range(max(len(manual), len(raw))):
                unified.append({"accession": key,
                    "manual": manual[index] if index < len(manual) else None,
                    "raw": raw[index] if index < len(raw) else None})
        context["unified_rows"] = unified
        context["matrix_categories"] = classification_cards(context["matrix_columns"], context["class_rows"])
        # Open the relevant card when arriving from a Summary drill-down.
        # N439 is the default for an unfiltered visit.
        open_category = ""
        selected_card = f["open_card"]
        groups = context["matrix_categories"]
        if selected_card.startswith("category:") and any(
            selected_card == "category:" + group["id"] for group in groups
        ):
            open_category = selected_card[len("category:"):]
        elif selected_card != "n439" and f["tag_status"] != "n439":
            for group in groups:
                if group["id"] == f["category"] or (
                    f["criterion"] and any(str(col["id"]) == f["criterion"] for col in group["columns"])
                ):
                    open_category = group["id"]
                    break
        context["matrix_open_category"] = open_category
        if selected_card == 'category:automatic':
            context['matrix_open_category'] = 'automatic'
        elif auto_columns and not selected_card and not f['criterion'] and not f['category'] and f['tag_status'] != 'n439':
            context['matrix_open_category'] = 'automatic'
        context["matrix_has_editable"] = any(row["can_save"] for row in context["class_rows"])
        # A page with no category cards still needs to explain why its
        # isolates cannot be tagged. Deduplicate identical organism messages.
        context["matrix_status_messages"] = sorted({
            row["criterion_status"] for row in context["class_rows"] if row["criterion_status"]
        })
        context["matrix_colspan"] = len(context["matrix_columns"]) + 6
        context["matrix_n439_total"] = sum(row["isolate"].for_n439 for row in context["class_rows"])
        context["active_stage_criteria_count"] = Referral_Criteria.objects.filter(
            is_active=True, antibiotic_panel__isnull=True, **{("available_for_referral" if f["stage"] == STAGE.REFERRAL else "available_for_confirmatory"): True}
        ).count()
        context["class_query"] = urlencode({**f, "tab": "classify", "page": page.number, 'auto_page': page.number})
        context["page_query"] = urlencode({**f, "tab": "classify", 'auto_page': page.number})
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


def _parse_matrix_ids(values):
    if any(not value.isdecimal() or len(value) > 18 for value in values):
        raise ValidationError("Invalid classification selection.")
    return {int(value) for value in values}


@login_required
@require_POST
def save_monitoring_matrix(request):
    f = filters(request)
    if not can_edit_stage(request.user, f["stage"]):
        return HttpResponseForbidden()
    destination = reverse("laboratory_referral_monitoring") + "?" + urlencode(
        {**f, "tab": "classify", "page": request.GET.get("page", "1"), 'auto_page': request.GET.get('auto_page', '1')})
    try:
        row_ids = _parse_matrix_ids(request.POST.getlist("matrix_row"))
        if (not row_ids and not request.POST.getlist('auto_row')) or len(row_ids) > f['page_size']:
            raise ValidationError("Select a valid page of isolates.")
        with transaction.atomic():
            isolates = list(cohort(f).filter(pk__in=row_ids).order_by("pk").select_for_update())
            if len(isolates) != len(row_ids):
                raise ValidationError("An isolate is no longer part of the selected report.")
            changed = 0
            for isolate in isolates:
                original = request.POST.get(f"original_{isolate.pk}")
                if original is None:
                    raise ValidationError("Missing classification state. Reload the page.")
                before = _parse_matrix_ids(original.split(",") if original else [])
                submitted = request.POST.getlist(f"criterion_{isolate.pk}")
                selected = _parse_matrix_ids(submitted)
                criteria_changed = selected != before
                if criteria_changed:
                    current = set(isolate.referral_tags.filter(stage=f["stage"]).values_list("criterion_id", flat=True))
                    if current != before:
                        raise ValidationError(f"{isolate.accession_number} was changed by another user. Reload and try again.")
                    replace_referral_tags(isolate, f["stage"], submitted, request.user)

                n439_changed = False
                original_n439 = request.POST.get(f"original_n439_{isolate.pk}")
                submitted_n439 = request.POST.getlist(f"n439_{isolate.pk}")
                # Older clients without the new field leave existing N439 tags intact.
                if original_n439 is not None or submitted_n439:
                    if original_n439 not in {"0", "1"} or submitted_n439 not in ([], ["1"]):
                        raise ValidationError("Invalid N439 selection. Reload the page.")
                    before_n439 = original_n439 == "1"
                    selected_n439 = submitted_n439 == ["1"]
                    n439_changed = before_n439 != selected_n439
                    if n439_changed:
                        if isolate.for_n439 != before_n439:
                            raise ValidationError(f"{isolate.accession_number} N439 tag was changed by another user. Reload and try again.")
                        isolate.for_n439 = selected_n439
                        isolate.save(update_fields=["for_n439"])
                        ReceivingEvent.objects.create(
                            receipt=isolate.accession_range.laboratory_receiving.receipt,
                            event_type=ReceivingEvent.EventType.CORRECTED,
                            performed_by=request.user,
                            remarks=f"FOR N439 tag for {isolate.accession_number}: "
                                    f"{'Not tagged' if selected_n439 else 'Tagged'} → "
                                    f"{'Tagged' if selected_n439 else 'Not tagged'}",
                        )
                if criteria_changed or n439_changed:
                    changed += 1
            auto_changed = save_panel_count_changes(request, f, manual_rows=row_ids)
        messages.success(request, f"Saved classification changes for {changed} isolate(s) and {auto_changed} count adjustment(s).")
    except ValidationError as exc:
        messages.error(request, exc.messages[0])
    return redirect(destination)
