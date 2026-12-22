from types import SimpleNamespace
from unittest.mock import Mock

from django.test import SimpleTestCase

from apps.home.breakpoint_associations import reset_side_breakpoints


class BreakpointAssociationTests(SimpleTestCase):
    def make_entry(self):
        return SimpleNamespace(
            site_disk_breakpoint_id=1,
            site_mic_breakpoint_id=2,
            retest_disk_breakpoint_id=3,
            retest_mic_breakpoint_id=2,
            ab_breakpoints_id=Mock(),
        )

    def test_site_reset_preserves_retest_and_shared_links(self):
        entry = self.make_entry()
        reset_side_breakpoints(entry, "site")
        entry.ab_breakpoints_id.remove.assert_called_once_with(1)
        self.assertEqual(set(entry.ab_breakpoints_id.add.call_args.args), {2, 3})
        self.assertIsNone(entry.site_disk_breakpoint)
        self.assertIsNone(entry.site_mic_breakpoint)
        entry.ab_breakpoints_id.clear.assert_not_called()

    def test_retest_reset_preserves_site_and_shared_links(self):
        entry = self.make_entry()
        reset_side_breakpoints(entry, "retest")
        entry.ab_breakpoints_id.remove.assert_called_once_with(3)
        self.assertEqual(set(entry.ab_breakpoints_id.add.call_args.args), {1, 2})
        self.assertIsNone(entry.retest_disk_breakpoint)
        self.assertIsNone(entry.retest_mic_breakpoint)

    def test_unknown_legacy_links_are_not_removed(self):
        entry = self.make_entry()
        entry.site_disk_breakpoint_id = None
        entry.site_mic_breakpoint_id = None
        reset_side_breakpoints(entry, "site")
        entry.ab_breakpoints_id.remove.assert_not_called()
        entry.ab_breakpoints_id.clear.assert_not_called()
