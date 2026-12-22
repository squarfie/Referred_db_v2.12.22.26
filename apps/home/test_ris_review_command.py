import csv
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection
from django.test import TransactionTestCase

from apps.home.models import AntibioticEntry, Referred_Data


class RISReviewCommandTests(TransactionTestCase):
    def setUp(self):
        parent = Referred_Data.objects.create(AccessionNo="RIS-REVIEW-TEST")
        self.entry = AntibioticEntry.objects.create(
            ab_idNum_referred=parent, ab_AccessionNo=parent.AccessionNo,
            ab_Abx_code="TEST_ND10", ab_Disk_value=21, ab_Disk_enRIS="S",
            ab_R_breakpoint="14", ab_I_breakpoint="15-17", ab_S_breakpoint="18",
        )
        AntibioticEntry.objects.filter(pk=self.entry.pk).update(ab_Disk_RIS="")
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "review.csv"
        self.db = connection.settings_dict["NAME"]
        call_command("preview_legacy_ris", method="disk", accession=parent.AccessionNo,
                     review_csv=str(self.path), stdout=StringIO())
        with self.path.open(newline="", encoding="utf-8-sig") as stream:
            reader = csv.DictReader(stream)
            fields, rows = reader.fieldnames, list(reader)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["status"], "saved_metadata")
        rows[0]["approved"] = "YES"
        with self.path.open("w", newline="", encoding="utf-8-sig") as stream:
            writer = csv.DictWriter(stream, fieldnames=fields)
            writer.writeheader()
            writer.writerows(rows)

    def recover(self, **kwargs):
        return call_command("recover_reviewed_ris", review_csv=str(self.path),
                            expected_database=self.db, stdout=StringIO(), **kwargs)

    def test_dry_run_does_not_change_database(self):
        self.recover()
        self.entry.refresh_from_db()
        self.assertEqual(self.entry.ab_Disk_RIS, "")

    def test_changed_saved_evidence_is_rejected(self):
        AntibioticEntry.objects.filter(pk=self.entry.pk).update(ab_Disk_value=22)
        with self.assertRaises(CommandError):
            self.recover()
        self.entry.refresh_from_db()
        self.assertEqual(self.entry.ab_Disk_RIS, "")

    def test_apply_is_blocked_outside_rehearsal_db(self):
        with self.assertRaises(CommandError):
            self.recover(apply=True, expected_count=1)
        self.entry.refresh_from_db()
        self.assertEqual(self.entry.ab_Disk_RIS, "")

    @patch("apps.home.management.commands.recover_reviewed_ris.write_allowed", return_value=True)
    def test_approved_apply_changes_only_missing_ris(self, guard):
        before = AntibioticEntry.objects.filter(pk=self.entry.pk).values().get()
        self.recover(apply=True, expected_count=1)
        after = AntibioticEntry.objects.filter(pk=self.entry.pk).values().get()
        self.assertEqual({k for k in before if before[k] != after[k]}, {"ab_Disk_RIS"})
        self.assertEqual(after["ab_Disk_RIS"], "S")
        with self.assertRaises(CommandError):
            self.recover(apply=True, expected_count=1)
