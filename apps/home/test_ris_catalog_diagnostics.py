from datetime import date
from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase

from apps.home.ris_catalog_diagnostics import CatalogDiagnostics, make_interpretation_preview_resolver


def row(**kwargs):
    return SimpleNamespace(**dict(dict(pk=1, Org="test", Year="2026", Guidelines="CLSI",
        Spec_code="", R_val="14", I_val="15-17", S_val="18", SDD_val="", Potency="10"), **kwargs))


class CatalogDiagnosticTests(SimpleTestCase):
    def setUp(self):
        self.entry = SimpleNamespace(ab_Abx_code="TEST_ND10", ab_Retest_Abx_code="TEST_ND10")
        self.parent = SimpleNamespace(Site_Org="test", Spec_Date=date(2025, 1, 1))

    @patch("apps.home.ris_catalog_diagnostics.catalog_rows")
    def test_future_year_summary(self, rows):
        rows.return_value = [row(Year="2026", Spec_code="ur"), row(Year="2027"),
                             row(Year="2024", Spec_code="ur", R_val="", I_val="", S_val="")]
        result = CatalogDiagnostics()
        result.record("future_year_only", self.entry, self.parent, None,
                      final=False, retest=False, disk=True)
        self.assertEqual(result.details[("future_year_only",
            "specimen year=2025 earliest catalog year=2026")], 1)

    @patch("apps.home.ris_catalog_diagnostics.catalog_rows")
    def test_emerging_rules_only_summary(self, rows):
        rows.return_value = [row(Spec_code="bl|ur", R_val="", I_val="", S_val="")]
        result = CatalogDiagnostics()
        result.record("emerging_rules_only", self.entry, self.parent, None,
                      final=False, retest=False, disk=True)
        self.assertEqual(result.details[("emerging_rules_only",
            "TEST_ND10 org=test flag_spec_codes=bl|ur")], 1)

    @patch("apps.home.ris_catalog_diagnostics._organism_panel_keys", return_value=["test"])
    @patch("apps.home.ris_catalog_diagnostics.catalog_rows")
    def test_preview_resolver_ignores_flag_specimen(self, rows, organism_keys):
        candidate = row(Spec_code="bl|ur")
        rows.return_value = [candidate]
        resolver = make_interpretation_preview_resolver()
        self.assertEqual(resolver("TEST_ND10", 2026, "test", "DISK"), (candidate, "matched"))
