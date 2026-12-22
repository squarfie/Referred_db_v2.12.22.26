"""Database-backed regression tests for both Raw and Final save signals."""
from django.test import TestCase

from apps.home.models import AntibioticEntry, Referred_Data
from apps.home_final.models import Final_AntibioticEntry, Final_Data


class HistoricalRISIntegrityTests(TestCase):
    def entries(self):
        raw = Referred_Data.objects.create(AccessionNo="RIS-POLICY-RAW")
        final = Final_Data.objects.create(f_AccessionNo="RIS-POLICY-FINAL")
        for model, parent in (
            (AntibioticEntry, {"ab_idNum_referred": raw}),
            (Final_AntibioticEntry, {"ab_idNum_f_referred": final}),
        ):
            yield model.objects.create(
                **parent, ab_Abx_code="EXAMPLE", ab_Retest_Abx_code="EXAMPLE",
                ab_Disk_value=18, ab_Disk_RIS="S", ab_Disk_enRIS="I",
                ab_Retest_DiskValue=18, ab_Retest_Disk_RIS="S",
                ab_Retest_Disk_enRIS="I",
                breakpoint_snapshots={"retest_disk": {
                    "method": "DISK", "R": "14", "I": "15-17", "S": "18", "SDD": ""
                }},
            )

    def test_unrelated_and_encoded_only_saves_preserve_historical_ris(self):
        for entry in self.entries():
            with self.subTest(model=type(entry).__name__):
                entry.ab_Disk_enRIS = "R"
                entry.save()
                entry.refresh_from_db()
                self.assertEqual(entry.ab_Disk_RIS, "S")
                self.assertEqual(entry.ab_Disk_enRIS, "R")
                entry.ab_AlertMIC = True
                entry.save(update_fields=["ab_AlertMIC"])
                entry.refresh_from_db()
                self.assertEqual(entry.ab_Disk_RIS, "S")

    def test_retest_change_recalculates_only_retest(self):
        for entry in self.entries():
            with self.subTest(model=type(entry).__name__):
                # An unsaved site change must not affect a retest-only partial save.
                entry.ab_Disk_value = 6
                entry.ab_Retest_DiskValue = 14
                entry.save(update_fields=["ab_Retest_DiskValue"])
                entry.refresh_from_db()
                self.assertEqual(entry.ab_Disk_value, 18)
                self.assertEqual(entry.ab_Disk_RIS, "S")
                self.assertEqual(entry.ab_Retest_Disk_RIS, "R")
                self.assertEqual(entry.ab_Retest_Disk_enRIS, "I")

    def test_changed_unresolved_measurement_does_not_keep_stale_ris(self):
        for entry in self.entries():
            with self.subTest(model=type(entry).__name__):
                entry.ab_Disk_value = 6
                entry.save(update_fields=["ab_Disk_value"])
                entry.refresh_from_db()
                self.assertEqual(entry.ab_Disk_RIS, "")
                self.assertEqual(entry.ab_Retest_Disk_RIS, "S")
