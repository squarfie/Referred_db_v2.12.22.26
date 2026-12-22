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

    def test_interpretation_preview_ignores_specimen_flag_metadata(self):
        from apps.home.ris_catalog_diagnostics import catalog_rows, make_interpretation_preview_resolver

        catalog_rows.cache_clear()
        self.addCleanup(catalog_rows.cache_clear)
        row = self.create_bp(Spec_code="bl|ur", Emerging_specimen=True)
        preview = make_interpretation_preview_resolver()
        self.assertEqual(preview("ZZZ_ND10", 2026, "zzt", "DISK"), (row, "matched"))
        # Existing encoding and emerging-flag behavior has not been switched yet.
        self.assertIsNone(resolve_breakpoint("ZZZ_ND10", 2026, "zzt", "DISK"))

    def test_interpretation_preview_skips_threshold_free_flag_only_rows(self):
        from apps.home.ris_catalog_diagnostics import catalog_rows, make_interpretation_preview_resolver

        catalog_rows.cache_clear()
        self.addCleanup(catalog_rows.cache_clear)
        self.create_bp(Spec_code="bl|ur", Emerging_specimen=True, Org="zzt",
                       R_val="", I_val="", S_val="", SDD_val="")
        actual = self.create_bp(Year="2025")
        self.assertEqual(make_interpretation_preview_resolver()("ZZZ_ND10", 2026, "zzt", "DISK"),
                         (actual, "matched"))


    def test_encoding_uses_independent_legacy_and_interpretation_references(self):
        from apps.home_final.utils import make_cached_encoding_breakpoint_resolver

        flags = self.create_bp(Org="ZZF", Emerging_Abx_Flag=True,
                               R_val="14", S_val="18")
        interpretation = self.create_bp(Org="zzt", Spec_code="bl|ur",
                                        R_val="13", S_val="18")
        resolver = make_cached_encoding_breakpoint_resolver()
        self.assertEqual(resolver("ZZZ_ND10", 2026, "zzt", "DISK"),
                         (interpretation, flags))

    def test_encoding_does_not_cache_across_requests(self):
        from apps.home_final.utils import make_cached_encoding_breakpoint_resolver

        first = self.create_bp(Org="zzt", Spec_code="bl|ur")
        self.assertEqual(make_cached_encoding_breakpoint_resolver()(
            "ZZZ_ND10", 2026, "zzt", "DISK")[0], first)
        first.delete()
        second = self.create_bp(Org="zzt", Spec_code="bl|ur", R_val="13")
        self.assertEqual(make_cached_encoding_breakpoint_resolver()(
            "ZZZ_ND10", 2026, "zzt", "DISK")[0], second)
