import csv
from datetime import date
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import skipUnless

from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection
from django.test import TransactionTestCase

from apps.home.models import AntibioticEntry, BreakpointsTable, Referred_Data
from apps.home_final.utils import make_cached_breakpoint_diagnostic_resolver


@skipUnless(connection.vendor == "postgresql", "Year-fallback preview requires PostgreSQL")
class FutureYearPreviewCommandTests(TransactionTestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)
        self.db = connection.settings_dict["NAME"]
        self.future = self.breakpoint("ZZY_ND10", 2025)
        self.breakpoint("ZZY_ND10", 2026)
        self.previous = self.breakpoint("ZZZ_ND10", 2022)
        self.breakpoint("ZZZ_ND10", 2025)
        self.entry = self.entry_for("ZZY_ND10", "FUTURE-PREVIEW")
        self.entry_for("ZZZ_ND10", "PREVIOUS-PREVIEW")
        self.entry_for("ZZY_ND10", "ALREADY-STORED", stored="R")

    def breakpoint(self, code, year, **kwargs):
        fields = dict(Whonet_Abx=code, Org="zztest", Year=str(year), Guidelines="CLSI",
                      Test_Method="DISK", Potency="10", R_val="14", I_val="15-17", S_val="18")
        fields.update(kwargs)
        return BreakpointsTable.objects.create(**fields)

    def entry_for(self, code, accession, stored=""):
        parent = Referred_Data.objects.create(AccessionNo=accession, Site_Org="zztest",
                                             Spec_Date=date(2024, 1, 1))
        entry = AntibioticEntry.objects.create(ab_idNum_referred=parent,
                                               ab_AccessionNo=accession, ab_Abx_code=code,
                                               ab_Disk_value=21, ab_Disk_enRIS="S")
        AntibioticEntry.objects.filter(pk=entry.pk).update(ab_Disk_RIS=stored)
        return entry

    def preview(self, **options):
        kwargs = dict(method="disk", output_dir=str(self.directory), expected_database=self.db,
                      stdout=StringIO())
        kwargs.update(options)
        call_command("preview_year_fallback_ris", **kwargs)

    def read(self, suffix):
        with (self.directory / f"v2_disk_year_fallback_{suffix}.csv").open(
                encoding="utf-8-sig", newline="") as stream:
            return list(csv.DictReader(stream))

    def test_actual_resolver_keeps_previous_and_default_policy(self):
        baseline = make_cached_breakpoint_diagnostic_resolver(interpretation_only=True)
        fallback = make_cached_breakpoint_diagnostic_resolver(
            interpretation_only=True, allow_future_year=True)
        self.assertEqual(baseline("ZZY_ND10", 2024, "zztest", "DISK"), (None, "future_year_only"))
        self.assertEqual(fallback("ZZY_ND10", 2024, "zztest", "DISK"), (self.future, "matched"))
        self.assertEqual(fallback("ZZZ_ND10", 2024, "zztest", "DISK"), (self.previous, "matched"))

    def test_preview_includes_only_future_year_cases_and_does_not_write(self):
        before = list(AntibioticEntry.objects.order_by("pk").values())
        links = list(self.entry.ab_breakpoints_id.values_list("pk", flat=True))
        self.preview()
        self.assertEqual(before, list(AntibioticEntry.objects.order_by("pk").values()))
        self.assertEqual(links, list(self.entry.ab_breakpoints_id.values_list("pk", flat=True)))
        rows, summary = self.read("review"), self.read("summary")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["entry_id"], str(self.entry.pk))
        self.assertEqual(rows[0]["breakpoint_year"], "2025")
        self.assertEqual(rows[0]["specimen_year"], "2024")
        self.assertEqual(rows[0]["year_gap"], "1")
        self.assertEqual(rows[0]["proposed"], "S")
        self.assertEqual(rows[0]["comparison"], "encoded_agrees")
        self.assertNotIn("approved", rows[0])
        self.assertEqual(sum(int(row["count"]) for row in summary), 1)

    def test_unresolved_rows_remain_in_review(self):
        blank = self.breakpoint("ZZB_ND10", 2025, R_val="", I_val="", S_val="")
        self.entry_for("ZZB_ND10", "BLANK-PREVIEW")
        self.preview()
        rows = self.read("review")
        row = next(row for row in rows if row["antibiotic"] == "ZZB_ND10")
        self.assertEqual(row["preview_status"], "no_thresholds")
        self.assertEqual(row["breakpoint_id"], str(blank.pk))
        self.assertEqual(row["proposed"], "")

    def test_wrong_database_and_existing_output_rejected(self):
        with self.assertRaises(CommandError):
            self.preview(expected_database="wrong-db")
        self.assertEqual(list(self.directory.iterdir()), [])
        self.preview()
        original = {p.name: p.read_bytes() for p in self.directory.iterdir()}
        with self.assertRaises(CommandError):
            self.preview()
        self.assertEqual(original, {p.name: p.read_bytes() for p in self.directory.iterdir()})
