from django.test import TestCase

from apps.home.models import Antibiotic_List, BreakpointsTable, Organism_List
from apps.home_final.utils import resolve_breakpoint, resolve_breakpoint_with_reason


class CatalogMatchingTests(TestCase):
    def setUp(self):
        self.abx = Antibiotic_List.objects.create(
            Whonet_Abx="ZZZ_ND10", Abx_code="ZZZ", Show=False, Retest=False,
            Show_Site=False, Show_Ars=False, Show_Panel=False, Show_All=False,
        )
        Organism_List.objects.create(
            Whonet_Org_Code="zzt", Organism="Synthetic test organism",
            Family_Code="ZZF", Genus_Group="ZZG", Species_Group="ZZS",
        )

    def create_bp(self, **changes):
        fields = dict(Antibiotic_list=self.abx, Whonet_Abx="ZZZ_ND10",
                      Org="ZZF", Year="2026", Guidelines="CLSI", Test_Method="DISK",
                      R_val="14", I_val="15-17", S_val="18", Potency="10")
        fields.update(changes)
        return BreakpointsTable.objects.create(**fields)

    def test_real_query_ignores_visibility_and_uses_taxonomy(self):
        family = self.create_bp()
        self.assertEqual(resolve_breakpoint("zzz_nd10", 2026, "ZZT", "disk"), family)
        group = self.create_bp(Org="ZZS")
        self.assertEqual(resolve_breakpoint("ZZZ_ND10", 2026, "zzt", "DISK"), group)
        species = self.create_bp(Org="zzt")
        self.assertEqual(resolve_breakpoint("ZZZ_ND10", 2026, "zzt", "DISK"), species)
        self.assertIsNone(resolve_breakpoint("ZZZ_ND10", 2026, "zzt", "MIC"))

    def test_diagnostics_for_specimen_and_year(self):
        row = self.create_bp(Spec_code="test")
        self.assertEqual(resolve_breakpoint_with_reason("ZZZ_ND10", 2026, "zzt", "DISK"),
                         (None, "specimen_specific_only"))
        row.Spec_code = ""
        row.Year = "2027"
        row.save()
        self.assertEqual(resolve_breakpoint_with_reason("ZZZ_ND10", 2026, "zzt", "DISK"),
                         (None, "future_year_only"))
