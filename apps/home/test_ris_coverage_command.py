import csv
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import skipUnless

from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection
from django.test import TransactionTestCase

from apps.home.models import AntibioticEntry, Referred_Data


@skipUnless(connection.vendor == "postgresql", "Coverage audit requires PostgreSQL")
class CoverageCommandTests(TransactionTestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)
        self.db = connection.settings_dict["NAME"]
        parent = Referred_Data.objects.create(AccessionNo="COVERAGE-TEST")
        self.entry = AntibioticEntry.objects.create(
            ab_idNum_referred=parent, ab_AccessionNo=parent.AccessionNo,
            ab_Abx_code="TEST_ND10", ab_Disk_value=21, ab_Disk_enRIS="S",
            ab_R_breakpoint="14", ab_I_breakpoint="15-17", ab_S_breakpoint="18",
        )
        AntibioticEntry.objects.filter(pk=self.entry.pk).update(ab_Disk_RIS="")

    def audit(self, **options):
        kwargs = dict(method="disk", output_dir=str(self.directory), expected_database=self.db,
                      stdout=StringIO())
        kwargs.update(options)
        call_command("audit_breakpoint_coverage", **kwargs)

    def read(self, name):
        with (self.directory / f"v2_disk_coverage_{name}.csv").open(
            newline="", encoding="utf-8-sig"
        ) as stream:
            return list(csv.DictReader(stream))

    def test_audit_matches_summary_and_preserves_entry(self):
        before = AntibioticEntry.objects.filter(pk=self.entry.pk).values().get()
        self.audit()
        after = AntibioticEntry.objects.filter(pk=self.entry.pk).values().get()
        self.assertEqual(before, after)
        summary, groups = self.read("summary"), self.read("groups")
        self.assertEqual(sum(int(r["count"]) for r in summary), 1)
        self.assertEqual(sum(int(r["count"]) for r in groups), 1)
        self.assertEqual(groups[0]["status"], "saved_metadata")
        self.assertEqual(groups[0]["comparison"], "encoded_agrees")
        self.assertNotIn("accession", groups[0])
        self.assertNotIn("entry_id", groups[0])
        self.assertEqual(self.read("breakpoints"), [])

    def test_wrong_database_creates_no_files(self):
        with self.assertRaises(CommandError):
            self.audit(expected_database="not_the_test_database")
        self.assertEqual(list(self.directory.iterdir()), [])

    def test_never_overwrites_prior_report(self):
        self.audit()
        original = {p.name: p.read_bytes() for p in self.directory.iterdir()}
        with self.assertRaises(CommandError):
            self.audit()
        self.assertEqual(original, {p.name: p.read_bytes() for p in self.directory.iterdir()})
