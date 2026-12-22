from types import SimpleNamespace
from unittest.mock import Mock

from django.test import SimpleTestCase
from apps.home import signals as raw_signals
from apps.home_final import signals as final_signals


class RISCalculationTests(SimpleTestCase):
    def test_disk_boundaries(self):
        for module in (raw_signals, final_signals):
            for value, expected in [(13, "R"), (14, "R"), (15, "I"),
                                    (17, "I"), (18, "S"), (19, "S")]:
                with self.subTest(module=module.__name__, value=value):
                    self.assertEqual(module.determine_ris(
                        value, "14", "15-17", "18", "", is_disk=True), expected)

    def test_mic_boundaries(self):
        for module in (raw_signals, final_signals):
            for value, expected in [(2, "S"), (4, "S"), (8, "I"),
                                    (16, "R"), (32, "R")]:
                with self.subTest(module=module.__name__, value=value):
                    self.assertEqual(module.determine_ris(
                        value, "16", "8", "4", ""), expected)

    def test_missing_values_and_thresholds(self):
        for module in (raw_signals, final_signals):
            self.assertEqual(module.determine_ris(None, "14", "15-17", "18", "", True), "")
            self.assertEqual(module.determine_ris(16, "", "", "", "", True), "")

    def test_disk_signal_does_not_depend_on_first_linked_breakpoint(self):
        for module in (raw_signals, final_signals):
            with self.subTest(module=module.__name__):
                entry = SimpleNamespace(
                    ab_Antibiotic="Synthetic test",
                    ab_Disk_value=18, ab_MIC_value=None,
                    ab_Retest_DiskValue=14, ab_Retest_MICValue=None,
                    ab_R_breakpoint="14", ab_I_breakpoint="15-17",
                    ab_S_breakpoint="18", ab_SDD_breakpoint="",
                    ab_Ret_R_breakpoint="14", ab_Ret_I_breakpoint="15-17",
                    ab_Ret_S_breakpoint="18", ab_Ret_SDD_breakpoint="",
                    ab_Disk_RIS="", ab_MIC_RIS="",
                    ab_Retest_Disk_RIS="", ab_Retest_MIC_RIS="",
                    ab_Disk_enRIS="R", ab_Retest_Disk_enRIS="S",
                    ab_breakpoints_id=Mock(), save=Mock(),
                )
                entry.ab_breakpoints_id.first.return_value = SimpleNamespace(Disk_Abx=False)
                module.update_ris_interpretation(None, entry)
                self.assertEqual(entry.ab_Disk_RIS, "S")
                self.assertEqual(entry.ab_Retest_Disk_RIS, "R")
                self.assertEqual(entry.ab_Disk_enRIS, "R")
                self.assertEqual(entry.ab_Retest_Disk_enRIS, "S")
                entry.save.assert_called_once()

    def test_stale_calculated_ris_is_cleared(self):
        for module in (raw_signals, final_signals):
            with self.subTest(module=module.__name__):
                entry = SimpleNamespace(
                    ab_Antibiotic="Synthetic test",
                    ab_Disk_value=18, ab_MIC_value=None,
                    ab_Retest_DiskValue=None, ab_Retest_MICValue=8,
                    ab_R_breakpoint=None, ab_I_breakpoint=None,
                    ab_S_breakpoint=None, ab_SDD_breakpoint=None,
                    ab_Ret_R_breakpoint=None, ab_Ret_I_breakpoint=None,
                    ab_Ret_S_breakpoint=None, ab_Ret_SDD_breakpoint=None,
                    ab_Disk_RIS="S", ab_MIC_RIS="R",
                    ab_Retest_Disk_RIS="I", ab_Retest_MIC_RIS="S",
                    ab_Disk_enRIS="R", ab_Retest_MIC_enRIS="I",
                    ab_breakpoints_id=Mock(), save=Mock(),
                )
                module.update_ris_interpretation(None, entry)
                for field in ("ab_Disk_RIS", "ab_MIC_RIS",
                              "ab_Retest_Disk_RIS", "ab_Retest_MIC_RIS"):
                    self.assertEqual(getattr(entry, field), "")
                self.assertEqual(entry.ab_Disk_enRIS, "R")
                self.assertEqual(entry.ab_Retest_MIC_enRIS, "I")
                entry.save.assert_called_once()

    def test_mic_operands(self):
        for module in (raw_signals, final_signals):
            for value, operand, expected in [
                (4, "<=", "S"), (4, "<", "S"), (4, ">", ""),
                (16, ">=", "R"), (16, ">", "R"), (8, "<=", ""),
                (8, ">=", ""), (4, "=", ""),
            ]:
                with self.subTest(value=value, operand=operand):
                    self.assertEqual(module.determine_ris(
                        value, "16", "8", "4", "", operand=operand), expected)

    def test_explicit_sdd_and_unclassified_gap(self):
        for module in (raw_signals, final_signals):
            for value, expected in [(4, "S"), (8, "SDD"), (16, "SDD"),
                                    (20, ""), (32, "R")]:
                self.assertEqual(module.determine_ris(
                    value, "32", "", "4", "8-16"), expected)
            self.assertEqual(module.determine_ris(
                8, "16", "8", "4", "8"), "")
            self.assertEqual(module.determine_ris(
                8, "", "", "4", ""), "")

    def make_mixed_entry(self):
        def bp(method, r, i, s):
            return SimpleNamespace(Test_Method=method, R_val=r, I_val=i,
                                   S_val=s, SDD_val="")
        return SimpleNamespace(
            ab_Disk_value=18, ab_MIC_value=16,
            ab_Retest_DiskValue=18, ab_Retest_MICValue=16,
            site_disk_breakpoint=bp("DISK", "14", "15-17", "18"),
            site_mic_breakpoint=bp("MIC", "16", "8", "4"),
            retest_disk_breakpoint=bp("DISK", "18", "19-20", "21"),
            retest_mic_breakpoint=bp("MIC", "64", "32", "16"),
            ab_Disk_RIS="", ab_MIC_RIS="",
            ab_Retest_Disk_RIS="", ab_Retest_MIC_RIS="",
            ab_Disk_enRIS="I", ab_MIC_enRIS="I",
            ab_Retest_Disk_enRIS="I", ab_Retest_MIC_enRIS="I",
            save=Mock(),
        )

    def test_four_independent_method_references(self):
        for module in (raw_signals, final_signals):
            entry = self.make_mixed_entry()
            module.update_ris_interpretation(None, entry)
            self.assertEqual((entry.ab_Disk_RIS, entry.ab_MIC_RIS,
                              entry.ab_Retest_Disk_RIS, entry.ab_Retest_MIC_RIS),
                             ("S", "R", "R", "S"))
            self.assertEqual((entry.ab_Disk_enRIS, entry.ab_MIC_enRIS,
                              entry.ab_Retest_Disk_enRIS, entry.ab_Retest_MIC_enRIS),
                             ("I", "I", "I", "I"))

    def test_missing_method_does_not_borrow_other_thresholds(self):
        for module in (raw_signals, final_signals):
            entry = self.make_mixed_entry()
            entry.site_mic_breakpoint = None
            module.update_ris_interpretation(None, entry)
            self.assertEqual(entry.ab_Disk_RIS, "S")
            self.assertEqual(entry.ab_MIC_RIS, "")

    def test_wrong_method_reference_is_rejected(self):
        for module in (raw_signals, final_signals):
            entry = self.make_mixed_entry()
            entry.site_disk_breakpoint = entry.site_mic_breakpoint
            module.update_ris_interpretation(None, entry)
            self.assertEqual(entry.ab_Disk_RIS, "")
            self.assertEqual(entry.ab_MIC_RIS, "R")

    def test_ambiguous_legacy_thresholds_are_not_used(self):
        for module in (raw_signals, final_signals):
            entry = self.make_mixed_entry()
            entry.site_disk_breakpoint = None
            entry.site_mic_breakpoint = None
            entry.ab_R_breakpoint = "14"
            entry.ab_I_breakpoint = "15-17"
            entry.ab_S_breakpoint = "18"
            entry.ab_SDD_breakpoint = ""
            module.update_ris_interpretation(None, entry)
            self.assertEqual(entry.ab_Disk_RIS, "")
            self.assertEqual(entry.ab_MIC_RIS, "")

    def test_snapshot_survives_breakpoint_threshold_change(self):
        for module in (raw_signals, final_signals):
            entry = self.make_mixed_entry()
            entry.breakpoint_snapshots = {
                "site_disk": {"method": "DISK", "R": "14", "I": "15-17",
                              "S": "18", "SDD": ""},
            }
            entry.site_disk_breakpoint.R_val = "18"
            entry.site_disk_breakpoint.I_val = "19-20"
            entry.site_disk_breakpoint.S_val = "21"
            module.update_ris_interpretation(None, entry)
            self.assertEqual(entry.ab_Disk_RIS, "S")

    def test_snapshot_survives_deleted_reference(self):
        for module in (raw_signals, final_signals):
            entry = self.make_mixed_entry()
            entry.breakpoint_snapshots = {
                "site_disk": {"method": "DISK", "R": "14", "I": "15-17",
                              "S": "18", "SDD": ""},
            }
            entry.site_disk_breakpoint = None
            module.update_ris_interpretation(None, entry)
            self.assertEqual(entry.ab_Disk_RIS, "S")

    def test_explicit_missing_snapshot_blocks_legacy_fallback(self):
        for module in (raw_signals, final_signals):
            entry = self.make_mixed_entry()
            entry.site_disk_breakpoint = None
            entry.site_mic_breakpoint = None
            entry.ab_MIC_value = None
            entry.ab_R_breakpoint = "14"
            entry.ab_I_breakpoint = "15-17"
            entry.ab_S_breakpoint = "18"
            entry.ab_SDD_breakpoint = ""
            entry.breakpoint_snapshots = {"site_disk": None}
            module.update_ris_interpretation(None, entry)
            self.assertEqual(entry.ab_Disk_RIS, "")
