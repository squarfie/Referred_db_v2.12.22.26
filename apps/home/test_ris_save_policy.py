from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock

from apps.home.ris_save import METHODS, changed_methods, prepare_ris_save, update_saved_ris


class RISSavePolicyTests(TestCase):
    def test_unrelated_field_preserves_all(self):
        before = {"ab_Disk_value": 18, "ab_Disk_RIS": "S"}
        after = dict(before, ab_AlertMIC=True)
        self.assertEqual(changed_methods(before, after), ())

    def test_retest_value_does_not_recompute_site(self):
        before = {"ab_Disk_value": 18, "ab_Retest_DiskValue": 18}
        after = dict(before, ab_Retest_DiskValue=14)
        self.assertEqual(changed_methods(before, after), (METHODS[2],))

    def test_mic_operand_does_not_recompute_disk(self):
        before = {"ab_Disk_value": 18, "ab_MIC_value": 4}
        after = dict(before, ab_MIC_operand="<=")
        self.assertEqual(changed_methods(before, after), (METHODS[1],))

    def test_snapshot_change_is_method_specific(self):
        before = {"breakpoint_snapshots": {"site_disk": {"R": "14"}, "site_mic": {"R": "16"}}}
        after = {"breakpoint_snapshots": {"site_disk": {"R": "15"}, "site_mic": {"R": "16"}}}
        self.assertEqual(changed_methods(before, after), (METHODS[0],))

    def test_threshold_change_does_not_replace_explicit_snapshot(self):
        before = {"breakpoint_snapshots": {"site_disk": {"R": "14"}}, "ab_R_breakpoint": "14"}
        after = dict(before, ab_R_breakpoint="16")
        self.assertEqual(changed_methods(before, after), (METHODS[1],))

    def test_copy_guard_preserves_even_blank_interpretations(self):
        instance = SimpleNamespace(_preserve_ris_on_save=True, ab_Disk_RIS="S", ab_MIC_RIS="", save=Mock())
        sender = Mock()
        prepare_ris_save(sender, instance, using="default")
        update_saved_ris(sender, instance, using="default")
        self.assertEqual(instance.ab_Disk_RIS, "S")
        self.assertEqual(instance.ab_MIC_RIS, "")
        instance.save.assert_not_called()
        sender._base_manager.using.assert_not_called()

    def test_unrelated_partial_save_does_not_query_or_recalculate(self):
        instance = SimpleNamespace(ab_Disk_RIS="S", save=Mock())
        sender = Mock()
        prepare_ris_save(sender, instance, using="default", update_fields={"ab_AlertMIC"})
        update_saved_ris(sender, instance, using="default", update_fields={"ab_AlertMIC"})
        self.assertEqual(instance.ab_Disk_RIS, "S")
        sender._base_manager.using.assert_not_called()
        instance.save.assert_not_called()

    def test_partial_save_calculates_persisted_changed_method_only(self):
        old = {"ab_Disk_value": 18, "ab_Retest_DiskValue": 18,
               "breakpoint_snapshots": {"retest_disk": {"method": "DISK", "R": "14", "I": "15-17", "S": "18"}}}
        persisted = SimpleNamespace(ab_Disk_value=18, ab_MIC_value=None,
                                    ab_Retest_DiskValue=14, ab_Retest_MICValue=None,
                                    ab_Retest_Disk_RIS="S", breakpoint_snapshots=old["breakpoint_snapshots"])
        original = SimpleNamespace(pk=1, ab_Disk_value=6, ab_Disk_RIS="S",
                                   ab_Retest_DiskValue=14, ab_Retest_Disk_RIS="S")
        sender = Mock()
        qs = sender._base_manager.using.return_value
        qs.filter.return_value.values.return_value.first.return_value = old
        qs.get.return_value = persisted
        prepare_ris_save(sender, original, using="default", update_fields={"ab_Retest_DiskValue"})
        update_saved_ris(sender, original, using="default", update_fields={"ab_Retest_DiskValue"})
        self.assertEqual(original.ab_Disk_RIS, "S")
        self.assertEqual(original.ab_Retest_Disk_RIS, "R")
        qs.filter.return_value.update.assert_called_once_with(ab_Retest_Disk_RIS="R")
