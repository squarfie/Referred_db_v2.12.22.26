from django.test import TestCase
from apps.home.models import BreakpointsTable, Organism_List
from apps.home_final.utils import resolve_breakpoint


class CLSIBreakpointPolicyTests(TestCase):
    def setUp(self):
        Organism_List.objects.create(Whonet_Org_Code="eco", Family_Code="ebc")

    def breakpoint(self, **overrides):
        fields = dict(Whonet_Abx="TST_ND30", Guidelines="CLSI", Year="2025",
                      Org="ebc", Test_Method="DISK", Potency="30",
                      R_val="14", I_val="15-17", S_val="18")
        fields.update(overrides)
        return BreakpointsTable.objects.create(**fields)

    def test_disk_group_match(self):
        bp = self.breakpoint()
        self.assertEqual(resolve_breakpoint("TST_ND30", 2025, "eco", "DISK"), bp)

    def test_species_precedes_group_in_same_year(self):
        self.breakpoint()
        bp = self.breakpoint(Org="eco", R_val="12")
        self.assertEqual(resolve_breakpoint("TST_ND30", 2025, "eco", "DISK"), bp)

    def test_mic_is_separate_from_disk(self):
        self.breakpoint()
        bp = self.breakpoint(Test_Method="MIC", R_val="16", I_val="8", S_val="4")
        self.assertEqual(resolve_breakpoint("TST_ND30", 2025, "eco", "MIC"), bp)

    def test_no_future_or_other_guideline(self):
        self.breakpoint(Year="2026")
        self.breakpoint(Guidelines="EUCAST")
        self.assertIsNone(resolve_breakpoint("TST_ND30", 2025, "eco", "DISK"))

    def test_previous_year(self):
        bp = self.breakpoint(Year="2024")
        self.breakpoint(Year="2026")
        self.assertEqual(resolve_breakpoint("TST_ND30", 2025, "eco", "DISK"), bp)

    def test_conflicting_thresholds(self):
        self.breakpoint()
        self.breakpoint(R_val="13")
        self.assertIsNone(resolve_breakpoint("TST_ND30", 2025, "eco", "DISK"))

    def test_conditional_breakpoint_not_used_without_context(self):
        self.breakpoint(Spec_code="ur")
        self.assertIsNone(resolve_breakpoint("TST_ND30", 2025, "eco", "DISK"))
