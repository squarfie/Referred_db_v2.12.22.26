from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase

from apps.home.ris_review import review_row, csv_safe, eligible_saved_review, review_csv_writer


class RISReviewTests(TestCase):
    def setUp(self):
        self.entry = SimpleNamespace(
            pk=42, ab_AccessionNo="TEST", ab_Abx_code="TEST_ND10",
            ab_Disk_value=21, ab_Disk_RIS="", ab_Disk_enRIS="S",
            ab_R_breakpoint="14", ab_I_breakpoint="15-17", ab_S_breakpoint="18",
            ab_SDD_breakpoint="", breakpoint_snapshots={},
        )
        self.parent = SimpleNamespace(Site_Org="test", Spec_Date=date(2026, 1, 1))

    def row(self, **kwargs):
        fields = dict(database="test", model="AntibioticEntry", side="site", method="disk",
                      value_field="ab_Disk_value", result_field="ab_Disk_RIS",
                      status="saved_metadata", proposed="S")
        fields.update(kwargs)
        return review_row(self.entry, self.parent, **fields)

    def test_legacy_evidence_and_fingerprint(self):
        row = self.row()
        self.assertEqual(row["evidence"], "saved_legacy_thresholds")
        self.assertEqual(row["R"], "14")
        self.assertEqual(row["comparison"], "encoded_agrees")
        self.assertEqual(row["fingerprint"], self.row()["fingerprint"])
        self.entry.ab_Disk_value = 22
        self.assertNotEqual(row["fingerprint"], self.row()["fingerprint"])

    def test_snapshot_takes_precedence(self):
        self.entry.breakpoint_snapshots = {"site_disk": {
            "method": "DISK", "R": "12", "S": "19", "year": "2025", "organism": "GROUP"
        }}
        row = self.row()
        self.assertEqual(row["evidence"], "saved_snapshot")
        self.assertEqual((row["R"], row["S"], row["breakpoint_year"]), ("12", "19", "2025"))

    def test_catalog_proposal_not_eligible_for_first_batch(self):
        row = self.row(status="catalog_proposed", bp=SimpleNamespace(
            pk=5, Org="test", Year="2026", Guidelines="CLSI",
            R_val="14", I_val="15-17", S_val="18", SDD_val="",
        ))
        self.assertEqual(row["evidence"], "current_catalog")
        row["approved"] = "YES"
        self.assertFalse(eligible_saved_review(row))

    def test_approval_and_agreement_required(self):
        row = self.row()
        self.assertFalse(eligible_saved_review(row))
        row["approved"] = "YES"
        self.assertTrue(eligible_saved_review(row))
        row["comparison"] = "encoded_differs"
        self.assertFalse(eligible_saved_review(row))

    def test_csv_formula_text_is_escaped(self):
        self.assertEqual(csv_safe({"accession": "=SUM(1,2)", "proposed": "R"}),
                         {"accession": "'=SUM(1,2)", "proposed": "R"})

    def test_csv_export_never_overwrites_and_cleans_failed_file(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "review.csv"
            with review_csv_writer(path) as writer:
                writer.writerow(self.row())
            original = path.read_bytes()
            with self.assertRaises(FileExistsError):
                with review_csv_writer(path):
                    pass
            self.assertEqual(path.read_bytes(), original)
            failed = Path(directory) / "failed.csv"
            with self.assertRaises(RuntimeError):
                with review_csv_writer(failed):
                    raise RuntimeError("failed")
            self.assertFalse(failed.exists())
