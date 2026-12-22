"""Compare only historical entries blocked by the future-year restriction.

This is a retrospective review, not approval to change historical RIS.
"""
from collections import Counter
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction
from django.db.models import Q

from apps.home.models import AntibioticEntry
from apps.home_final.models import Final_AntibioticEntry
from apps.home_final.utils import _year_as_int, make_cached_breakpoint_diagnostic_resolver
from apps.home.ris_coverage import comparison
from apps.home.ris_recovery import preview_missing_ris
from apps.home.ris_save import METHODS
from apps.home.management.commands.audit_breakpoint_coverage import export_reports


DETAIL_FIELDS = (
    "database", "model", "side", "method", "entry_id", "accession",
    "antibiotic", "organism", "specimen_year", "breakpoint_year", "year_gap",
    "baseline_status", "preview_status", "measurement", "operand",
    "encoded", "stored", "proposed", "comparison", "breakpoint_id",
    "breakpoint_organism", "guideline", "potency", "R", "I", "S", "SDD",
)
SUMMARY_FIELDS = (
    "database", "model", "side", "method", "specimen_year", "breakpoint_year",
    "preview_status", "comparison", "count",
)


class Command(BaseCommand):
    help = "Read-only retrospective preview of earliest succeeding year, only if no prior breakpoint year exists."

    def add_arguments(self, parser):
        parser.add_argument("--method", choices=("disk", "mic", "all"), default="all")
        parser.add_argument("--output-dir", required=True)
        parser.add_argument("--expected-database", required=True)

    def handle(self, *args, **options):
        db = connection.settings_dict["NAME"]
        if db != options["expected_database"]:
            raise CommandError("Wrong database; preview aborted.")
        if connection.vendor != "postgresql" or connection.in_atomic_block:
            raise CommandError("Requires a standalone PostgreSQL read-only transaction.")
        directory = Path(options["output_dir"])
        if not directory.is_dir():
            raise CommandError("Output directory must already exist.")
        names = [f"v2_{options['method']}_year_fallback_{suffix}.csv"
                 for suffix in ("review", "summary")]
        if any((directory / name).exists() for name in names):
            raise CommandError("Preview output already exists; archive it before rerunning.")
        self.stdout.write(f"Database: {db}")
        self.stdout.write("Exact year > latest previous year > earliest succeeding year (preview only).")
        baseline = make_cached_breakpoint_diagnostic_resolver(interpretation_only=True)
        fallback = make_cached_breakpoint_diagnostic_resolver(
            interpretation_only=True, allow_future_year=True)
        detail, totals, outcomes = [], Counter(), Counter()
        with transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
                cursor.execute("SELECT current_database()")
                if cursor.fetchone()[0] != db:
                    raise CommandError("Unexpected connected database.")
            for model, parent_name, final in (
                (AntibioticEntry, "ab_idNum_referred", False),
                (Final_AntibioticEntry, "ab_idNum_f_referred", True),
            ):
                for side, method, value_field, result_field in METHODS:
                    if options["method"] not in (method, "all"):
                        continue
                    retest, disk = side == "retest", method == "disk"
                    entries = (
                        model.objects.filter(**{value_field + "__isnull": False})
                        .filter(Q(**{result_field: ""}) | Q(**{result_field + "__isnull": True}))
                        .select_related(parent_name, side + "_disk_breakpoint",
                                        side + "_mic_breakpoint")
                    )
                    count = 0
                    for entry in entries.iterator(chunk_size=500):
                        parent = getattr(entry, parent_name, None)
                        status, _, _ = preview_missing_ris(
                            entry, parent, baseline, retest=retest, disk=disk, final=final)
                        if status != "future_year_only":
                            continue
                        preview_status, proposed, bp = preview_missing_ris(
                            entry, parent, fallback, retest=retest, disk=disk, final=final)
                        prefix = "f_" if final else ""
                        year = getattr(parent, prefix + "Spec_Date").year
                        bp_year = _year_as_int(bp.Year) if bp is not None else None
                        if bp is not None and (bp_year is None or bp_year <= year):
                            raise CommandError("Unexpected non-future breakpoint in fallback preview.")
                        encoded = getattr(entry, result_field.replace("_RIS", "_enRIS"))
                        compared = comparison(encoded, proposed)
                        row = {
                            "database": db, "model": model.__name__, "side": side,
                            "method": method, "entry_id": entry.pk,
                            "accession": entry.ab_AccessionNo,
                            "antibiotic": entry.ab_Retest_Abx_code if retest else entry.ab_Abx_code,
                            "organism": getattr(parent, prefix + ("ars_OrgCode" if retest else "Site_Org")),
                            "specimen_year": year, "breakpoint_year": bp_year,
                            "year_gap": bp_year - year if bp_year is not None else None,
                            "baseline_status": status, "preview_status": preview_status,
                            "measurement": getattr(entry, value_field),
                            "operand": "" if disk else getattr(entry, "ab_Retest_MIC_operand" if retest
                                                                else "ab_MIC_operand"),
                            "encoded": encoded, "stored": getattr(entry, result_field),
                            "proposed": proposed, "comparison": compared,
                            "breakpoint_id": getattr(bp, "pk", None),
                            "breakpoint_organism": getattr(bp, "Org", None),
                            "guideline": getattr(bp, "Guidelines", None),
                            "potency": getattr(bp, "Potency", None),
                            **{letter: getattr(bp, letter + "_val", None)
                               for letter in ("R", "I", "S", "SDD")},
                        }
                        detail.append(row)
                        totals[tuple(row[key] for key in SUMMARY_FIELDS[:-1])] += 1
                        outcomes[(method, preview_status, compared)] += 1
                        count += 1
                    self.stdout.write(f"{model.__name__} {side} {method}: {count} future-year candidates")
        summaries = [dict(zip(SUMMARY_FIELDS[:-1], key), count=count)
                     for key, count in sorted(totals.items(), key=lambda item:
                                              tuple(str(value) for value in item[0]))]
        if sum(totals.values()) != len(detail):
            raise CommandError("Preview totals do not reconcile.")
        export_reports(directory, (
            (names[0], DETAIL_FIELDS, detail),
            (names[1], SUMMARY_FIELDS, summaries),
        ))
        for key, count in sorted(outcomes.items()):
            self.stdout.write(f"{' | '.join(key)}: {count}")
        self.stdout.write(f"READ-ONLY PREVIEW COMPLETE: {len(detail)} baseline future-year cases.")
        self.stdout.write(f"Proposed retrospective RIS: {sum(bool(row['proposed']) for row in detail)}")
        for name in names:
            self.stdout.write(str(directory / name))
        self.stdout.write("No data or associations changed. This is not an approved recovery CSV.")
