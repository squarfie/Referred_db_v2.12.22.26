from datetime import date
from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase

from apps.home.ris_catalog_diagnostics import CatalogDiagnostics


class CatalogDiagnosticTests(SimpleTestCase):
    def setUp(self):
        self.entry = SimpleNamespace(ab_Abx_code="TEST_ND10", ab_Retest_Abx_code="TEST_ND10")
        self.parent = SimpleNamespace(
            Site_Org="test", Spec_Date=date(2025, 1, 1),
            Spec_Type=SimpleNamespace(Specimen_code="urn",
                                      Specimen_Code_Grp=SimpleNamespace(Specimen_code="ur")),
        )

    @patch("apps.home.ris_catalog_diagnostics.catalog_rows")
    def test_future_year_summary(self, rows):
        rows.return_value = [("2026", ""), ("2027", ""), ("2024", "ur")]
        result = CatalogDiagnostics()
        result.record("future_year_only", self.entry, self.parent, None,
                      final=False, retest=False, disk=True)
        self.assertEqual(result.details[("future_year_only",
            "specimen year=2025 earliest general catalog year=2026")], 1)

    @patch("apps.home.ris_catalog_diagnostics.catalog_rows")
    def test_specimen_group_matches_eligible_year(self, rows):
        rows.return_value = [("2025", "BL|UR"), ("2026", "urn")]
        result = CatalogDiagnostics()
        result.record("specimen_specific_only", self.entry, self.parent, None,
                      final=False, retest=False, disk=True)
        self.assertEqual(result.details[("specimen_specific_only",
            "matching specimen/group in eligible year")], 1)

    @patch("apps.home.ris_catalog_diagnostics.catalog_rows")
    def test_specimen_group_future_year_only(self, rows):
        rows.return_value = [("2026", "UR"), ("2025", "other")]
        result = CatalogDiagnostics()
        result.record("specimen_specific_only", self.entry, self.parent, None,
                      final=False, retest=False, disk=True)
        self.assertEqual(result.details[("specimen_specific_only",
            "matching specimen/group only outside eligible year")], 1)
