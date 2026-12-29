"""Panel-based interpretation rules over encoded Raw data; no tag writes."""
from collections import defaultdict
import json

from django.db.models import OuterRef, Prefetch, Subquery
from django.db.models.functions import Coalesce, Trim, Upper

from apps.home.models import AntibioticEntry, Referred_Data, Referral_Criteria, PanelCountOverride
from apps.home.print_panels import PrintPanels
from apps.home_final.services.concordance import ast_base_code
from apps.receiving.models import LaboratoryIsolate


def panel_requirements(panels, key):
    panel = panels.panel_objects[key]
    if not isinstance(panel.test_codes, list) or not panel.test_codes:
        return None
    required = set()
    for test in panel.test_codes:
        row = panels.antibiotics.get(str(test).upper())
        if row is None or row.Test_Method not in ('DISK', 'MIC') or not row.Abx_code.strip():
            return None  # Never silently drop an unavailable requirement.
        required.add(ast_base_code(row.Abx_code).upper())
    return required or None


def interpretations(entries, *, confirmed=False):
    results = defaultdict(set)
    for entry in entries:
        whonet = entry.ab_Retest_Abx_code if confirmed else entry.ab_Abx_code
        base = entry.ab_Retest_Abx if confirmed else entry.ab_Abx
        code = ast_base_code(whonet or base or '').upper()
        if not code:
            continue
        fields = ('ab_Retest_Disk_enRIS', 'ab_Retest_MIC_enRIS') if confirmed else (
                  'ab_Disk_enRIS', 'ab_MIC_enRIS')
        for encoded in fields:
            value = (getattr(entry, encoded) or '').strip().upper()
            if value:
                results[code].add(value)
    return results


def qualifies(required, results):
    # SDD, I, R, NS, placeholders, conflicts, missing and empty panels all fail.
    return bool(required) and all(results.get(code) == {'S'} for code in required)


def workbook_pan_s(codes, results, rules):
    """Optional tests can be absent. All reported panel interpretations must agree on S."""
    if not codes or any(results.get(code) and results[code] != {'S'} for code in codes):
        return False
    optional = set(rules.get('optional', []))
    mandatory = codes - optional
    for group in rules.get('alternatives', []):
        members = codes.intersection(group)
        if members & mandatory and not any(results.get(code) == {'S'} for code in members):
            return False
        mandatory -= members
    return any(results.get(code) == {'S'} for code in codes) and all(
        results.get(code) == {'S'} for code in mandatory
    )


def matches_interpretation(required, results, interpretation, mode):
    allowed = {'S': {'S'}, 'R': {'R'}, 'I': {'I'}, 'SDD': {'SDD'},
               'I_R': {'I', 'R'}, 'NS': {'NS'}, 'SDD_R': {'SDD', 'R'}}.get(interpretation)
    if not required or allowed is None or mode not in ('any', 'all'):
        return False
    matches = [len(results.get(code, ())) == 1 and results[code].issubset(allowed) for code in required]
    return all(matches) if mode == 'all' else any(matches)


def raw_cohort(f):
    receipt = 'accession_range__laboratory_receiving__receipt'
    receiving = LaboratoryIsolate.objects.filter(accession_number=OuterRef('AccessionNo')).order_by('pk')
    raw = Referred_Data.objects.annotate(
        monitoring_date=Coalesce(Subquery(receiving.values(receipt + '__lab_date_received')[:1]),
                                 'Referral_Date', 'RefDate', 'Default_Year'),
        monitoring_site=Upper(Trim('SiteCode')),
        criterion_referral_date=Coalesce('Referral_Date',
            Subquery(receiving.values('accession_range__date_referred')[:1])),
    ).filter(monitoring_date__year=f['year']).exclude(monitoring_site='')
    if f.get('site'):
        raw = raw.filter(monitoring_site=f['site'].strip().upper())
    from .referral_monitoring import restrict_week
    return restrict_week(raw, f, 'monitoring_site')


def patient_age(isolate, unit):
    """Completed calendar units at specimen collection, without guessing units."""
    birth, collected = isolate.Date_Birth, isolate.Spec_Date
    if birth and collected:
        if collected < birth:
            return None
        if unit == 'days':
            return (collected - birth).days
        if unit == 'months':
            return (collected.year - birth.year) * 12 + collected.month - birth.month - (collected.day < birth.day)
        return collected.year - birth.year - ((collected.month, collected.day) < (birth.month, birth.day))
    if unit == 'years' and isolate.Age is not None and isolate.Age >= 0:
        return isolate.Age
    return None


def eligibility_matches(criterion, isolate):
    if not criterion:
        return True
    from .criterion_dates import within_effective_dates
    if not within_effective_dates(criterion, isolate.criterion_referral_date):
        return False
    specimens = {item.pk for item in criterion.specimens.all()}
    if specimens and isolate.Spec_Type_id not in specimens:
        return False
    if criterion.minimum_age is not None or criterion.Ref_age is not None:
        age = patient_age(isolate, criterion.age_unit)
        if age is None or (criterion.minimum_age is not None and age < criterion.minimum_age) or (
                criterion.Ref_age is not None and age > criterion.Ref_age):
            return False
    return True


def automatic_pan_s(f, *, matrix=False, raw_ids=None, use_overrides=True):
    """Return built-in PAN-S and configured panel-rule matches for the same cohort."""
    confirmed = f['stage'] == 'confirmatory'
    panels = PrintPanels(final=confirmed, summary=True)
    rules = []
    for key, panel in panels.panel_objects.items():
        if panel.pan_s_enabled:
            rules.append({'key': key, 'id': f'panel-{panel.pk}', 'panel': panel, 'criterion': None,
                          'label': f'PAN-S · {panel.name}', 'interpretation': 'S', 'mode': 'all', 'quota': None})
    availability = 'available_for_confirmatory' if confirmed else 'available_for_referral'
    for criterion in Referral_Criteria.objects.filter(antibiotic_panel__isnull=False, is_active=True,
            **{availability: True}).select_related('antibiotic_panel').prefetch_related('specimens'):
        panel = criterion.antibiotic_panel
        key = (panel.scope, panel.organism_code.upper())
        if key in panels.panel_objects:
            rules.append({'key': key, 'id': f'criterion-{criterion.pk}', 'panel': panel, 'criterion': criterion,
                          'label': criterion.report_label, 'interpretation': criterion.interpretation,
                          'mode': criterion.antibiotic_match, 'quota': criterion.annual_quota})
    if not rules and not matrix:
        return [], []
    requirements = {rule['key']: panel_requirements(panels, rule['key']) for rule in rules}
    raw = raw_cohort(f)
    # Limits must be evaluated across the whole site/year, even when saving one
    # page. Search and pagination must never restart the first-N selection.
    requested_ids = set(raw_ids) if raw_ids is not None else None
    has_limits = any(rule['quota'] for rule in rules)
    if requested_ids is not None and not has_limits:
        raw = raw.filter(pk__in=requested_ids)
    overrides = {(item.raw_id, item.rule_key): item for item in PanelCountOverride.objects.filter(
        raw__in=raw.values('pk'), stage=f['stage']).select_related('updated_by')} if use_overrides else {}
    raw = raw.prefetch_related(Prefetch('antibiotic_entries', queryset=AntibioticEntry.objects.order_by('pk')))
    linked = {}
    if matrix:
        from .referral_monitoring import cohort
        for item in cohort(f).filter(accession_number__in=raw.values('AccessionNo')).order_by('pk'):
            linked.setdefault(item.accession_number, item)
    by_rule = {rule['id']: defaultdict(set) for rule in rules}
    records = []
    matrix_rows = []
    automatic_used, counted_used = defaultdict(int), defaultdict(int)
    for isolate in raw.order_by('monitoring_date', 'pk').iterator(chunk_size=500):
        output_row = requested_ids is None or isolate.pk in requested_ids
        organism = isolate.ars_OrgCode if confirmed else isolate.Site_Org
        key = panels.selected_panel(organism, strict=True)
        results = interpretations(isolate.antibiotic_entries.all(), confirmed=confirmed)
        cells = []
        original = {}
        for rule in rules:
            required = requirements[rule['key']]
            criterion = rule['criterion']
            eligible = key == rule['key'] and bool(required) and eligibility_matches(criterion, isolate)
            workbook_rules = rule['panel'].pan_s_rules
            if criterion is None and workbook_rules:
                matches = eligible and workbook_pan_s(required, results, workbook_rules)
            else:
                matches = eligible and matches_interpretation(required, results, rule['interpretation'], rule['mode'])
            period = isolate.monitoring_date.month if criterion and criterion.quota_period == 'month' else 0
            bucket = (rule['id'], isolate.monitoring_site, period)
            limit = rule['quota']
            automatic = bool(matches and (not limit or automatic_used[bucket] < limit))
            if automatic:
                automatic_used[bucket] += 1
            override = overrides.get((isolate.pk, rule['id']))
            adjusted = override is not None and override.included is not None
            limit_reached = bool(limit and counted_used[bucket] >= limit)
            checked = bool(eligible and not limit_reached and (override.included if adjusted else matches))
            if checked:
                counted_used[bucket] += 1
            if not output_row:
                continue
            state = {'checked': checked, 'automatic': automatic, 'version': override.version if override else 0}
            original[rule['id']] = state
            if matrix:
                cells.append({'id': rule['id'], 'label': rule['label'], 'checked': checked,
                    'automatic': automatic, 'editable': eligible and not limit_reached, 'adjusted': adjusted,
                    'mark': ('Manually excluded' if adjusted and not override.included else 'Limit reached' if eligible and limit_reached
                             else 'Manually included' if adjusted else 'Automatic'),
                    'updated_by': override.updated_by if override else None,
                    'updated_at': override.updated_at if override else None})
            if checked:
                by_rule[rule['id']][isolate.monitoring_site].add(isolate.pk)
                records.append({'id': isolate.pk, 'accession': isolate.AccessionNo,
                            'organism': organism.upper(), 'site': isolate.monitoring_site,
                            'panel_id': rule['panel'].pk, 'panel_name': rule['panel'].name,
                            'rule_id': rule['id'], 'rule_label': rule['label'],
                            'interpretation': rule['interpretation'], 'mode': rule['mode'].upper(),
                            'adjusted': adjusted, 'required': ', '.join(sorted(required))})
        if matrix and output_row:
            receiving_isolate = linked.get(isolate.AccessionNo)
            matrix_rows.append({'id': isolate.pk, 'accession': isolate.AccessionNo,
                'site': isolate.monitoring_site, 'site_org': isolate.Site_Org, 'ars_org': isolate.ars_OrgCode,
                'n439_id': receiving_isolate.pk if receiving_isolate else None,
                'n439_checked': receiving_isolate.for_n439 if receiving_isolate else False,
                'cells': cells, 'original': json.dumps(original, sort_keys=True), 'state': original})
    rows = [{'id': rule['id'], 'organism': rule['panel'].organism_code.upper(),
             'label': rule['label'], 'quota': rule['quota'],
             'quota_period': rule['criterion'].quota_period if rule['criterion'] else 'year',
             'by_site': by_rule[rule['id']],
             'configuration_error': requirements[rule['key']] is None}
            for rule in rules]
    for row in rows:
        row['total'] = sum(len(ids) for ids in row['by_site'].values())
    return (rows, records, matrix_rows) if matrix else (rows, records)
