from django.test import TestCase
from django.template.loader import render_to_string
from django.contrib.auth.models import Group, User
from django.urls import reverse

from .forms import ReferralCategoryForm, ReferralMatchTypeForm, ref_criteriaForm, PanelReferralRuleForm
from .models import Antibiotic_List, AntibioticPrintPanel, Organism_List, ReferralCategory, ReferralMatchType, Referral_Criteria, SpecimenTypeModel


class ReferralCriteriaTests(TestCase):
    def setUp(self):
        self.organism = Organism_List.objects.create(Whonet_Org_Code="test-ref", Organism="Test organism")
        self.specimen = SpecimenTypeModel.objects.create(Specimen_code="tst", Specimen_name="Test specimen")
        self.antibiotic = Antibiotic_List.objects.create(Whonet_Abx="TEST_NM", Antibiotic="Test drug")
        self.data = {
            "organism": self.organism.pk,
            "Ref_Crit_Code": "test",
            "report_label": "Carbapenem first isolates",
            "category": "structured",
            "match_type": "ast",
            "annual_quota": 10,
            "specimens": [self.specimen.pk],
            "antibiotics": [self.antibiotic.pk],
            "interpretation": "I_R",
            "antibiotic_match": "any",
            "age_unit": "years",
            "is_active": True,
            "available_for_referral": True,
            "available_for_confirmatory": True,
        }

    def test_save_edit_and_disable_rule(self):
        form = ref_criteriaForm(self.data)
        self.assertTrue(form.is_valid(), form.errors)
        criterion = form.save()
        self.assertEqual(criterion.Ref_Org_Code, self.organism.Whonet_Org_Code)
        self.assertEqual(criterion.Ref_Crit_Code, "TEST")
        self.assertEqual(list(criterion.specimens.all()), [self.specimen])
        self.assertEqual(list(criterion.antibiotics.all()), [self.antibiotic])
        duplicate = ref_criteriaForm(self.data)
        self.assertFalse(duplicate.is_valid())
        self.assertIn("Ref_Crit_Code", duplicate.errors)
        edit = ref_criteriaForm({**self.data, "is_active": False}, instance=criterion)
        self.assertTrue(edit.is_valid(), edit.errors)
        edit.save()
        self.assertFalse(Referral_Criteria.objects.get(pk=criterion.pk).is_active)

    def test_invalid_ast_and_dates(self):
        form = ref_criteriaForm({
            **self.data, "antibiotics": [], "interpretation": "", "effective_from": "2026-08-01",
            "effective_to": "2026-07-01",
        })
        self.assertFalse(form.is_valid())
        self.assertIn("antibiotics", form.errors)
        self.assertIn("interpretation", form.errors)
        self.assertIn("effective_to", form.errors)

    def test_custom_options_and_disabled_saved_selection(self):
        category_form = ReferralCategoryForm({"code": "survey-custom", "label": "Custom survey", "is_active": True})
        self.assertTrue(category_form.is_valid(), category_form.errors)
        category = category_form.save()
        match_type = ReferralMatchType.objects.create(
            code="custom-ast", label="Carbapenem resistance", behavior="ast"
        )
        data = {**self.data, "category": category.code, "match_type": match_type.code}
        invalid = ref_criteriaForm({**data, "antibiotics": []})
        self.assertFalse(invalid.is_valid())
        self.assertIn("antibiotics", invalid.errors)
        form = ref_criteriaForm(data)
        self.assertTrue(form.is_valid(), form.errors)
        criterion = form.save()
        edit = ReferralMatchTypeForm({"code": "changed-code", "label": "Renamed", "behavior": "manual"}, instance=match_type)
        self.assertTrue(edit.is_valid(), edit.errors)
        edit.save()
        criterion.refresh_from_db()
        self.assertEqual(criterion.get_match_type_display(), "Renamed")
        self.assertEqual(criterion.match_type.behavior, "ast")
        self.assertFalse(criterion.match_type.is_active)
        self.assertEqual(criterion.match_type_id, "custom-ast")
        existing = ref_criteriaForm(data, instance=criterion)
        self.assertTrue(existing.is_valid(), existing.errors)
        new = ref_criteriaForm({**data, "Ref_Crit_Code": "OTHER"})
        self.assertFalse(new.is_valid())
        self.assertIn("match_type", new.errors)

    def test_settings_tab_renders_catalog_and_age_unit(self):
        html = render_to_string("settings/tabs/ref_criteria_tab.html", {
            "ref_criteria_form": ref_criteriaForm(prefix="referral"),
        })
        self.assertIn("TEST-REF", html)
        self.assertIn('name="referral-age_unit"', html)
        self.assertIn("Save criterion", html)

    def test_manual_quota_period_saves_edits_and_defaults_to_year(self):
        for period in ('month', 'year'):
            form = ref_criteriaForm({**self.data, 'quota_period': period})
            self.assertTrue(form.is_valid(), form.errors)
            rule = form.save()
            self.assertEqual(rule.quota_period, period)
            self.assertEqual(ref_criteriaForm(instance=rule)['quota_period'].value(), period)
            rule.delete()
        form = ref_criteriaForm(self.data)
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.save().quota_period, 'year')
        invalid = ref_criteriaForm({**self.data, 'quota_period': 'week'})
        self.assertFalse(invalid.is_valid())
        self.assertIn('quota_period', invalid.errors)
        html = render_to_string('settings/tabs/ref_criteria_tab.html', {
            'ref_criteria_form': ref_criteriaForm(prefix='referral')})
        self.assertIn('name="referral-quota_period"', html)

    def test_automatic_panel_rule_is_listed_without_a_duplicate_manual_criterion(self):
        admin = User.objects.create_user('pan-settings-admin')
        admin.groups.add(Group.objects.get_or_create(name='Admin')[0])
        self.client.force_login(admin)
        panel = AntibioticPrintPanel.objects.create(name='TEST EBC PAN-S', scope='ARSP_Group',
            organism_code='EBC', test_codes=['TEST_NM'], pan_s_enabled=True)
        url = reverse('settings_page')
        response = self.client.get(url, {'tab': 'ref_criteria'})
        self.assertContains(response, 'PAN-S · TEST EBC PAN-S')
        self.assertContains(response, 'Panel-based criteria')
        self.assertContains(response, 'PAN-S is S + ALL')
        self.assertContains(response, reverse('print_panel_edit', args=[panel.pk]))
        self.assertNotContains(response, 'No referral criteria found.')
        self.assertEqual(Referral_Criteria.objects.count(), 0)
        self.assertContains(self.client.get(url, {'tab': 'ref_criteria', 'referral_q': 'EBC'}), 'PAN-S · TEST EBC PAN-S')
        self.assertNotContains(self.client.get(url, {'tab': 'ref_criteria', 'referral_q': 'unmatched'}), 'PAN-S · TEST EBC PAN-S')

    def make_criterion_panel(self):
        self.antibiotic.Abx_code = 'TEST'
        self.antibiotic.Test_Method = 'MIC'
        self.antibiotic.save()
        return AntibioticPrintPanel.objects.create(name='Test shared panel', scope='Whonet_Org_Code',
            organism_code='TEST-REF', test_codes=['TEST_NM'])

    def test_panel_set_saves_reference_and_interpretation_without_copying_antibiotics(self):
        panel = self.make_criterion_panel()
        form = PanelReferralRuleForm({**self.data,
            'antibiotic_panel': panel.pk, 'interpretation': 'R', 'antibiotic_match': 'any'})
        self.assertTrue(form.is_valid(), form.errors)
        criterion = form.save()
        self.assertEqual(criterion.antibiotic_panel_id, panel.pk)
        self.assertEqual(criterion.antibiotic_match, 'any')
        self.assertEqual(criterion.interpretation, 'R')
        self.assertFalse(criterion.antibiotics.exists())
        self.assertIsNone(criterion.organism_id)
        self.assertNotIn('organism', form.fields)
        self.assertEqual(criterion.Ref_Org_Code, panel.organism_code)
        self.assertEqual(criterion.match_type.behavior, 'ast')
        self.assertEqual(PanelReferralRuleForm(instance=criterion)['antibiotic_panel'].value(), panel.pk)

    def test_panel_set_requires_panel_and_interpretation_but_no_organism(self):
        panel = self.make_criterion_panel()
        for updates, field in (({'antibiotic_panel': ''}, 'antibiotic_panel'),
                               ({'interpretation': ''}, 'interpretation')):
            form = PanelReferralRuleForm({**self.data,
                'antibiotic_panel': panel.pk, **updates})
            self.assertFalse(form.is_valid())
            self.assertIn(field, form.errors)
        panel.test_codes = ['UNKNOWN_NM']
        panel.save()
        form = PanelReferralRuleForm({**self.data, 'antibiotic_panel': panel.pk})
        self.assertFalse(form.is_valid())
        self.assertIn('antibiotic_panel', form.errors)

    def test_panel_rule_eligibility_saves_edits_and_clears_specimens(self):
        panel = self.make_criterion_panel()
        data = {**self.data, 'antibiotic_panel': panel.pk, 'annual_quota': 3,
                'quota_period': 'month', 'minimum_age': 0, 'Ref_age': 28, 'age_unit': 'days'}
        form = PanelReferralRuleForm(data)
        self.assertTrue(form.is_valid(), form.errors)
        criterion = form.save()
        self.assertEqual((criterion.annual_quota, criterion.quota_period, criterion.minimum_age,
                          criterion.Ref_age, criterion.age_unit), (3, 'month', 0, 28, 'days'))
        self.assertEqual(list(criterion.specimens.all()), [self.specimen])
        edit = PanelReferralRuleForm(instance=criterion)
        self.assertEqual(edit['quota_period'].value(), 'month')
        self.assertEqual(edit['specimens'].value(), [self.specimen.pk])
        cleared = PanelReferralRuleForm({**data, 'annual_quota': '', 'minimum_age': '',
            'Ref_age': '', 'specimens': []}, instance=criterion)
        self.assertTrue(cleared.is_valid(), cleared.errors)
        criterion = cleared.save()
        self.assertIsNone(criterion.annual_quota)
        self.assertFalse(criterion.specimens.exists())

        admin = User.objects.create_superuser('panel-limit-admin', password='test')
        self.client.force_login(admin)
        response = self.client.post(reverse('settings_page') +
            f'?tab=ref_criteria&criteria_mode=panel&edit_panel_rule={criterion.pk}',
            {'action': 'save_panel_rule', **{f'panel-rule-{key}': value for key, value in data.items()}})
        self.assertEqual(response.status_code, 302)
        criterion.refresh_from_db()
        self.assertEqual(criterion.quota_period, 'month')
        self.assertEqual(criterion.annual_quota, 3)
        self.assertEqual(list(criterion.specimens.all()), [self.specimen])
        response = self.client.get(reverse('settings_page'), {'tab': 'ref_criteria', 'criteria_mode': 'panel'})
        self.assertContains(response, 'First 3/site/month')
        self.assertContains(response, 'Age: 0–28 days')

    def test_panel_rule_rejects_invalid_limits_and_reversed_ages(self):
        panel = self.make_criterion_panel()
        data = {**self.data, 'antibiotic_panel': panel.pk}
        for changes, field in (({'annual_quota': 0}, 'annual_quota'),
                ({'annual_quota': -1}, 'annual_quota'), ({'quota_period': 'week'}, 'quota_period'),
                ({'minimum_age': -1}, 'minimum_age'), ({'Ref_age': -1}, 'Ref_age'),
                ({'minimum_age': 10, 'Ref_age': 5}, 'Ref_age')):
            form = PanelReferralRuleForm({**data, **changes})
            self.assertFalse(form.is_valid(), changes)
            self.assertIn(field, form.errors)

    def test_panel_effective_dates_save_and_reject_reversed_range(self):
        panel = self.make_criterion_panel()
        data = {**self.data, 'antibiotic_panel': panel.pk,
                'effective_from': '2026-05-01', 'effective_to': '2026-05-31'}
        form = PanelReferralRuleForm(data)
        self.assertTrue(form.is_valid(), form.errors)
        rule = form.save()
        self.assertEqual(rule.effective_from.isoformat(), '2026-05-01')
        self.assertEqual(rule.effective_to.isoformat(), '2026-05-31')
        invalid = PanelReferralRuleForm({**data, 'effective_to': '2026-04-30'}, instance=rule)
        self.assertFalse(invalid.is_valid())
        self.assertIn('effective_to', invalid.errors)

    def test_panel_rule_eligibility_fields_are_visible_with_simple_instructions(self):
        html = render_to_string('settings/tabs/panel_based_criteria.html', {
            'panel_rule_form': PanelReferralRuleForm(), 'panel_based_rules': [], 'automatic_pan_s_panels': []})
        for text in ('Isolate limit per site', 'Minimum patient age', 'Maximum patient age',
                     'Eligible specimen types', 'Optional limits', 'Blank limits = unrestricted'):
            self.assertIn(text, html)

    def test_panel_interpretations_use_codes_in_form_storage_and_list(self):
        panel = self.make_criterion_panel()
        for code in ('R', 'I', 'S', 'SDD', 'NS'):
            form = PanelReferralRuleForm({**self.data, 'antibiotic_panel': panel.pk, 'interpretation': code})
            self.assertTrue(form.is_valid(), form.errors)
            rule = form.save()
            self.assertEqual(rule.interpretation, code)
            self.assertEqual(rule.get_interpretation_display(), code)
        html = str(PanelReferralRuleForm()['interpretation'])
        for word in ('Resistant', 'Susceptible', 'Intermediate'):
            self.assertNotIn(word, html)
        for code in ('R', 'I', 'S', 'SDD', 'NS'):
            self.assertIn(f'value="{code}">{code}</option>', html)

    def test_only_s_and_all_is_saved_as_pan_s_behavior(self):
        panel = self.make_criterion_panel()
        data = {**self.data, 'antibiotic_panel': panel.pk, 'interpretation': 'S', 'antibiotic_match': 'all'}
        form = PanelReferralRuleForm(data)
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.save().match_type.behavior, 'pan')
        for updates in ({'interpretation': 'R'}, {'antibiotic_match': 'any'}):
            form = PanelReferralRuleForm({**data, **updates})
            self.assertTrue(form.is_valid(), form.errors)
            self.assertEqual(form.save().match_type.behavior, 'ast')

    def test_dropdown_items_can_be_saved_from_settings(self):
        admin = User.objects.create_user("referral-settings-admin")
        admin.groups.add(Group.objects.get_or_create(name="Admin")[0])
        self.client.force_login(admin)
        settings_url = reverse("settings_page") + "?tab=ref_criteria"
        response = self.client.post(settings_url + "&referral_options=category", {
            "category-option-code": "special-project", "category-option-label": "Special project",
            "category-option-requires_project": "on", "category-option-is_active": "on",
        })
        self.assertEqual(response.status_code, 302)
        self.assertTrue(ReferralCategory.objects.get(code="special-project").requires_project)
        response = self.client.post(settings_url + "&referral_options=match_type", {
            "match-option-code": "custom-pan", "match-option-label": "Custom pan susceptible",
            "match-option-is_active": "on",
        })
        self.assertEqual(response.status_code, 302)
        self.assertEqual(ReferralMatchType.objects.get(code="custom-pan").behavior, "manual")
        self.assertNotIn("behavior", ReferralMatchTypeForm().fields)
        self.assertEqual(ReferralMatchTypeForm().fields["label"].label, "Match type")

    def test_delete_unused_referral_settings_and_protect_used_options(self):
        admin = User.objects.create_user("referral-delete-admin")
        admin.groups.add(Group.objects.get_or_create(name="Admin")[0])
        self.client.force_login(admin)
        category = ReferralCategory.objects.create(code="delete-cat", label="Delete category")
        match_type = ReferralMatchType.objects.create(code="delete-type", label="Delete match type", behavior="ast")
        form = ref_criteriaForm({**self.data, "category": category.code, "match_type": match_type.code})
        self.assertTrue(form.is_valid(), form.errors)
        criterion = form.save()
        for kind, item in (("category", category), ("match_type", match_type)):
            url = reverse("delete_referral_setting", args=[kind, item.pk])
            self.assertEqual(self.client.post(url).status_code, 302)
            self.assertTrue(type(item).objects.filter(pk=item.pk).exists())
        criterion_url = reverse("delete_referral_setting", args=["criterion", criterion.pk])
        self.assertEqual(self.client.get(criterion_url).status_code, 405)
        self.client.post(criterion_url)
        self.assertFalse(Referral_Criteria.objects.filter(pk=criterion.pk).exists())
        for kind, item in (("category", category), ("match_type", match_type)):
            self.client.post(reverse("delete_referral_setting", args=[kind, item.pk]))
            self.assertFalse(type(item).objects.filter(pk=item.pk).exists())
        default = ReferralMatchType.objects.get(code="manual")
        self.client.post(reverse("delete_referral_setting", args=["match_type", default.pk]))
        self.assertTrue(ReferralMatchType.objects.filter(pk=default.pk).exists())

    def test_deleting_automatic_criteria_preserves_panel_and_printing(self):
        panel = self.make_criterion_panel()
        panel.pan_s_enabled = True
        panel.save()
        form = PanelReferralRuleForm({**self.data, 'antibiotic_panel': panel.pk})
        self.assertTrue(form.is_valid(), form.errors)
        rule = form.save()
        self.client.force_login(User.objects.create_superuser('delete-panel-rule', password='test'))
        url = reverse('delete_referral_setting', args=['criterion', rule.pk])
        self.assertEqual(self.client.get(url).status_code, 405)
        response = self.client.post(url)
        self.assertIn('criteria_mode=panel', response.url)
        self.assertFalse(Referral_Criteria.objects.filter(pk=rule.pk).exists())
        panel.refresh_from_db()
        self.assertTrue(panel.pan_s_enabled)
        url = reverse('delete_referral_setting', args=['panel_pan_s', panel.pk])
        self.assertEqual(self.client.get(url).status_code, 405)
        self.assertEqual(self.client.post(url).status_code, 302)
        panel.refresh_from_db()
        self.assertFalse(panel.pan_s_enabled)
        self.assertTrue(panel.active)
        self.assertTrue(panel.raw_enabled)
        self.assertTrue(panel.final_enabled)
        self.assertEqual(panel.test_codes, ['TEST_NM'])
