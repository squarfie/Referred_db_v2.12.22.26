from types import SimpleNamespace
from django.test import SimpleTestCase
from .whonet_panel_coverage import panel_coverage


class PanelCoverageTests(SimpleTestCase):
    def setUp(self):
        self.org = SimpleNamespace(Whonet_Org_Code='eco', Genus_Code='ESC',
                                   Family_Code='EBC', Species_Group='', Genus_Group='')
        self.coverage = {('WHONET_ORG_CODE', 'ECO', 'AMP_NM'): {'2025'},
                         ('FAMILY_CODE', 'EBC', 'AMP_NM'): {'2026'},
                         ('GENUS_CODE', 'ESC', 'CIP_NM'): {'2024'},
                         ('WHONET_ORG_CODE', 'KPN', 'MEM_NM'): {'2026'}}

    def test_individual_inherits_ancestors(self):
        panel = SimpleNamespace(scope='Whonet_Org_Code', organism_code='ECO')
        self.assertEqual(panel_coverage(panel, [self.org], self.coverage),
                         {'AMP_NM': ['2026', '2025'], 'CIP_NM': ['2024']})

    def test_group_does_not_inherit_members(self):
        panel = SimpleNamespace(scope='Family_Code', organism_code='EBC')
        self.assertEqual(panel_coverage(panel, [self.org], self.coverage),
                         {'AMP_NM': ['2026']})

    def test_ambiguous_organism_does_not_inherit(self):
        panel = SimpleNamespace(scope='Whonet_Org_Code', organism_code='ECO')
        self.assertEqual(panel_coverage(panel, [self.org, self.org], self.coverage),
                         {'AMP_NM': ['2025']})

    def test_custom_group_without_members(self):
        panel = SimpleNamespace(scope='ARSP_Group', organism_code='EBC')
        self.assertEqual(panel_coverage(panel, [], self.coverage), {})

    def test_custom_group_requires_common_test_and_year(self):
        other = SimpleNamespace(Whonet_Org_Code='kpn', Genus_Code='KLE',
                                Family_Code='EBC', Species_Group='', Genus_Group='')
        panel = SimpleNamespace(scope='ARSP_Group', organism_code='EBC')
        self.assertEqual(panel_coverage(panel, [self.org, other], self.coverage),
                         {'AMP_NM': ['2026']})

    def test_custom_group_excludes_salmonella(self):
        other = SimpleNamespace(Whonet_Org_Code='sal', Genus_Code='SAL',
                                Family_Code='EBC', Species_Group='', Genus_Group='')
        panel = SimpleNamespace(scope='ARSP_Group', organism_code='EBC')
        self.assertEqual(panel_coverage(panel, [self.org, other], self.coverage),
                         {'AMP_NM': ['2026', '2025'], 'CIP_NM': ['2024']})
