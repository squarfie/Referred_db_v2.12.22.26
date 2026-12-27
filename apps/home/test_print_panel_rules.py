from django.contrib.auth.models import Group, User
from django.test import TestCase
from django.urls import reverse

from .models import Antibiotic_List, AntibioticPrintPanel, Organism_List
from .print_panel_settings import PrintPanelForm
from .print_panels import PrintPanels


class PanelOrganismRuleTests(TestCase):
    def setUp(self):
        for code, name, family, genus in [
            ('eco', 'Escherichia coli', 'EBC', 'ESC'),
            ('kpn', 'Klebsiella pneumoniae', 'EBC', 'KL-'),
            ('sat', 'Salmonella Typhi', 'EBC', 'SAL'),
            ('sfl', 'Shigella flexneri', 'EBC', 'SHI'),
            ('pae', 'Pseudomonas aeruginosa', 'PSE', 'PS-'),
        ]:
            Organism_List.objects.create(Whonet_Org_Code=code, Organism=name,
                                         Family_Code=family, Genus_Code=genus)
        Antibiotic_List.objects.create(Whonet_Abx='CIP_NM', Abx_code='CIP',
                                       Antibiotic='Ciprofloxacin', Test_Method='MIC',
                                       Show_Site=True, Show_Ars=True)
        user = User.objects.create_user('panel-rule-checker')
        user.groups.add(Group.objects.get_or_create(name='Checker')[0])
        self.client.force_login(user)
        self.url = reverse('print_panel_settings')
        self.data = {
            'name': 'Custom Enterobacterales', 'scope_key': 'ARSP_Group|EBC',
            'test_codes': ['CIP_NM'], 'raw_enabled': 'on', 'final_enabled': 'on',
            'active': 'on', 'organism_rules': '1',
            'include_rules': ['Family_Code|EBC'],
            'exclude_rules': ['Genus_Code|SAL', 'Genus_Code|SHI'],
        }

    def preview(self, **changes):
        params = {'preview_scope': 'ARSP_Group|EBC',
                  'include_rules': ['Family_Code|EBC'],
                  'exclude_rules': ['Genus_Code|SAL', 'Genus_Code|SHI']}
        params.update(changes)
        return self.client.get(self.url, params)

    def save_rules(self, **changes):
        form = PrintPanelForm({**self.data, **changes})
        self.assertIn('include_rules', form.fields)
        self.assertTrue(form.is_valid(), form.errors)
        return form.save()

    def test_form_saves_rules_with_the_panel(self):
        panel = self.save_rules()
        panel.refresh_from_db()
        self.assertEqual(panel.include_rules, ['Family_Code|EBC'])
        self.assertEqual(panel.exclude_rules, ['Genus_Code|SAL', 'Genus_Code|SHI'])
        edit = self.client.get(reverse('print_panel_edit', args=[panel.pk]))
        self.assertEqual(edit.context['form']['include_rules'].value(), ['Family_Code|EBC'])

    def test_preview_excludes_salmonella_and_shigella_without_saving(self):
        response = self.preview()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers['Content-Type'], 'application/json')
        self.assertEqual(response.json()['total'], 2)
        self.assertEqual([row['code'] for row in response.json()['organisms']], ['ECO', 'KPN'])
        self.assertEqual(AntibioticPrintPanel.objects.count(), 0)

    def test_preview_includes_extra_individual_and_exclusion_still_wins(self):
        response = self.preview(include_rules=['Family_Code|EBC', 'Whonet_Org_Code|PAE',
                                               'Whonet_Org_Code|SAT'])
        self.assertEqual(response.headers['Content-Type'], 'application/json')
        self.assertEqual([row['code'] for row in response.json()['organisms']], ['ECO', 'KPN', 'PAE'])

    def test_preview_rejects_invalid_references_and_empty_includes(self):
        for changes in [{'include_rules': ['NotAField|EBC']},
                        {'exclude_rules': ['Genus_Code|UNKNOWN']},
                        {'include_rules': []}]:
            with self.subTest(changes=changes):
                self.assertEqual(self.preview(**changes).status_code, 400)
        self.assertEqual(AntibioticPrintPanel.objects.count(), 0)

    def test_explicit_empty_includes_are_not_replaced_by_the_base_scope(self):
        form = PrintPanelForm({**self.data, 'include_rules': []})
        self.assertFalse(form.is_valid())
        self.assertIn('include_rules', form.errors)

    def test_printing_and_preview_agree_for_both_report_stages(self):
        self.save_rules(include_rules=['Family_Code|EBC', 'Whonet_Org_Code|PAE'])
        for final in (False, True):
            panels = PrintPanels(final=final)
            for code in ('eco', 'kpn', 'pae'):
                self.assertEqual(panels.codes(code, site=True), ['CIP'])
                self.assertEqual(panels.codes(code, site=False), ['CIP'])
            self.assertIsNone(panels.codes('sat', site=True))
            self.assertIsNone(panels.codes('sfl', site=False))

    def test_legacy_post_does_not_clear_saved_rules(self):
        panel = self.save_rules()
        legacy = {key: value for key, value in self.data.items()
                  if key not in ('organism_rules', 'include_rules', 'exclude_rules')}
        form = PrintPanelForm(legacy, instance=panel)
        self.assertTrue(form.is_valid(), form.errors)
        panel = form.save()
        self.assertEqual(panel.include_rules, ['Family_Code|EBC'])
        self.assertEqual(panel.exclude_rules, ['Genus_Code|SAL', 'Genus_Code|SHI'])

    def test_legacy_panel_keeps_its_original_membership(self):
        AntibioticPrintPanel.objects.create(name='Legacy', scope='ARSP_Group',
                                             organism_code='EBC', test_codes=['CIP_NM'])
        panels = PrintPanels()
        self.assertEqual(panels.codes('eco', site=True), ['CIP'])
        self.assertIsNone(panels.codes('sat', site=True))

    def test_individual_panel_retains_priority_over_custom_group(self):
        self.save_rules()
        Antibiotic_List.objects.create(Whonet_Abx='AMP_NM', Abx_code='AMP',
                                       Test_Method='MIC', Show_Site=True, Show_Ars=True)
        AntibioticPrintPanel.objects.create(name='Specific', scope='Whonet_Org_Code',
                                             organism_code='ECO', test_codes=['AMP_NM'])
        self.assertEqual(PrintPanels().codes('eco', site=True), ['AMP'])

    def test_disabled_printing_stage_does_not_use_custom_membership(self):
        self.save_rules(raw_enabled='')
        self.assertIsNone(PrintPanels(final=False).codes('eco', site=True))
        self.assertEqual(PrintPanels(final=True).codes('eco', site=True), ['CIP'])

    def test_preview_requires_settings_permission(self):
        self.client.logout()
        self.assertEqual(self.preview().status_code, 302)

    def test_unavailable_exclusion_is_visible_and_survives_unrelated_save(self):
        panel = self.save_rules()
        Organism_List.objects.filter(Whonet_Org_Code='sat').delete()
        edit = PrintPanelForm(instance=panel)
        self.assertIn('value="Genus_Code|SAL" selected', edit['exclude_rules'].as_widget())
        form = PrintPanelForm(self.data, instance=panel)
        self.assertTrue(form.is_valid(), form.errors)
        panel = form.save()
        self.assertEqual(panel.exclude_rules, ['Genus_Code|SAL', 'Genus_Code|SHI'])

    def test_unavailable_extra_inclusion_stays_visible_and_selected(self):
        includes = ['Family_Code|EBC', 'Whonet_Org_Code|PAE']
        panel = self.save_rules(include_rules=includes)
        Organism_List.objects.filter(Whonet_Org_Code='pae').delete()
        edit = PrintPanelForm(instance=panel)
        self.assertIn('value="Whonet_Org_Code|PAE" selected', edit['include_rules'].as_widget())
        form = PrintPanelForm({**self.data, 'include_rules': includes}, instance=panel)
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.save().include_rules, includes)
