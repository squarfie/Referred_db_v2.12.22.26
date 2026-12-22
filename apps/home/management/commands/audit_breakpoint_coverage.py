"""Read-only coverage report for blank calculated RIS, including absent references."""
import csv
from collections import Counter
from functools import lru_cache
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction
from django.db.models import Q

from apps.home.models import AntibioticEntry, Antibiotic_List, BreakpointsTable, Organism_List
from apps.home_final.models import Final_AntibioticEntry
from apps.home_final.utils import _organism_panel_keys, _year_as_int
from apps.home.ris_catalog_diagnostics import make_interpretation_preview_resolver
from apps.home.ris_coverage import CatalogCoverage, comparison, joined, norm, review_reason
from apps.home.ris_recovery import preview_missing_ris
from apps.home.ris_review import csv_safe, string
from apps.home.ris_save import METHODS
from apps.home.breakpoint_selection import has_thresholds, is_flag_only


def export_reports(directory, reports):
    """Never overwrite previous audit evidence; remove only files created by this run."""
    created = []
    try:
        for filename, fields, rows in reports:
            path = directory / filename
            with path.open("x", newline="", encoding="utf-8-sig") as stream:
                created.append(path)
                writer = csv.DictWriter(stream, fieldnames=fields)
                writer.writeheader()
                for row in rows:
                    writer.writerow(csv_safe({key: string(value) for key, value in row.items()}))
    except BaseException:
        for path in created:
            path.unlink()
        raise


BASE_FIELDS = ("database", "model", "side", "method", "antibiotic", "organism",
               "specimen_year", "status", "comparison", "selected_breakpoint_id")
TAXONOMY_FIELDS = ("resolver_organism_keys", "exact_organism_rows",
                   "replacement_alias_rows", "registry_replacement_codes", "registry_serovar_groups")
BP_FIELDS = ("breakpoint_id", "guideline", "year", "organism", "organism_code_type",
             "method", "whonet_antibiotic", "linked_antibiotic", "potency", "R", "I",
             "S", "SDD", "emerging_spec_code", "nonblank_thresholds", "flag_only")


def breakpoint_row(bp):
    return dict(zip(BP_FIELDS, (bp.pk, bp.Guidelines, bp.Year, bp.Org, bp.Org_Code_type,
                                bp.Test_Method, bp.Whonet_Abx, bp.Antibiotic_list_id, bp.Potency,
                                bp.R_val, bp.I_val, bp.S_val, bp.SDD_val, bp.Spec_code,
                                has_thresholds(bp), is_flag_only(bp))))


class Command(BaseCommand):
    help = "Export coverage gaps and current catalog evidence. Never determines clinical unavailability."

    def add_arguments(self, parser):
        parser.add_argument("--method", choices=("disk", "mic", "all"), default="all")
        parser.add_argument("--output-dir", required=True)
        parser.add_argument("--expected-database", required=True)

    def handle(self, *args, **options):
        database = connection.settings_dict["NAME"]
        if database != options["expected_database"]:
            raise CommandError("Wrong database; audit aborted.")
        if connection.vendor != "postgresql" or connection.in_atomic_block:
            raise CommandError("Requires a standalone PostgreSQL read-only transaction.")
        directory = Path(options["output_dir"])
        if not directory.is_dir():
            raise CommandError("Output directory must already exist.")
        filenames = [f"v2_{options['method']}_coverage_{name}.csv"
                     for name in ("summary", "groups", "breakpoints")]
        if any((directory / name).exists() for name in filenames):
            raise CommandError("Audit output already exists; archive it before rerunning.")
        self.stdout.write(f"Database: {database}")
        totals, groups = Counter(), Counter()
        referenced = {}
        with transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
                cursor.execute("SELECT current_database()")
                if cursor.fetchone()[0] != database:
                    raise CommandError("Unexpected connected database.")
            resolver = make_interpretation_preview_resolver()
            coverage = CatalogCoverage(BreakpointsTable.objects.all(),
                                       Antibiotic_List.objects.all(), _year_as_int)

            @lru_cache(maxsize=None)
            def taxonomy(org):
                if not org:
                    return [], dict(zip(TAXONOMY_FIELDS, ("", 0, 0, "", "")))
                keys = _organism_panel_keys(org)
                exact = list(Organism_List.objects.filter(Whonet_Org_Code__iexact=org))
                aliases = list(Organism_List.objects.filter(Replaced_by__iexact=org))
                data = (joined(keys), len(exact), len(aliases),
                        joined(row.Replaced_by for row in exact),
                        joined(row.Serovar_Group for row in exact + aliases))
                return keys, dict(zip(TAXONOMY_FIELDS, data))

            @lru_cache(maxsize=None)
            def evidence(code, method, org, year):
                keys, tax = taxonomy(org)
                details, rows = coverage.evidence(code, method, keys, year or None)
                referenced.update({bp.pk: bp for bp in rows})
                return {**tax, **details}

            for model, parent_field, final in (
                (AntibioticEntry, "ab_idNum_referred", False),
                (Final_AntibioticEntry, "ab_idNum_f_referred", True),
            ):
                for side, method, value, result in METHODS:
                    if options["method"] not in (method, "all"):
                        continue
                    retest = side == "retest"
                    count = 0
                    rows = (model.objects.filter(**{value + "__isnull": False})
                            .filter(Q(**{result: ""}) | Q(**{result + "__isnull": True}))
                            .select_related(parent_field, side + "_disk_breakpoint", side + "_mic_breakpoint"))
                    for entry in rows.iterator(chunk_size=500):
                        parent = getattr(entry, parent_field, None)
                        status, proposed, bp = preview_missing_ris(
                            entry, parent, resolver, retest=retest, disk=method == "disk", final=final)
                        prefix = "f_" if final else ""
                        code = norm(entry.ab_Retest_Abx_code if retest else entry.ab_Abx_code)
                        org = norm(getattr(parent, prefix + ("ars_OrgCode" if retest else "Site_Org"), None))
                        year = getattr(getattr(parent, prefix + "Spec_Date", None), "year", 0)
                        compared = comparison(getattr(entry, result.replace("_RIS", "_enRIS")), proposed)
                        if bp is not None:
                            referenced[bp.pk] = bp
                        groups[(database, model.__name__, side, method, code, org, year,
                                status, compared, bp.pk if bp is not None else 0)] += 1
                        totals[(database, model.__name__, side, method, status, compared)] += 1
                        count += 1
                    self.stdout.write(f"{model.__name__} {side} {method}: {count} missing results")

            group_rows = []
            for key, count in sorted(groups.items()):
                row = dict(zip(BASE_FIELDS, key))
                extra = evidence(row["antibiotic"], row["method"], row["organism"], row["specimen_year"])
                row.update(specimen_year=row["specimen_year"] or "",
                           selected_breakpoint_id=row["selected_breakpoint_id"] or "",
                           review_reason=review_reason(row["status"]), count=count, **extra)
                group_rows.append(row)

            summary_fields = ("database", "model", "side", "method", "status", "comparison")
            summary_rows = [dict(zip(summary_fields, key), review_reason=review_reason(key[4]), count=count)
                            for key, count in sorted(totals.items())]
            # Retain the header even if there are no missing results.
            sample = evidence("", "", "", 0)
            group_fields = BASE_FIELDS + ("review_reason", "count") + tuple(sample)
            breakpoint_rows = [breakpoint_row(bp) for _, bp in sorted(referenced.items())]
            if sum(row["count"] for row in group_rows) != sum(totals.values()):
                raise CommandError("Aggregation mismatch.")

        export_reports(directory, (
            (filenames[0], summary_fields + ("review_reason", "count"), summary_rows),
            (filenames[1], group_fields, group_rows),
            (filenames[2], BP_FIELDS, breakpoint_rows),
        ))
        for filename in filenames:
            self.stdout.write(str(directory / filename))
        self.stdout.write(f"READ-ONLY AUDIT COMPLETE: {sum(totals.values())} missing results.")
        self.stdout.write("Catalog evidence only; no clinical unavailability conclusion or RIS changes.")
