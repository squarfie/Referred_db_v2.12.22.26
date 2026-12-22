from django.test import TestCase

from apps.home.breakpoint_associations import (
    capture_breakpoint_snapshot, reset_side_breakpoints,
)
from apps.home.models import AntibioticEntry, BreakpointsTable, Referred_Data
from apps.home_final.models import Final_AntibioticEntry, Final_Data


class BreakpointSnapshotDatabaseTests(TestCase):
    def setUp(self):
        self.raw = Referred_Data.objects.create(AccessionNo="SNAP-RAW")
        self.final = Final_Data.objects.create(f_AccessionNo="SNAP-FINAL")

    def breakpoint(self, **overrides):
        fields = dict(Whonet_Abx="TST_ND30", Guidelines="CLSI", Year="2025",
                      Org="eco", Test_Method="DISK", Potency="30",
                      R_val="14", I_val="15-17", S_val="18")
        fields.update(overrides)
        return BreakpointsTable.objects.create(**fields)

    def entries(self):
        for model, fk, isolate in (
            (AntibioticEntry, "ab_idNum_referred", self.raw),
            (Final_AntibioticEntry, "ab_idNum_f_referred", self.final),
        ):
            yield model.objects.create(**{fk: isolate, "ab_Disk_value": 18,
                                          "ab_Disk_enRIS": "I"})

    def test_saved_snapshot_survives_reference_update_and_deletion(self):
        for entry in self.entries():
            bp = self.breakpoint()
            entry.site_disk_breakpoint = bp
            capture_breakpoint_snapshot(entry, "site", "disk", bp)
            entry.save()
            entry.refresh_from_db()
            self.assertEqual(entry.ab_Disk_RIS, "S")
            self.assertEqual(entry.breakpoint_snapshots["site_disk"]["S"], "18")
            BreakpointsTable.objects.filter(pk=bp.pk).update(
                R_val="18", I_val="19-20", S_val="21")
            entry.refresh_from_db()
            entry.save()
            entry.refresh_from_db()
            self.assertEqual(entry.ab_Disk_RIS, "S")
            bp.delete()
            entry.refresh_from_db()
            self.assertIsNone(entry.site_disk_breakpoint_id)
            entry.save()
            entry.refresh_from_db()
            self.assertEqual(entry.ab_Disk_RIS, "S")
            self.assertEqual(entry.ab_Disk_enRIS, "I")

    def test_reset_preserves_opposite_side_in_database(self):
        for entry in self.entries():
            site = self.breakpoint()
            retest = self.breakpoint(R_val="18", I_val="19-20", S_val="21")
            entry.site_disk_breakpoint = site
            entry.retest_disk_breakpoint = retest
            entry.ab_Retest_DiskValue = 18
            capture_breakpoint_snapshot(entry, "site", "disk", site)
            capture_breakpoint_snapshot(entry, "retest", "disk", retest)
            entry.save()
            entry.ab_breakpoints_id.add(site, retest)
            reset_side_breakpoints(entry, "site")
            entry.save()
            entry.refresh_from_db()
            self.assertIsNone(entry.site_disk_breakpoint_id)
            self.assertEqual(entry.retest_disk_breakpoint_id, retest.pk)
            self.assertEqual(set(entry.ab_breakpoints_id.values_list("pk", flat=True)), {retest.pk})
            self.assertIsNone(entry.breakpoint_snapshots["site_disk"])
            self.assertEqual(entry.breakpoint_snapshots["retest_disk"]["R"], "18")
            self.assertEqual(entry.ab_Disk_RIS, "")
            self.assertEqual(entry.ab_Retest_Disk_RIS, "R")
