from types import SimpleNamespace

from django.test import SimpleTestCase

from apps.home.whonet_resources import antibiotic_identity_issue


class WhonetIdentityTests(SimpleTestCase):
    def reference(self, potency='30.0', base='CZA', method='DISK'):
        return SimpleNamespace(Abx_code=base, Test_Method=method, Potency=potency)

    def test_legacy_single_dose_micrograms(self):
        for legacy, source in [('30.0', '30µg'), ('5', '5 μg'), ('10.00', '10µg')]:
            with self.subTest(legacy=legacy, source=source):
                self.assertEqual(antibiotic_identity_issue(
                    self.reference(legacy), 'CZA', 'DISK', source), '')

    def test_combination_dose_not_inferred(self):
        self.assertEqual(antibiotic_identity_issue(
            self.reference(), 'CZA', 'DISK', '30/20µg'), 'Disk potency mismatch')

    def test_exact_combination_dose(self):
        self.assertEqual(antibiotic_identity_issue(
            self.reference('30/20µg'), 'CZA', 'DISK', '30/20 μg'), '')

    def test_units_not_equated(self):
        self.assertEqual(antibiotic_identity_issue(
            self.reference('10.0'), 'CZA', 'DISK', '10 units'), 'Disk potency mismatch')

    def test_missing_disk_potency(self):
        self.assertEqual(antibiotic_identity_issue(
            self.reference(''), 'CZA', 'DISK', '30µg'), 'Missing disk potency')

    def test_base_code_mismatch(self):
        self.assertEqual(antibiotic_identity_issue(
            self.reference(), 'KAN', 'DISK', '30µg'), 'Base code mismatch')

    def test_method_mismatch(self):
        self.assertEqual(antibiotic_identity_issue(
            self.reference(), 'CZA', 'MIC', ''), 'Test method mismatch')

    def test_mic_does_not_require_disk_potency(self):
        self.assertEqual(antibiotic_identity_issue(
            self.reference('', method='MIC'), 'CZA', 'MIC', ''), '')

    def test_missing_reference(self):
        self.assertEqual(antibiotic_identity_issue(
            None, 'CZA', 'DISK', '30µg'), 'Missing antibiotic reference')
