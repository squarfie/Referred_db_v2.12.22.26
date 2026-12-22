from types import SimpleNamespace
from unittest import TestCase

from apps.home.breakpoint_selection import select_catalog_breakpoint


def bp(pk, year, **kwargs):
    fields = dict(pk=pk, Guidelines="CLSI", Org="GROUP", Year=str(year),
                  Potency="10", R_val="14", I_val="15-17", S_val="18", SDD_val="",
                  Spec_code="")
    fields.update(kwargs)
    return SimpleNamespace(**fields)


class FutureYearSelectionTests(TestCase):
    def choose(self, rows, target=2024, *, allow=True, interpretation=True):
        return select_catalog_breakpoint(rows, ["GROUP", "SPEC"], target, int,
                                         interpretation_only=interpretation,
                                         allow_future_year=allow)

    def test_exact_year_beats_previous_and_future(self):
        exact = bp(2, 2024)
        self.assertEqual(self.choose([bp(1, 2023), exact, bp(3, 2025)]), (exact, "matched"))

    def test_previous_year_prioritized_even_if_future_is_closer(self):
        previous = bp(2, 2021)
        self.assertEqual(self.choose([bp(1, 2020), bp(3, 2025), previous]),
                         (previous, "matched"))

    def test_earliest_future_only_when_no_previous_year(self):
        earliest = bp(1, 2025)
        self.assertEqual(self.choose([bp(2, 2026), earliest]), (earliest, "matched"))

    def test_default_behavior_and_legacy_flag_lookup_unchanged(self):
        future = bp(1, 2025)
        self.assertEqual(self.choose([future], allow=False), (None, "future_year_only"))
        self.assertEqual(self.choose([future], interpretation=False), (None, "future_year_only"))

    def test_existing_blank_prior_row_does_not_fall_forward(self):
        blank = bp(1, 2023, R_val="", I_val="", S_val="", SDD_val="")
        self.assertEqual(self.choose([blank, bp(2, 2025)]), (blank, "no_thresholds"))

    def test_earliest_future_blank_does_not_skip_to_later_thresholds(self):
        blank = bp(1, 2025, R_val="", I_val="", S_val="", SDD_val="")
        self.assertEqual(self.choose([blank, bp(2, 2026)]), (blank, "no_thresholds"))

    def test_future_conflict_remains_unresolved(self):
        self.assertEqual(self.choose([bp(1, 2025), bp(2, 2025, R_val="13")]),
                         (None, "conflicting_breakpoints"))

    def test_future_year_preserves_organism_ranking_and_flag_exclusion(self):
        species = bp(3, 2025, Org="SPEC", Spec_code="bl")
        flag = bp(1, 2024, Spec_code="bl", R_val="", I_val="", S_val="", SDD_val="")
        self.assertEqual(self.choose([flag, bp(2, 2025), species, bp(4, 2025, Org="OTHER")]),
                         (species, "matched"))

    def test_no_organism_match_does_not_guess(self):
        self.assertEqual(self.choose([bp(1, 2025, Org="OTHER")]), (None, "no_organism_match"))

    def test_missing_specimen_year_keeps_latest_existing_behavior(self):
        latest = bp(2, 2026)
        self.assertEqual(self.choose([bp(1, 2025), latest], target=None), (latest, "matched"))
