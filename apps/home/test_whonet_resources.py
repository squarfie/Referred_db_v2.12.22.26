from collections import defaultdict
from unittest.mock import patch

from django.test import TestCase

from .models import Antibiotic_List, BreakpointsTable
from .whonet_resources import synchronize


class WhonetResourceImportTests(TestCase):
    digest = 'a' * 64

    def setUp(self):
        self.abx = Antibiotic_List.objects.create(
            Whonet_Abx='ZZZ_NM', Abx_code='ZZZ', Test_Method='MIC',
            Antibiotic='Synthetic test antibiotic', Guidelines='CLSI')
        self.catalog = [{'WHONET_ABX_CODE': 'ZZZ',
                         'ANTIBIOTIC': 'Synthetic test antibiotic',
                         'CLASS': 'Test', 'SUBCLASS': 'Test', 'POTENCY': ''}]
        self.key = dict(Year='2025', Org='ZZZ', Whonet_Abx='ZZZ_NM',
                        Test_Method='MIC')

    def row(self, **changes):
        row = dict(GUIDELINES='CLSI', YEAR='2025', TEST_METHOD='MIC',
                   POTENCY='', ORGANISM_CODE='ZZZ',
                   ORGANISM_CODE_TYPE='WHONET_ORG_CODE',
                   BREAKPOINT_TYPE='Human', HOST='Human',
                   SITE_OF_INFECTION='', WHONET_ABX_CODE='ZZZ',
                   WHONET_TEST='ZZZ_NM', R='32', I='-', SDD='8-16', S='4')
        row.update(changes)
        return row

    def run_import(self, *rows, apply=False, review=None):
        with patch('apps.home.whonet_resources.read_resources',
                   return_value=(self.digest, ([], self.catalog, list(rows)))):
            return synchronize(apply=apply, expected_digest=self.digest,
                               review=review)[1]

    def existing(self, **changes):
        fields = dict(self.key, Guidelines='CLSI', Antibiotic_list=self.abx,
                      Org_Code_type='WHONET_ORG_CODE', R_val='32',
                      I_val='', SDD_val='8-16', S_val='4')
        fields.update(changes)
        return BreakpointsTable.objects.create(**fields)

    def test_preview_does_not_write(self):
        review = defaultdict(list)
        counts = self.run_import(self.row(), review=review)
        self.assertEqual(counts['New breakpoints'], 1)
        self.assertEqual(review['new_breakpoints'][0]['SDD'], '8-16')
        self.assertFalse(BreakpointsTable.objects.filter(**self.key).exists())

    def test_non_clsi_does_not_block_general_clsi(self):
        old = self.existing(Guidelines='EUCAST')
        self.assertEqual(self.run_import(self.row(), apply=True)['New breakpoints'], 1)
        old.refresh_from_db()
        self.assertEqual(old.Guidelines, 'EUCAST')
        self.assertEqual(BreakpointsTable.objects.filter(**self.key).count(), 2)

    def test_specimen_specific_does_not_block_general_clsi(self):
        old = self.existing(Spec_code='ur')
        self.assertEqual(self.run_import(self.row(), apply=True)['New breakpoints'], 1)
        old.refresh_from_db()
        self.assertEqual(old.Spec_code, 'ur')
        self.assertEqual(BreakpointsTable.objects.filter(**self.key).count(), 2)

    def test_sdd_range_is_stored(self):
        self.run_import(self.row(), apply=True)
        bp = BreakpointsTable.objects.get(**self.key)
        self.assertEqual(bp.SDD_val, '8-16')
        self.assertEqual(bp.I_val, '')

    def test_dash_sdd_is_empty(self):
        self.run_import(self.row(SDD='-'), apply=True)
        self.assertEqual(BreakpointsTable.objects.get(**self.key).SDD_val, '')

    def test_invalid_or_reversed_ranges_are_skipped(self):
        for changes in ({'SDD': '16-8'}, {'I': '16-8'}, {'SDD': 'bad'}):
            with self.subTest(changes=changes):
                counts = self.run_import(self.row(**changes), apply=True)
                self.assertEqual(counts['Unsupported threshold rows skipped'], 1)
                self.assertEqual(counts['New breakpoints'], 0)
        self.assertFalse(BreakpointsTable.objects.filter(**self.key).exists())

    def test_existing_different_thresholds_are_preserved(self):
        old = self.existing(S_val='2')
        review = defaultdict(list)
        counts = self.run_import(self.row(), apply=True, review=review)
        self.assertEqual(counts['Existing breakpoint differences retained'], 1)
        self.assertEqual(counts['New breakpoints'], 0)
        self.assertEqual(len(review['breakpoint_differences']), 1)
        old.refresh_from_db()
        self.assertEqual(old.S_val, '2')
        self.assertEqual(BreakpointsTable.objects.filter(**self.key).count(), 1)

    def test_repeated_import_is_idempotent(self):
        self.assertEqual(self.run_import(self.row(), apply=True)['New breakpoints'], 1)
        counts = self.run_import(self.row(), apply=True)
        self.assertEqual(counts['New breakpoints'], 0)
        self.assertEqual(counts['Existing matching breakpoints retained'], 1)
        self.assertEqual(BreakpointsTable.objects.filter(**self.key).count(), 1)
