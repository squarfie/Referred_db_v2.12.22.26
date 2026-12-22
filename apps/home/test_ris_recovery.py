from datetime import date
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock

from apps.home.breakpoint_selection import select_catalog_breakpoint
from apps.home.ris_recovery import preview_missing_ris


def bp(pk=1, **kwargs):
    return SimpleNamespace(**dict(dict(
        pk=pk, Guidelines="CLSI", Org="FAM", Spec_code="", Year="2026",
        Potency="10", R_val="14", I_val="15-17", S_val="18", SDD_val="",
    ), **kwargs))


class CatalogSelectionTests(TestCase):
    def choose(self, rows):
        return select_catalog_breakpoint(rows, ["FAM", "GROUP", "org"], 2026, int)

    def test_species_and_group_matches_independent_of_panels(self):
        family, group, species = bp(1), bp(2, Org="GROUP"), bp(3, Org="ORG")
        self.assertEqual(self.choose([family, group, species]), (species, "matched"))
        self.assertEqual(self.choose([family, group]), (group, "matched"))

    def test_exact_year_then_previous_year(self):
        current, previous = bp(1), bp(2, Org="org", Year="2025")
        self.assertEqual(self.choose([current, previous]), (current, "matched"))
        self.assertEqual(self.choose([previous, bp(3, Year="2027")]), (previous, "matched"))

    def test_diagnostic_reasons(self):
        for rows, expected in (
            ([], "no_antibiotic_method"), ([bp(Guidelines="other")], "no_clsi"),
            ([bp(Org="other")], "no_organism_match"), ([bp(Spec_code="urine")], "specimen_specific_only"),
            ([bp(Year="2027")], "future_year_only"),
            ([bp(), bp(2, R_val="13")], "conflicting_breakpoints"),
        ):
            with self.subTest(expected=expected):
                self.assertEqual(self.choose(rows), (None, expected))


class RISRecoveryTests(TestCase):
    def setUp(self):
        self.entry = SimpleNamespace(
            ab_Disk_value=21, ab_MIC_value=None, ab_Disk_RIS="", ab_Abx_code="TEST_ND10",
            ab_R_breakpoint=None, ab_I_breakpoint=None, ab_S_breakpoint=None, ab_SDD_breakpoint=None,
            ab_Retest_DiskValue=21, ab_Retest_MICValue=None, ab_Retest_Disk_RIS="",
            ab_Retest_Abx_code="TEST_ND10", ab_Ret_R_breakpoint=None, ab_Ret_I_breakpoint=None,
            ab_Ret_S_breakpoint=None, ab_Ret_SDD_breakpoint=None, breakpoint_snapshots={},
            save=Mock(),
        )
        self.parent = SimpleNamespace(Site_Org="site", ars_OrgCode="lab", Spec_Date=date(2026, 1, 1))
        self.breakpoint = bp()
        self.resolver = Mock(return_value=(self.breakpoint, "matched"))

    def test_site_and_retest_context_are_independent(self):
        for retest, org in ((False, "site"), (True, "lab")):
            result = preview_missing_ris(self.entry, self.parent, self.resolver, retest=retest, disk=True)
            self.assertEqual(result, ("catalog_proposed", "S", self.breakpoint))
            self.resolver.assert_called_with("TEST_ND10", 2026, org, "DISK")
        self.entry.save.assert_not_called()
        self.assertEqual(self.entry.ab_Disk_RIS, "")

    def test_final_context(self):
        parent = SimpleNamespace(f_Site_Org="final", f_Spec_Date=date(2025, 1, 1))
        preview_missing_ris(self.entry, parent, self.resolver, disk=True, final=True)
        self.resolver.assert_called_once_with("TEST_ND10", 2025, "final", "DISK")

    def test_saved_result_not_replaced(self):
        self.entry.ab_Disk_RIS = "R"
        self.assertEqual(preview_missing_ris(self.entry, self.parent, self.resolver, disk=True),
                         ("already_stored", "", None))
        self.resolver.assert_not_called()

    def test_saved_thresholds_preferred(self):
        self.entry.ab_S_breakpoint = "18"
        self.assertEqual(preview_missing_ris(self.entry, self.parent, self.resolver, disk=True),
                         ("saved_metadata", "S", None))
        self.resolver.assert_not_called()

    def test_unusable_snapshot_not_silently_replaced(self):
        self.entry.breakpoint_snapshots = {"site_disk": {}}
        self.assertEqual(preview_missing_ris(self.entry, self.parent, self.resolver, disk=True),
                         ("unusable_explicit_metadata", "", None))
        self.resolver.assert_not_called()

    def test_missing_context_does_not_guess(self):
        self.parent.Site_Org = ""
        self.assertEqual(preview_missing_ris(self.entry, self.parent, self.resolver, disk=True),
                         ("missing_parent_context", "", None))
        self.resolver.assert_not_called()

    def test_match_without_interpretable_thresholds(self):
        self.breakpoint.S_val = ""
        self.assertEqual(preview_missing_ris(self.entry, self.parent, self.resolver, disk=True),
                         ("matched_but_not_interpretable", "", self.breakpoint))

    def test_specimen_fallback_uses_exact_and_group_codes(self):
        self.parent.Spec_Type = SimpleNamespace(
            Specimen_code="th", Specimen_Code_Grp=SimpleNamespace(Specimen_code="RP"))
        self.resolver.return_value = (None, "specimen_specific_only")
        fallback = Mock(return_value=(self.breakpoint, "matched"))
        self.assertEqual(preview_missing_ris(
            self.entry, self.parent, self.resolver, disk=True, specimen_resolver=fallback),
            ("specimen_catalog_proposed", "S", self.breakpoint))
        fallback.assert_called_once_with("TEST_ND10", 2026, "site", "DISK", ("rp", "th"))
        self.entry.save.assert_not_called()

    def test_specimen_preview_does_not_replace_general_match(self):
        fallback = Mock()
        self.assertEqual(preview_missing_ris(
            self.entry, self.parent, self.resolver, disk=True, specimen_resolver=fallback),
            ("catalog_proposed", "S", self.breakpoint))
        fallback.assert_not_called()


class SpecimenSelectionTests(TestCase):
    def choose(self, rows, keys):
        return select_catalog_breakpoint(rows, ["FAM", "org"], 2026, int, specimen_keys=keys)

    def test_pipe_delimited_matching_is_exact_and_case_insensitive(self):
        row = bp(Spec_code="bl|sf|fl|rp|ti|ur")
        self.assertEqual(self.choose([row], ("UR",)), (row, "matched"))
        self.assertEqual(self.choose([row], ("r",)), (None, "no_specimen_match"))
        self.assertEqual(self.choose([row], ("wd",)), (None, "no_specimen_match"))

    def test_specimen_preview_still_excludes_future_years(self):
        self.assertEqual(self.choose([bp(Spec_code="bl|ur", Year="2027")], ("bl",)),
                         (None, "future_year_only"))

    def test_specimen_conflicts_remain_unresolved(self):
        self.assertEqual(self.choose([bp(Spec_code="ur"), bp(2, Spec_code="ur|bl", R_val="13")], ("ur",)),
                         (None, "conflicting_breakpoints"))
