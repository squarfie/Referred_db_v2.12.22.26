from django.contrib.auth.models import Group, User
from django.test import TestCase
from django.urls import reverse

from .models import Antibiotic_List, AntibioticPrintPanel, Organism_List
from .arsp_panel_groups import ARSP_GROUPS, arsp_group
from .print_panels import PrintPanels
from .print_panel_settings import PrintPanelForm
from .views import _aligned_pdf_abx_codes


class PrintPanelTests(TestCase):
    def setUp(self):
        Organism_List.objects.create(Whonet_Org_Code='eco', Organism='Escherichia coli', Family_Code='ENT')
        for test, base, method in [('AMK_NM', 'AMK', 'MIC'), ('AMK_ND30', 'AMK', 'DISK'),
                                   ('CIP_NM', 'CIP', 'MIC'), ('GEN_NM', 'GEN', 'MIC')]:
            Antibiotic_List.objects.create(Whonet_Abx=test, Abx_code=base, Test_Method=method, Antibiotic=base)

    def align(self, panels, encoded=('GEN',)):
        return panels.align('eco', 'eco', ['AMK', 'GEN'], ['AMK', 'GEN'], encoded,
                            ['AMK', 'CIP', 'GEN'], ['AMK', 'CIP', 'GEN'], _aligned_pdf_abx_codes)

    def test_fallback_and_specific_panel_order(self):
        self.assertEqual(self.align(PrintPanels()), ['AMK', 'GEN'])
        AntibioticPrintPanel.objects.create(name='Family', scope='Family_Code', organism_code='ENT', test_codes=['AMK_NM'])
        AntibioticPrintPanel.objects.create(name='E. coli', scope='Whonet_Org_Code', organism_code='ECO',
                                             test_codes=['CIP_NM', 'AMK_NM', 'AMK_ND30'], final_enabled=False)
        self.assertEqual(self.align(PrintPanels()), ['CIP', 'AMK', 'GEN'])
        self.assertEqual(self.align(PrintPanels(final=True)), ['AMK', 'GEN'])

    def test_form_saves_order_and_rejects_duplicate_scope(self):
        data = {'name': 'E. coli', 'scope_key': 'Whonet_Org_Code|ECO',
                'test_codes': ['CIP_NM', 'AMK_NM'], 'raw_enabled': 'on', 'active': 'on'}
        form = PrintPanelForm(data)
        self.assertTrue(form.is_valid(), form.errors)
        panel = form.save()
        self.assertEqual(panel.test_codes, ['CIP_NM', 'AMK_NM'])
        self.assertFalse(PrintPanelForm(data).is_valid())
        self.assertTrue(PrintPanelForm(data, instance=panel).is_valid())

    def test_settings_page_and_post(self):
        user = User.objects.create_user('panel-checker', password='test')
        user.groups.add(Group.objects.get_or_create(name='Checker')[0])
        self.client.force_login(user)
        url = reverse('print_panel_settings')
        self.assertContains(self.client.get(url, {'scope': 'Whonet_Org_Code|ECO'}), 'Available antibiotic tests')
        response = self.client.post(url, {'name': 'E. coli', 'scope_key': 'Whonet_Org_Code|ECO',
                                         'test_codes': ['CIP_NM', 'AMK_NM'], 'raw_enabled': 'on', 'active': 'on'})
        self.assertRedirects(response, url)
        self.assertEqual(AntibioticPrintPanel.objects.get().test_codes, ['CIP_NM', 'AMK_NM'])

    def login_panel_checker(self):
        user = User.objects.create_user('group-panel-checker', password='test')
        user.groups.add(Group.objects.get_or_create(name='Checker')[0])
        self.client.force_login(user)

    def test_selecting_group_opens_its_saved_panel_without_creating_records(self):
        self.login_panel_checker()
        panel = AntibioticPrintPanel.objects.create(
            name='Enterobacterales', scope='ARSP_Group', organism_code='EBC',
            test_codes=['CIP_NM', 'AMK_ND30'], raw_enabled=False, final_enabled=True,
        )
        response = self.client.get(reverse('print_panel_settings'), {'scope': 'ARSP_Group|EBC'})
        self.assertEqual(response.status_code, 200)
        self.assertIsNotNone(response.context['panel'])
        self.assertEqual(response.context['panel'].pk, panel.pk)
        self.assertEqual(response.context['form']['name'].value(), 'Enterobacterales')
        self.assertEqual(response.context['form'].initial['test_codes'], ['CIP_NM', 'AMK_ND30'])
        self.assertFalse(response.context['form']['raw_enabled'].value())
        self.assertEqual(AntibioticPrintPanel.objects.count(), 1)

        saved = self.client.post(reverse('print_panel_edit', args=[panel.pk]), {
            'name': panel.name, 'scope_key': 'ARSP_Group|EBC',
            'test_codes': ['GEN_NM', 'CIP_NM'], 'final_enabled': 'on', 'active': 'on',
        })
        self.assertRedirects(saved, reverse('print_panel_settings'))
        panel.refresh_from_db()
        self.assertEqual(panel.test_codes, ['GEN_NM', 'CIP_NM'])
        self.assertFalse(panel.raw_enabled)
        self.assertEqual(AntibioticPrintPanel.objects.count(), 1)

    def test_new_group_prefills_name_and_both_printing_stages(self):
        self.login_panel_checker()
        for code, name in ARSP_GROUPS.items():
            with self.subTest(group=code):
                scope = f'ARSP_Group|{code}'
                response = self.client.get(reverse('print_panel_settings'), {'scope': scope})
                form = response.context['form']
                self.assertIsNone(response.context['panel'])
                self.assertEqual(form['scope_key'].value(), scope)
                self.assertEqual(form['name'].value(), name)
                self.assertContains(response, f'value="{name}"', html=False)
                self.assertTrue(form['raw_enabled'].value())
                self.assertTrue(form['final_enabled'].value())
        self.assertEqual(AntibioticPrintPanel.objects.count(), 0)

    def test_invalid_scope_does_not_open_or_create_a_panel(self):
        self.login_panel_checker()
        response = self.client.get(reverse('print_panel_settings'), {'scope': 'invalid|EBC'})
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.context['panel'])
        self.assertFalse(response.context['form']['scope_key'].value())
        self.assertEqual(AntibioticPrintPanel.objects.count(), 0)

    def test_invalid_panel_save_preserves_order_and_printing_stages(self):
        self.login_panel_checker()
        response = self.client.post(reverse('print_panel_settings'), {
            'name': 'Enterobacterales', 'scope_key': 'ARSP_Group|EBC',
            'test_codes': ['GEN_NM', 'CIP_NM'], 'active': 'on',
        })
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context['form'].non_field_errors())
        self.assertEqual([code for code, _ in response.context['selected_tests']], ['GEN_NM', 'CIP_NM'])
        self.assertFalse(response.context['form']['raw_enabled'].value())
        self.assertFalse(response.context['form']['final_enabled'].value())
        self.assertEqual(AntibioticPrintPanel.objects.count(), 0)

    def test_missing_scope_keeps_submitted_panel_visible_for_correction(self):
        self.login_panel_checker()
        response = self.client.post(reverse('print_panel_settings'), {
            'name': 'Unsaved panel', 'test_codes': ['GEN_NM', 'CIP_NM'],
            'raw_enabled': 'on', 'active': 'on',
        })
        self.assertEqual(response.status_code, 200)
        self.assertIn('scope_key', response.context['form'].errors)
        self.assertContains(response, 'id="selected-tests"')
        self.assertContains(response, 'value="Unsaved panel"')
        self.assertEqual([code for code, _ in response.context['selected_tests']], ['GEN_NM', 'CIP_NM'])

    def test_matrix_updates_multiple_groups_and_preserves_order(self):
        import json
        user = User.objects.create_user('matrix-checker', password='test')
        user.groups.add(Group.objects.get_or_create(name='Checker')[0])
        self.client.force_login(user)
        first = AntibioticPrintPanel.objects.create(name='E. coli', scope='Whonet_Org_Code', organism_code='ECO',
                                                    test_codes=['CIP_NM', 'AMK_NM'])
        second = AntibioticPrintPanel.objects.create(name='Enterobacterales', scope='ARSP_Group', organism_code='EBC',
                                                     test_codes=['AMK_NM', 'FDC_ND'])
        url = reverse('print_panel_matrix')
        page = self.client.get(url)
        self.assertContains(page, 'Antibiotic assignments')
        self.assertContains(page, 'E. coli')
        self.assertContains(page, 'FDC_ND')
        changes = [{'panel': first.pk, 'code': 'GEN_NM', 'checked': True},
                   {'panel': second.pk, 'code': 'CIP_NM', 'checked': True}]
        self.assertRedirects(self.client.post(url, {'changes': json.dumps(changes)}), url)
        first.refresh_from_db()
        second.refresh_from_db()
        self.assertEqual(first.test_codes, ['CIP_NM', 'AMK_NM', 'GEN_NM'])
        self.assertEqual(second.test_codes, ['AMK_NM', 'FDC_ND', 'CIP_NM'])
        invalid = [{'panel': first.pk, 'code': 'GEN_NM', 'checked': False},
                   {'panel': second.pk, 'code': 'UNKNOWN', 'checked': True}]
        self.client.post(url, {'changes': json.dumps(invalid)})
        first.refresh_from_db()
        self.assertEqual(first.test_codes, ['CIP_NM', 'AMK_NM', 'GEN_NM'])

    def test_arsp_workbook_group_precedence_and_exclusions(self):
        from django.core.management import call_command
        from io import StringIO

        Organism_List.objects.create(Whonet_Org_Code='sat', Organism='Salmonella Typhi', Family_Code='EBC', Genus_Code='SAL')
        Organism_List.objects.create(Whonet_Org_Code='pce', Organism='Burkholderia cepacia', Genus_Group='NFR', Species_Group='BCX')
        Organism_List.objects.create(Whonet_Org_Code='pae', Organism='Pseudomonas aeruginosa', Genus_Group='NFR', Genus_Code='PS-')
        self.assertEqual(arsp_group(Organism_List.objects.get(Whonet_Org_Code='sat')), 'SAL_SHI')
        self.assertEqual(arsp_group(Organism_List.objects.get(Whonet_Org_Code='pae')), 'PAE')
        self.assertIsNone(arsp_group(Organism_List.objects.get(Whonet_Org_Code='pce')))
        call_command('seed_arsp_print_panels', stdout=StringIO())
        self.assertEqual(AntibioticPrintPanel.objects.count(), 0)
        call_command('seed_arsp_print_panels', apply=True, stdout=StringIO())
        self.assertEqual(AntibioticPrintPanel.objects.count(), 17)
        call_command('seed_arsp_print_panels', apply=True, stdout=StringIO())
        self.assertEqual(AntibioticPrintPanel.objects.count(), 17)
        self.assertIn('FDC_NM', AntibioticPrintPanel.objects.get(organism_code='PMA').test_codes)
        self.assertEqual(PrintPanels().codes('sat', site=True), ['CIP'])
        self.assertIsNone(PrintPanels().codes('pce', site=True))
        preset = AntibioticPrintPanel.objects.get(organism_code='PMA')
        form = PrintPanelForm({'name': preset.name, 'scope_key': 'ARSP_Group|PMA',
                              'test_codes': preset.test_codes, 'raw_enabled': 'on',
                              'final_enabled': 'on', 'active': 'on'}, instance=preset)
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.save().test_codes, preset.test_codes)
