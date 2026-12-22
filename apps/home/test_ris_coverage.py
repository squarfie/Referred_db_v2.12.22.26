from types import SimpleNamespace
from unittest import TestCase

from apps.home.ris_coverage import CatalogCoverage, comparison, review_reason


def bp(pk, **kwargs):
    values = dict(pk=pk, Whonet_Abx="ABC_ND30", Antibiotic_list_id="ABC_ND30",
                  Abx_code="ABC", Test_Method="DISK", Guidelines="CLSI", Org="GROUP",
                  Year="2025", Potency="30", R_val="10", I_val="11-14", SDD_val="", S_val="15",
                  Spec_code="", Emerging_specimen=False)
    values.update(kwargs)
    return SimpleNamespace(**values)


def registry(**kwargs):
    values = dict(Whonet_Abx="ABC_ND30", Abx_code="ABC", Test_Method="DISK", Potency="30")
    values.update(kwargs)
    return SimpleNamespace(**values)


class CoverageTests(TestCase):
    def catalog(self, rows, antibiotics=()):
        return CatalogCoverage(rows, antibiotics, lambda year: int(year) if str(year).isdigit() else None)

    def test_historical_gap_is_not_clinical_unavailability(self):
        evidence, rows = self.catalog([bp(1), bp(2, Year="2026")]).evidence(
            "abc_nd30", "disk", ["group"], 2024)
        self.assertEqual(evidence["matched_catalog_years"], "2025|2026")
        self.assertEqual(evidence["historically_eligible_rows"], 0)
        self.assertEqual(evidence["nonblank_threshold_years"], "2025|2026")
        self.assertEqual(len(rows), 2)
        self.assertEqual(review_reason("future_year_only"), "historical_catalog_coverage_gap")

    def test_blank_general_rows_differ_from_flag_only(self):
        empty = dict(R_val="", I_val="-", SDD_val="", S_val="")
        data, _ = self.catalog([bp(1, **empty), bp(2, Spec_code="bl", **empty),
                                bp(3, Year="2024")]).evidence("ABC_ND30", "DISK", ["GROUP"], 2025)
        self.assertEqual(data["matched_flag_only_rows"], 1)
        self.assertEqual(data["historically_eligible_rows"], 2)
        self.assertEqual(data["historically_eligible_nonblank_rows"], 1)
        self.assertEqual(data["nonblank_threshold_years"], "2024")
        self.assertEqual(data["matched_breakpoint_ids"], "1|2|3")

    def test_different_potency_is_hint_not_exact_match(self):
        data, rows = self.catalog([bp(1)], [registry(Whonet_Abx="ABC_ND5", Potency="5")]).evidence(
            "ABC_ND5", "DISK", ["GROUP"], 2025)
        self.assertEqual(data["registry_exact_code_count"], 1)
        self.assertEqual(data["exact_code_catalog_rows"], 0)
        self.assertEqual(rows, [])
        self.assertEqual(data["alternate_test_codes_review_only"], "ABC_ND30 [30]")
        self.assertEqual(data["alternate_family_source"], "registry")

    def test_method_and_organism_gaps_are_distinct(self):
        data, rows = self.catalog([bp(1, Org="OTHER"), bp(2, Test_Method="MIC")]).evidence(
            "ABC_ND30", "DISK", ["GROUP"], 2025)
        self.assertEqual(data["exact_code_methods"], "DISK|MIC")
        self.assertEqual(data["catalog_organisms"], "OTHER")
        self.assertEqual(data["organism_matched_rows"], 0)
        self.assertEqual(rows, [])

    def test_fk_identity_deduplicates_and_non_clsi_is_not_eligible(self):
        data, rows = self.catalog([bp(1), bp(2, Whonet_Abx="OLD"),
                                   bp(3, Guidelines="OTHER")]).evidence(
            "ABC_ND30", "DISK", ["GROUP"], 2025)
        self.assertEqual(data["exact_code_catalog_rows"], 3)
        self.assertEqual(data["exact_method_clsi_rows"], 2)
        self.assertEqual([row.pk for row in rows], [1, 2])

    def test_threshold_bearing_flag_spec_code_does_not_block_interpretation(self):
        data, _ = self.catalog([bp(1, Spec_code="bl")]).evidence(
            "ABC_ND30", "DISK", ["GROUP"], 2025)
        self.assertEqual(data["historically_eligible_nonblank_rows"], 1)
        self.assertEqual(data["matched_flag_only_rows"], 0)

    def test_whitespace_code_is_review_hint_not_actual_match(self):
        data, rows = self.catalog([bp(1, Whonet_Abx=" ABC_ND30 ", Antibiotic_list_id=None)]).evidence(
            "ABC_ND30", "DISK", ["GROUP"], 2025)
        self.assertEqual(data["normalized_only_code_rows"], 1)
        self.assertEqual(data["exact_code_catalog_rows"], 0)
        self.assertEqual(rows, [])

    def test_comparison_does_not_call_encoded_result_a_calculation(self):
        self.assertEqual(comparison("S", ""), "no_proposal_encoded_present")
        self.assertEqual(comparison("", ""), "no_proposal_encoded_missing")
        self.assertEqual(comparison("s", "S"), "encoded_agrees")
        self.assertEqual(comparison("R", "S"), "encoded_differs")
        self.assertEqual(comparison("", "S"), "encoded_missing")
        self.assertEqual(review_reason("unrecognized"), "unclassified_review_required")
