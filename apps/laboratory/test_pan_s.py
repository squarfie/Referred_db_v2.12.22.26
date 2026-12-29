from datetime import date

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.core.management import call_command
from io import StringIO

from apps.home.models import (AntibioticEntry, Antibiotic_List, AntibioticPrintPanel, PanelCountOverride,
                              Batch_Table, Organism_List, Referred_Data)
from apps.home.print_panels import PrintPanels
from apps.home.print_panel_settings import PrintPanelForm
from apps.home.forms import PanelReferralRuleForm
from apps.receiving.models import LaboratoryReferralTag
from .pan_s import automatic_pan_s, patient_age
from .referral_monitoring import filters, summary_data
from django.test import RequestFactory


class PanSTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser('pan-test', password='test')
        batch = Batch_Table.objects.create(bat_Batch_Code='PAN', created_by=self.user)
        Organism_List.objects.create(Whonet_Org_Code='eco', Family_Code='EBC', Genus_Code='ESC')
        Organism_List.objects.create(Whonet_Org_Code='sat', Family_Code='EBC', Genus_Code='SAL')
        for code in ('CIP', 'MEM'):
            Antibiotic_List.objects.create(Whonet_Abx=code + '_NM', Abx_code=code,
                                           Test_Method='MIC', Show_Site=True, Show_Ars=True)
        self.panel = AntibioticPrintPanel.objects.create(
            name='EBC test', scope='ARSP_Group', organism_code='EBC',
            test_codes=['CIP_NM', 'MEM_NM'], pan_s_enabled=True)
        self.raw = Referred_Data.objects.create(AccessionNo='PAN-1', Batch_id=batch,
            SiteCode='CRH', Referral_Date=date(2026, 5, 1), Site_Org='eco', ars_OrgCode='eco')
        self.f = filters(RequestFactory().get('/', {'year': 2026, 'stage': 'referral'}))

    def result(self, code, value='S', **kwargs):
        return AntibioticEntry.objects.create(ab_idNum_referred=self.raw,
            ab_Abx_code=code + '_NM', ab_Abx=code, ab_MIC_enRIS=value, **kwargs)

    def matches(self, **changes):
        return automatic_pan_s({**self.f, **changes})[1]

    def count_payload(self, checked, reset=False):
        _, _, rows = automatic_pan_s(self.f, matrix=True, raw_ids=[self.raw.pk])
        return {'auto_row': [str(self.raw.pk)], f'auto_original_{self.raw.pk}': rows[0]['original'],
                f'auto_criterion_{self.raw.pk}': [f'panel-{self.panel.pk}'] if checked else [],
                'auto_reset': '1' if reset else '0'}

    def save_count(self, payload, **params):
        from urllib.parse import urlencode
        return self.client.post(reverse('laboratory_referral_monitoring_matrix_save') + '?' +
            urlencode({'year': 2026, 'stage': 'referral', **params}), payload)

    def test_untick_persists_exclusion_marks_row_and_does_not_change_enris(self):
        self.result('CIP')
        self.result('MEM')
        self.client.force_login(self.user)
        self.assertEqual(self.save_count(self.count_payload(False)).status_code, 302)
        override = PanelCountOverride.objects.get()
        self.assertFalse(override.included)
        self.assertEqual(override.updated_by_id, self.user.pk)
        for _ in range(2):
            self.assertEqual(self.matches(), [])
        response = self.client.get(reverse('laboratory_referral_monitoring'), {'year': 2026, 'tab': 'classify'})
        self.assertContains(response, 'Manually excluded')
        self.assertEqual(set(self.raw.antibiotic_entries.values_list('ab_MIC_enRIS', flat=True)), {'S'})
        self.assertEqual(LaboratoryReferralTag.objects.count(), 0)

    def test_tick_can_include_missing_result_as_an_explicit_count_adjustment(self):
        self.result('CIP')
        self.assertEqual(self.matches(), [])
        self.client.force_login(self.user)
        self.save_count(self.count_payload(True))
        self.assertEqual(len(self.matches()), 1)
        self.assertTrue(self.matches()[0]['adjusted'])
        self.assertEqual(self.raw.antibiotic_entries.count(), 1)
        self.assertTrue(PanelCountOverride.objects.get().included)

    def test_reset_restores_automatic_result_and_retains_change_metadata(self):
        self.result('CIP')
        self.result('MEM')
        self.client.force_login(self.user)
        self.save_count(self.count_payload(False))
        self.save_count(self.count_payload(True, reset=True))
        self.assertEqual(len(self.matches()), 1)
        self.assertIsNone(PanelCountOverride.objects.get().included)
        self.assertEqual(PanelCountOverride.objects.get().version, 2)

    def test_reticking_excluded_match_refreshes_summary_without_reset_button(self):
        self.result('CIP')
        self.result('MEM')
        self.client.force_login(self.user)
        self.save_count(self.count_payload(False))
        self.assertEqual(self.matches(), [])
        self.save_count(self.count_payload(True))
        self.assertEqual(len(self.matches()), 1)
        self.assertIsNone(PanelCountOverride.objects.get().included)
        _, _, _, categories, _ = summary_data(self.f, [])
        self.assertEqual(next(row for row in categories if row['id'] == 'automatic_pan_s')['total'], 1)

    def test_shortening_legacy_synthetic_accessions_preserves_entries_and_exclusion(self):
        from apps.home.management.commands.seed_pan_s_demo_results import Command
        Antibiotic_List.objects.create(Whonet_Abx='GEN_NM', Abx_code='GEN', Test_Method='MIC')
        self.panel.test_codes = ['CIP_NM', 'GEN_NM', 'MEM_NM']
        self.panel.save()
        call_command('seed_pan_s_demo_results', apply=True, stdout=StringIO())
        demo = Referred_Data.objects.get(AccessionNo='TEST-CRH-0001')
        PanelCountOverride.objects.create(raw=demo, stage='referral', panel=self.panel,
            included=False, updated_by=self.user)
        for case, new_code in Command.ACCESSIONS.items():
            raw = Referred_Data.objects.get(AccessionNo=new_code)
            old_code = Command.PREFIX + case
            AntibioticEntry.objects.filter(ab_idNum_referred_id=new_code).update(
                ab_idNum_referred_id=old_code, ab_AccessionNo=old_code)
            Referred_Data.objects.filter(pk=raw.pk).update(AccessionNo=old_code)
        call_command('seed_pan_s_demo_results', apply=True, stdout=StringIO())
        demo.refresh_from_db()
        self.assertEqual(demo.AccessionNo, 'TEST-CRH-0001')
        self.assertEqual(demo.antibiotic_entries.count(), 3)
        self.assertEqual(set(demo.antibiotic_entries.values_list('ab_MIC_enRIS', flat=True)), {'S'})
        self.assertFalse(PanelCountOverride.objects.get(raw=demo).included)
        self.assertEqual(self.matches(), [])

    def test_stale_result_or_override_state_is_not_overwritten(self):
        self.result('CIP')
        mem = self.result('MEM')
        self.client.force_login(self.user)
        stale = self.count_payload(False)
        mem.ab_MIC_enRIS = 'R'
        mem.save()
        self.save_count(stale)
        self.assertFalse(PanelCountOverride.objects.exists())
        mem.ab_MIC_enRIS = 'S'
        mem.save()
        stale = self.count_payload(False)
        self.save_count(stale)
        self.save_count(stale)
        self.assertEqual(PanelCountOverride.objects.get().version, 1)

    def test_unavailable_scope_and_unauthorized_user_cannot_override(self):
        self.client.force_login(User.objects.create_user('no-count-permission'))
        self.assertEqual(self.save_count(self.count_payload(True)).status_code, 403)
        self.client.force_login(self.user)
        self.raw.Site_Org = 'sat'
        self.raw.save()
        self.save_count(self.count_payload(True))
        self.assertFalse(PanelCountOverride.objects.exists())

    def test_count_override_is_stage_specific(self):
        self.result('CIP', ab_Retest_Abx_code='CIP_NM', ab_Retest_MIC_enRIS='S')
        self.result('MEM', ab_Retest_Abx_code='MEM_NM', ab_Retest_MIC_enRIS='S')
        self.client.force_login(self.user)
        self.save_count(self.count_payload(False))
        self.assertEqual(self.matches(), [])
        self.assertEqual(len(self.matches(stage='confirmatory')), 1)

    def test_configured_interpretation_rule_can_be_excluded_separately(self):
        self.result('CIP', 'R')
        form = PanelReferralRuleForm({'antibiotic_panel': self.panel.pk, 'report_label': 'Any R',
            'interpretation': 'R', 'antibiotic_match': 'any', 'is_active': True,
            'available_for_referral': True, 'available_for_confirmatory': True})
        self.assertTrue(form.is_valid(), form.errors)
        rule = form.save()
        _, _, rows = automatic_pan_s(self.f, matrix=True, raw_ids=[self.raw.pk])
        self.client.force_login(self.user)
        self.save_count({'auto_row': [self.raw.pk], f'auto_original_{self.raw.pk}': rows[0]['original']})
        override = PanelCountOverride.objects.get()
        self.assertEqual(override.criterion_id, rule.pk)
        self.assertIsNone(override.panel_id)
        self.assertFalse(override.included)
        self.assertEqual(self.matches(), [])

    def test_page_size_defaults_and_larger_raw_page_save(self):
        Referred_Data.objects.bulk_create([Referred_Data(AccessionNo=f'PAGE-{index}',
            Batch_id=self.raw.Batch_id, Site_Org='eco', SiteCode='CRH', Referral_Date=date(2026, 5, 1))
            for index in range(30)])
        self.client.force_login(self.user)
        url = reverse('laboratory_referral_monitoring')
        for value, expected in (('', 25), ('invalid', 25), ('50', 50), ('100', 100)):
            response = self.client.get(url, {'year': 2026, 'tab': 'classify', 'page_size': value})
            self.assertEqual(response.context['automatic_page'].paginator.per_page, expected)
            self.assertEqual(len(response.context['automatic_rows']), min(31, expected))
        rows = response.context['automatic_rows']
        payload = {'auto_row': [str(row['id']) for row in rows]}
        payload.update({f'auto_original_{row["id"]}': row['original'] for row in rows})
        self.assertEqual(self.save_count(payload, page_size=100).status_code, 302)
        self.assertFalse(PanelCountOverride.objects.exists())

    def test_historical_match_is_checked_and_filterable_without_manual_tags(self):
        self.result('CIP')
        self.result('MEM')
        self.client.force_login(self.user)
        url = reverse('laboratory_referral_monitoring')
        query = {'year': 2026, 'tab': 'classify', 'q': self.raw.AccessionNo}
        for status in ('', 'tagged'):
            response = self.client.get(url, {**query, 'tag_status': status})
            self.assertContains(response, 'data-automatic="1"', count=1)
            self.assertTrue(response.context['automatic_rows'][0]['cells'][0]['checked'])
            self.assertRegex(response.content.decode(), r'<input [^>]*auto-count-checkbox[^>]* checked')
        self.assertEqual(self.client.get(url, {**query, 'tag_status': 'untagged'}).context['automatic_rows'], [])
        self.raw.antibiotic_entries.filter(ab_Abx='MEM').update(ab_MIC_enRIS='R')
        self.assertEqual(self.client.get(url, {**query, 'tag_status': 'tagged'}).context['automatic_rows'], [])
        self.assertFalse(PanelCountOverride.objects.exists())
        self.assertFalse(LaboratoryReferralTag.objects.exists())

    def test_summary_links_open_exact_checked_matrix_cohort_after_first_page(self):
        self.result('CIP')
        self.result('MEM')
        # Many earlier accessions are not qualifying; the default first page
        # is not evidence that the report has no automatic matches.
        Referred_Data.objects.bulk_create([
            Referred_Data(AccessionNo=f'A-{index:03}', Batch_id=self.raw.Batch_id,
                SiteCode='CRH', Site_Org='eco', Referral_Date=date(2026, 5, 1))
            for index in range(26)
        ])
        other = self.matching_raw('OTHER-SITE', date(2026, 5, 1), site='ONP')
        excluded = self.matching_raw('EXCLUDED', date(2026, 5, 1))
        PanelCountOverride.objects.create(raw=excluded, stage='referral', panel=self.panel,
            included=False, updated_by=self.user)
        rejected = self.matching_raw('RESISTANT', date(2026, 5, 1))
        rejected.antibiotic_entries.filter(ab_Abx='MEM').update(ab_MIC_enRIS='R')
        form = PanelReferralRuleForm({'antibiotic_panel': self.panel.pk, 'report_label': 'Any R',
            'interpretation': 'R', 'antibiotic_match': 'any', 'is_active': True,
            'available_for_referral': True, 'available_for_confirmatory': True})
        self.assertTrue(form.is_valid(), form.errors)
        rule = form.save()
        self.client.force_login(self.user)
        url = reverse('laboratory_referral_monitoring')
        initial = self.client.get(url, {'year': 2026, 'tab': 'classify'})
        self.assertFalse(any(cell['checked'] for row in initial.context['automatic_rows'] for cell in row['cells']))
        summary = self.client.get(url, {'year': 2026})
        category = next(row for row in summary.context['categories'] if row['id'] == 'automatic_pan_s')
        self.assertEqual(category['total'], 3)
        panel_key = f'panel-{self.panel.pk}'
        panel = next(row for row in category['rows'] if row['id'] == panel_key)
        self.assertEqual(panel['total'], 2)
        response = self.client.get(url + panel['total_url'])
        self.assertEqual(response.context['tab'], 'classify')
        self.assertEqual(response.context['page'].paginator.count, 2)
        self.assertEqual({row['id'] for row in response.context['automatic_rows']}, {self.raw.pk, other.pk})
        for row in response.context['automatic_rows']:
            self.assertTrue(row['state'][panel_key]['checked'])
        self.assertContains(response, 'data-automatic="1"', count=2)
        self.assertContains(response, 'name="automatic_rule"')
        site_link = next(cell['url'] for cell in panel['display_cells'] if cell['code'] == 'CRH')
        self.assertEqual(self.client.get(url + site_link).context['page'].paginator.count, 1)
        rule_row = next(row for row in category['rows'] if row['id'] == f'criterion-{rule.pk}')
        rule_response = self.client.get(url + rule_row['total_url'])
        self.assertEqual([row['id'] for row in rule_response.context['automatic_rows']], [rejected.pk])
        all_matches = self.client.get(url + category['total_url'])
        self.assertEqual(all_matches.context['page'].paginator.count, 3)
        self.assertEqual(self.client.get(url, {'year': 2026, 'tab': 'classify',
            'tag_status': 'manual'}).context['page'].paginator.count, 0)
        self.assertFalse(PanelCountOverride.objects.get(raw=excluded).included)
        self.assertEqual(PanelCountOverride.objects.count(), 1)

    def test_all_required_s_counts_without_tags_or_passed_status(self):
        self.result('CIP')
        self.result('MEM')
        self.assertEqual(len(self.matches()), 1)
        self.assertEqual(LaboratoryReferralTag.objects.count(), 0)
        self.assertEqual(PrintPanels().codes('eco', site=True), ['CIP', 'MEM'])
        self.assertEqual(PrintPanels(final=True).codes('eco', site=False), ['CIP', 'MEM'])

    def limited_rule(self, **changes):
        self.panel.pan_s_enabled = False
        self.panel.save()
        form = PanelReferralRuleForm({'antibiotic_panel': self.panel.pk, 'report_label': 'Limited S',
            'interpretation': 'S', 'antibiotic_match': 'all', 'is_active': True,
            'available_for_referral': True, 'available_for_confirmatory': True, **changes})
        self.assertTrue(form.is_valid(), form.errors)
        return form.save()

    def matching_raw(self, accession, received, site='CRH', **changes):
        raw = Referred_Data.objects.create(AccessionNo=accession, Batch_id=self.raw.Batch_id,
            SiteCode=site, Referral_Date=received, Site_Org='eco', ars_OrgCode='eco', **changes)
        for code in ('CIP', 'MEM'):
            AntibioticEntry.objects.create(ab_idNum_referred=raw, ab_Abx_code=code + '_NM',
                ab_Abx=code, ab_MIC_enRIS='S', ab_Retest_Abx_code=code + '_NM',
                ab_Retest_Abx=code, ab_Retest_MIC_enRIS='S')
        return raw

    def test_first_n_annual_is_per_site_chronological_and_resets_each_year(self):
        self.limited_rule(annual_quota=1)
        late = self.matching_raw('LATE', date(2026, 5, 2))
        early = self.matching_raw('EARLY', date(2026, 5, 1))
        other = self.matching_raw('OTHER', date(2026, 6, 1), site='ONP')
        next_year = self.matching_raw('NEXT', date(2027, 1, 1))
        for stage in ('referral', 'confirmatory'):
            self.assertEqual({r['id'] for r in self.matches(stage=stage)}, {early.pk, other.pk})
            self.assertEqual({r['id'] for r in self.matches(stage=stage, year=2027)}, {next_year.pk})
        _, records, rows = automatic_pan_s(self.f, matrix=True, raw_ids=[late.pk])
        self.assertEqual(records, [])  # Saving just a later page cannot restart the limit.
        self.assertEqual(rows[0]['cells'][0]['mark'], 'Limit reached')
        self.assertFalse(rows[0]['cells'][0]['editable'])
        self.assertEqual({r['id'] for r in self.matches(q='LATE')}, {early.pk, other.pk})

    def test_monthly_limit_resets_without_restarting_for_each_organism(self):
        self.limited_rule(annual_quota=1, quota_period='month')
        Organism_List.objects.create(Whonet_Org_Code='kpn', Family_Code='EBC')
        first = self.matching_raw('MAY-1', date(2026, 5, 1))
        second = self.matching_raw('MAY-2', date(2026, 5, 2))
        second.Site_Org = 'kpn'
        second.save()
        june = self.matching_raw('JUNE', date(2026, 6, 1))
        self.assertEqual({r['id'] for r in self.matches()}, {first.pk, june.pk})
        rows, _ = automatic_pan_s(self.f)
        self.assertEqual(rows[0]['quota_period'], 'month')
        self.client.force_login(self.user)
        response = self.client.get(reverse('laboratory_referral_monitoring'), {'year': 2026, 'export': 'csv'})
        self.assertContains(response, '1/month')

    def test_exclusion_frees_limit_and_reticking_restores_first_match(self):
        rule = self.limited_rule(annual_quota=1)
        first = self.matching_raw('FIRST', date(2026, 5, 1))
        second = self.matching_raw('SECOND', date(2026, 5, 2))
        override = PanelCountOverride.objects.create(raw=first, stage='referral', criterion=rule,
            included=False, updated_by=self.user)
        self.assertEqual([r['id'] for r in self.matches()], [second.pk])
        self.client.force_login(self.user)
        _, _, matrix = automatic_pan_s(self.f, matrix=True, raw_ids=[first.pk])
        self.save_count({'auto_row': [str(first.pk)], f'auto_original_{first.pk}': matrix[0]['original'],
                         f'auto_criterion_{first.pk}': [f'criterion-{rule.pk}']})
        override.refresh_from_db()
        self.assertIsNone(override.included)
        self.assertEqual([r['id'] for r in self.matches()], [first.pk])
        PanelCountOverride.objects.create(raw=second, stage='referral', criterion=rule,
            included=True, updated_by=self.user)
        self.assertEqual([r['id'] for r in self.matches()], [first.pk])

    def test_specimen_and_age_filters_apply_before_limit_and_block_overrides(self):
        from apps.home.models import SpecimenTypeModel
        blood = SpecimenTypeModel.objects.create(Specimen_code='bl', Specimen_name='Blood')
        urine = SpecimenTypeModel.objects.create(Specimen_code='ur', Specimen_name='Urine')
        rule = self.limited_rule(annual_quota=1, minimum_age=5, Ref_age=10, specimens=[blood.pk])
        wrong = self.matching_raw('WRONG', date(2026, 1, 1), Age=8, Spec_Type=urine)
        self.matching_raw('NO-AGE', date(2026, 1, 2), Spec_Type=blood)
        self.matching_raw('NO-SPEC', date(2026, 1, 3), Age=8)
        self.matching_raw('TOO-OLD', date(2026, 1, 4), Age=11, Spec_Type=blood)
        self.matching_raw('TOO-YOUNG', date(2026, 1, 5), Age=4, Spec_Type=blood)
        first = self.matching_raw('LOWER-BOUND', date(2026, 2, 1), Age=5, Spec_Type=blood)
        self.matching_raw('UPPER-BOUND', date(2026, 2, 2), Age=10, Spec_Type=blood)
        PanelCountOverride.objects.create(raw=wrong, stage='referral', criterion=rule,
            included=True, updated_by=self.user)
        self.assertEqual([r['id'] for r in self.matches()], [first.pk])
        rule.annual_quota = None
        rule.save()
        self.assertEqual({r['accession'] for r in self.matches()}, {'LOWER-BOUND', 'UPPER-BOUND'})

    def test_calendar_age_units_and_missing_dates_fail_closed(self):
        self.raw.Date_Birth = date(2025, 5, 10)
        self.raw.Spec_Date = date(2026, 5, 9)
        self.raw.Age = 99  # Dates take precedence over a stale encoded age.
        self.assertEqual(patient_age(self.raw, 'years'), 0)
        self.assertEqual(patient_age(self.raw, 'months'), 11)
        self.assertEqual(patient_age(self.raw, 'days'), 364)
        self.raw.Spec_Date = date(2026, 5, 10)
        self.assertEqual(patient_age(self.raw, 'years'), 1)
        self.assertEqual(patient_age(self.raw, 'months'), 12)
        self.raw.Spec_Date = None
        self.raw.Age = 0
        self.assertEqual(patient_age(self.raw, 'years'), 0)
        self.assertIsNone(patient_age(self.raw, 'days'))
        self.assertIsNone(patient_age(self.raw, 'months'))

    def test_day_age_limit_uses_specimen_date_not_receipt_date(self):
        self.limited_rule(minimum_age=0, Ref_age=28, age_unit='days')
        newborn = self.matching_raw('NEWBORN', date(2026, 5, 1),
            Date_Birth=date(2026, 3, 1), Spec_Date=date(2026, 3, 29))
        self.matching_raw('OLDER', date(2026, 5, 1),
            Date_Birth=date(2026, 3, 1), Spec_Date=date(2026, 3, 30))
        self.matching_raw('UNKNOWN', date(2026, 5, 1), Age=0)
        self.assertEqual([r['id'] for r in self.matches()], [newborn.pk])

    def test_effective_dates_use_referral_date_with_inclusive_bounds(self):
        from .pan_s import eligibility_matches
        rule = self.limited_rule(effective_from='2026-05-01', effective_to='2026-05-31')
        self.raw.monitoring_date = date(2026, 8, 1)
        for day, expected in ((date(2026, 4, 30), False), (date(2026, 5, 1), True),
                              (date(2026, 5, 31), True), (date(2026, 6, 1), False), (None, False)):
            self.raw.criterion_referral_date = day
            self.assertEqual(eligibility_matches(rule, self.raw), expected)
        raw = self.matching_raw('IN-RANGE', date(2026, 5, 31))
        self.assertEqual([r['id'] for r in self.matches()], [raw.pk])

    def test_demo_verification_ignores_other_automatic_interpretation_rules(self):
        Antibiotic_List.objects.create(Whonet_Abx='GEN_NM', Abx_code='GEN', Test_Method='MIC')
        self.panel.test_codes = ['CIP_NM', 'GEN_NM', 'MEM_NM']
        self.panel.save()
        form = PanelReferralRuleForm({'antibiotic_panel': self.panel.pk, 'report_label': 'Any R test',
            'interpretation': 'R', 'antibiotic_match': 'any', 'is_active': True,
            'available_for_referral': True, 'available_for_confirmatory': True})
        self.assertTrue(form.is_valid(), form.errors)
        form.save()
        call_command('seed_pan_s_demo_results', apply=True, stdout=StringIO())
        self.assertEqual(len(self.matches()), 2)

    def test_synthetic_demo_is_idempotent_and_only_all_s_counts(self):
        Antibiotic_List.objects.create(Whonet_Abx='GEN_NM', Abx_code='GEN', Test_Method='MIC')
        self.panel.test_codes = ['CIP_NM', 'GEN_NM', 'MEM_NM']
        self.panel.save()
        prefix = 'TEST-CRH-'
        call_command('seed_pan_s_demo_results', stdout=StringIO())
        self.assertFalse(Referred_Data.objects.filter(AccessionNo__startswith=prefix).exists())
        for _ in range(2):
            call_command('seed_pan_s_demo_results', apply=True, stdout=StringIO())
            self.assertEqual(Referred_Data.objects.filter(AccessionNo__startswith=prefix).count(), 4)
            self.assertEqual(AntibioticEntry.objects.filter(ab_AccessionNo__startswith=prefix).count(), 11)
            for stage in ('referral', 'confirmatory'):
                matches = self.matches(stage=stage)
                self.assertEqual([row['accession'] for row in matches], [prefix + '0001'])
        self.assertEqual(LaboratoryReferralTag.objects.count(), 0)

    def test_automatic_any_and_all_inherit_panel_scope_and_never_create_tags(self):
        self.panel.pan_s_enabled = False
        self.panel.save()
        self.result('CIP', 'R')  # MEM missing: ANY R qualifies, ALL R must not.
        forms = []
        for mode in ('any', 'all'):
            form = PanelReferralRuleForm({'antibiotic_panel': self.panel.pk, 'report_label': f'R {mode}',
                'interpretation': 'R', 'antibiotic_match': mode, 'is_active': True,
                'available_for_referral': True, 'available_for_confirmatory': True})
            self.assertTrue(form.is_valid(), form.errors)
            forms.append(form.save())
        rows, records = automatic_pan_s(self.f)
        totals = {row['id']: sum(len(ids) for ids in row['by_site'].values()) for row in rows}
        self.assertEqual(totals[f'criterion-{forms[0].pk}'], 1)
        self.assertEqual(totals[f'criterion-{forms[1].pk}'], 0)
        self.result('MEM', 'R')
        self.assertEqual(len(self.matches()), 2)
        _, _, _, categories, _ = summary_data(self.f, [])
        self.assertEqual(next(row for row in categories if row['automatic'])['total'], 1)
        self.raw.Site_Org = 'sat'
        self.raw.save()
        self.assertEqual(self.matches(), [])
        self.assertEqual(LaboratoryReferralTag.objects.count(), 0)

    def test_individual_enris_codes_match_encoded_results_in_both_stages(self):
        from .pan_s import matches_interpretation, interpretations
        entry = self.result('CIP')
        for code in ('R', 'I', 'S', 'SDD', 'NS'):
            for confirmed in (False, True):
                entry.ab_MIC_enRIS = code
                entry.ab_Retest_Abx_code = 'CIP_NM'
                entry.ab_Retest_MIC_enRIS = code
                results = interpretations([entry], confirmed=confirmed)
                for selected in ('R', 'I', 'S', 'SDD', 'NS'):
                    self.assertEqual(matches_interpretation({'CIP'}, results, selected, 'all'), selected == code)
                self.assertFalse(matches_interpretation({'CIP', 'MEM'}, results, code, 'all'))
                self.assertTrue(matches_interpretation({'CIP', 'MEM'}, results, code, 'any'))
        self.assertFalse(matches_interpretation({'CIP'}, {'CIP': {'Resistant'}}, 'R', 'any'))
        self.assertFalse(matches_interpretation({'CIP'}, {'CIP': {'R', 'S'}}, 'R', 'any'))
        self.assertTrue(matches_interpretation({'CIP'}, {'CIP': {'I'}}, 'I_R', 'all'))
        self.assertTrue(matches_interpretation({'CIP'}, {'CIP': {'SDD'}}, 'SDD_R', 'all'))

    def test_summary_only_workbook_optional_and_alternative_tests(self):
        from apps.home.print_panels import PrintPanels
        self.panel.raw_enabled = self.panel.final_enabled = False
        self.panel.pan_s_rules = {'optional': ['MEM']}
        self.panel.save()
        self.assertFalse(PrintPanels().panels)
        self.assertFalse(PrintPanels(final=True).panels)
        self.result('CIP')
        self.assertEqual(len(self.matches()), 1)
        self.result('MEM', 'R')
        self.assertFalse(self.matches())
        self.panel.pan_s_rules = {'alternatives': [['CIP', 'MEM']]}
        self.panel.save()
        self.assertFalse(self.matches())
        self.raw.antibiotic_entries.filter(ab_Abx='MEM').delete()
        self.assertEqual(len(self.matches()), 1)
        self.raw.antibiotic_entries.all().delete()
        self.assertFalse(self.matches())

    def test_missing_blank_uninterpreted_and_non_s_results_never_count(self):
        self.result('CIP')
        self.assertEqual(self.matches(), [])
        entry = self.result('MEM', '', ab_MIC_value=1)
        for value in ('', 'I', 'R', 'SDD', 'NS', 'NT', 'N/A'):
            entry.ab_MIC_enRIS = value
            entry.save()
            self.assertEqual(self.matches(), [], value)

    def test_encoded_interpretation_overrides_calculated_same_method(self):
        self.result('CIP', 'R', ab_MIC_RIS='S')
        self.result('MEM')
        self.assertEqual(self.matches(), [])

    def test_calculated_s_never_substitutes_for_missing_encoded_interpretation(self):
        self.result('CIP', '', ab_MIC_RIS='S')
        self.result('MEM', '', ab_MIC_RIS='S')
        self.assertEqual(self.matches(), [])

    def test_duplicate_methods_do_not_inflate_counts_and_conflicts_fail(self):
        self.result('CIP')
        duplicate = self.result('CIP')
        self.result('MEM')
        self.assertEqual(len(self.matches()), 1)
        duplicate.ab_MIC_enRIS = 'R'
        duplicate.save()
        self.assertEqual(self.matches(), [])

    def test_confirmation_uses_only_raw_retests_and_ars_organism(self):
        cip = self.result('CIP')
        mem = self.result('MEM')
        self.assertEqual(self.matches(stage='confirmatory'), [])
        for entry, code in ((cip, 'CIP'), (mem, 'MEM')):
            entry.ab_Retest_Abx_code = code + '_NM'
            entry.ab_Retest_MIC_enRIS = 'S'
            entry.save()
        self.assertEqual(len(self.matches(stage='confirmatory')), 1)
        self.raw.ars_OrgCode = 'sat'
        self.raw.save()
        self.assertEqual(self.matches(stage='confirmatory'), [])

    def test_ebc_exclusions_and_panel_changes_apply_immediately(self):
        self.result('CIP')
        self.result('MEM')
        self.raw.Site_Org = 'sat'
        self.raw.save()
        self.assertEqual(self.matches(), [])
        self.raw.Site_Org = 'eco'
        self.raw.save()
        self.panel.exclude_rules = ['Whonet_Org_Code|ECO']
        self.panel.save()
        self.assertEqual(self.matches(), [])

    def test_hidden_print_columns_remain_required_and_unavailable_test_fails_closed(self):
        self.result('CIP')
        Antibiotic_List.objects.filter(Abx_code='MEM').update(Show_Site=False, Show_Ars=False)
        self.assertEqual(self.matches(), [])
        self.result('MEM')
        self.assertEqual(len(self.matches()), 1)
        self.panel.test_codes.append('UNKNOWN_NM')
        self.panel.save()
        self.assertEqual(self.matches(), [])

    def test_more_specific_panel_does_not_fall_back_to_enabled_group(self):
        self.result('CIP')
        self.result('MEM')
        AntibioticPrintPanel.objects.create(name='ECO', scope='Whonet_Org_Code',
            organism_code='ECO', test_codes=['CIP_NM'], pan_s_enabled=False)
        self.assertEqual(self.matches(), [])

    def test_stage_and_pan_s_switches(self):
        self.result('CIP')
        self.result('MEM')
        for field in ('active', 'raw_enabled', 'pan_s_enabled'):
            setattr(self.panel, field, False)
            self.panel.save()
            self.assertEqual(self.matches(), [])
            setattr(self.panel, field, True)
        self.panel.save()
        self.assertEqual(len(self.matches()), 1)

    def test_summary_export_and_drilldown_agree_and_filter_year_site_week(self):
        self.result('CIP')
        self.result('MEM')
        self.assertEqual(self.matches(year=2025), [])
        self.assertEqual(self.matches(site='ONP'), [])
        self.assertEqual(self.matches(week='Week 2'), [])
        _, _, _, categories, manual = summary_data(self.f, [])
        automatic = next(row for row in categories if row['id'] == 'automatic_pan_s')
        self.assertEqual(automatic['total'], 1)
        self.assertEqual(sum(manual), 0)
        self.client.force_login(self.user)
        url = reverse('laboratory_referral_monitoring')
        summary = self.client.get(url, {'year': 2026})
        self.assertContains(summary, 'Automatic panel-based criteria')
        detail = self.client.get(url, {'year': 2026, 'tab': 'pan_s', 'panel': self.panel.pk})
        self.assertContains(detail, 'PAN-1')
        self.assertEqual(detail.context['page'].paginator.count, 1)
        export = self.client.get(url, {'year': 2026, 'export': 'csv'})
        self.assertContains(export, 'Automatic panel-based criteria')

    def test_empty_and_unknown_requirements_cannot_be_saved_for_pan_s(self):
        for tests in ([], ['UNAVAILABLE_NM']):
            form = PrintPanelForm({'name': 'EBC', 'scope_key': 'ARSP_Group|EBC',
                'test_codes': tests, 'raw_enabled': 'on', 'pan_s_settings': '1',
                'pan_s_enabled': 'on'}, instance=self.panel)
            self.assertFalse(form.is_valid())
            self.assertIn('test_codes', form.errors)
