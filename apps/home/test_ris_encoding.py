from types import SimpleNamespace
from unittest import TestCase

from apps.home.ris_encoding import apply_legacy_encoding_flags


def rule(**changes):
    return SimpleNamespace(**dict(dict(
        Emerging_Org_Flag=True, Emerging_Abx_Flag=True,
        Emerging_Pheno_Flag="R", Emerging_Pheno_Flag_Other="legacy",
        Alert_val="4"), **changes))


class RISFlagSeparationTests(TestCase):
    def test_site_does_not_change_retest_flags(self):
        entry = SimpleNamespace(ab_AlertMIC=True, ab_Org_Flag=True, ab_Abx_Flag=True)
        apply_legacy_encoding_flags(entry, None, rule())
        self.assertEqual(entry.ab_Alert_val, "4")
        self.assertTrue(entry.ab_Org_Flag)
        self.assertTrue(entry.ab_Abx_Flag)

    def test_raw_mic_rule_retains_precedence(self):
        entry = SimpleNamespace(ab_Retest_AlertMIC=True)
        apply_legacy_encoding_flags(entry, rule(), rule(Emerging_Abx_Flag=False,
            Emerging_Pheno_Flag="S"), retest=True)
        self.assertTrue(entry.ab_Org_Flag)
        self.assertFalse(entry.ab_Abx_Flag)
        self.assertEqual(entry.ab_Abx_Phenotype, "S")
        self.assertEqual(entry.ab_Retest_Alert_val, "4")

    def test_disk_rule_without_mic_does_not_assign_alert(self):
        entry = SimpleNamespace(ab_Retest_AlertMIC=True, ab_Retest_Alert_val="stale")
        apply_legacy_encoding_flags(entry, rule(), None, retest=True)
        self.assertTrue(entry.ab_Abx_Flag)
        self.assertEqual(entry.ab_Retest_Alert_val, "")

    def test_no_legacy_rule_leaves_raw_flags_empty(self):
        entry = SimpleNamespace(ab_Retest_AlertMIC=True, ab_Org_Flag=True)
        apply_legacy_encoding_flags(entry, None, None, retest=True)
        self.assertFalse(entry.ab_Org_Flag)
        self.assertIsNone(entry.ab_Abx_Phenotype)
        self.assertIsNone(entry.ab_Abx_Phenotype_Other)

    def test_final_retains_existing_other_phenotype_behavior(self):
        entry = SimpleNamespace(ab_Retest_AlertMIC=False, ab_Abx_Phenotype_Other="keep")
        apply_legacy_encoding_flags(entry, rule(), None, retest=True, final=True)
        self.assertEqual(entry.ab_Abx_Phenotype, "R")
        self.assertEqual(entry.ab_Abx_Phenotype_Other, "keep")


class LegacyFlagLinkTests(TestCase):
    def test_new_interpretation_link_is_not_used_as_legacy_flag_link(self):
        from unittest.mock import Mock
        from apps.home.breakpoint_associations import capture_legacy_flag_links, reset_side_breakpoints
        entry = SimpleNamespace(
            ab_breakpoints_id=Mock(), breakpoint_snapshots={},
            site_disk_breakpoint_id=100, site_mic_breakpoint_id=None,
            retest_disk_breakpoint_id=200, retest_mic_breakpoint_id=None,
        )
        capture_legacy_flag_links(entry, "site", SimpleNamespace(pk=10), None)
        capture_legacy_flag_links(entry, "retest", SimpleNamespace(pk=20), None)
        self.assertEqual(entry.breakpoint_snapshots["legacy_flag_refs"],
                         dict(site_disk=10, site_mic=None, retest_disk=20, retest_mic=None))
        entry.ab_breakpoints_id.reset_mock()
        reset_side_breakpoints(entry, "site")
        entry.ab_breakpoints_id.remove.assert_called_once_with(10)
        entry.ab_breakpoints_id.add.assert_called_once_with(20)
        self.assertEqual(entry.breakpoint_snapshots["legacy_flag_refs"]["retest_disk"], 20)

    def test_shared_legacy_flag_link_survives_reset(self):
        from unittest.mock import Mock
        from apps.home.breakpoint_associations import capture_legacy_flag_links, reset_side_breakpoints
        entry = SimpleNamespace(
            ab_breakpoints_id=Mock(), breakpoint_snapshots={},
            site_disk_breakpoint_id=100, site_mic_breakpoint_id=None,
            retest_disk_breakpoint_id=200, retest_mic_breakpoint_id=None,
        )
        capture_legacy_flag_links(entry, "site", SimpleNamespace(pk=10), None)
        capture_legacy_flag_links(entry, "retest", SimpleNamespace(pk=10), None)
        reset_side_breakpoints(entry, "site")
        entry.ab_breakpoints_id.remove.assert_not_called()

    def test_flag_reference_metadata_does_not_trigger_ris_calculation(self):
        from apps.home.ris_save import changed_methods
        before = {"breakpoint_snapshots": {"site_disk": {"R": "14", "method": "DISK"}}}
        after = {"breakpoint_snapshots": {"site_disk": {"R": "14", "method": "DISK"},
                                         "legacy_flag_refs": {"site_disk": 10}}}
        self.assertEqual(changed_methods(before, after), ())
