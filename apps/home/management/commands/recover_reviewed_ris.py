"""Dry-run or explicitly apply individually approved saved-evidence RIS rows.

The write mode is intentionally restricted to the local upgrade rehearsal DB.
No catalog proposals, disagreements, thresholds, flags or other fields change.
"""
import csv
from collections import Counter

from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction
from django.db.models import Q

from apps.home.models import AntibioticEntry
from apps.home_final.models import Final_AntibioticEntry
from apps.home.ris_recovery import preview_missing_ris
from apps.home.ris_review import FIELDS, eligible_saved_review, review_row
from apps.home.ris_save import METHODS


MODELS = {
    "AntibioticEntry": (AntibioticEntry, "ab_idNum_referred", False),
    "Final_AntibioticEntry": (Final_AntibioticEntry, "ab_idNum_f_referred", True),
}
METHOD_MAP = {(side, method): (value, result) for side, method, value, result in METHODS}


def write_allowed(conn):
    config = conn.settings_dict
    return (config["NAME"] == "referred_db_v2_upgrade"
            and conn.vendor == "postgresql"
            and config.get("HOST") in ("localhost", "127.0.0.1", "::1"))


class Command(BaseCommand):
    help = "Recheck approved CSV rows; dry-run unless --apply is explicitly supplied."

    def add_arguments(self, parser):
        parser.add_argument("--review-csv", required=True)
        parser.add_argument("--expected-database", required=True)
        parser.add_argument("--expected-count", type=int)
        parser.add_argument("--apply", action="store_true")

    def handle(self, *args, **options):
        db = connection.settings_dict["NAME"]
        if db != options["expected_database"]:
            raise CommandError("Wrong database; nothing changed.")
        apply = options["apply"]
        if apply and not write_allowed(connection):
            raise CommandError("Write mode is restricted to the local referred_db_v2_upgrade rehearsal database.")
        with open(options["review_csv"], newline="", encoding="utf-8-sig") as stream:
            reader = csv.DictReader(stream)
            if not set(FIELDS).issubset(reader.fieldnames or []):
                raise CommandError("Invalid review CSV header.")
            approved = [row for row in reader if row.get("approved", "").strip().upper() == "YES"]
        if not approved:
            raise CommandError("No individually approved rows. Nothing changed.")
        if any(not eligible_saved_review(row) for row in approved):
            raise CommandError("Only approved saved_metadata rows with encoded_agrees are eligible.")
        if any(row["database"] != db for row in approved):
            raise CommandError("Review CSV belongs to a different database.")
        if apply and (options["expected_count"] is None or options["expected_count"] <= 0):
            raise CommandError("Apply requires a positive --expected-count from the dry run.")
        if options["expected_count"] is not None and options["expected_count"] != len(approved):
            raise CommandError("Approved count does not match --expected-count.")
        try:
            keys = [(row["model"], int(row["entry_id"]), row["side"], row["method"]) for row in approved]
        except (KeyError, TypeError, ValueError):
            raise CommandError("Invalid approved row identifier.")
        if len(set(keys)) != len(keys):
            raise CommandError("Duplicate approved row. Nothing changed.")

        def never_resolve(*args):
            return None, "catalog_disabled"

        counts = Counter()
        with transaction.atomic():
            if not apply and connection.vendor == "postgresql":
                with connection.cursor() as cursor:
                    cursor.execute("SET TRANSACTION READ ONLY")
            for row in approved:
                try:
                    model, parent_field, final = MODELS[row["model"]]
                    value_field, result_field = METHOD_MAP[row["side"], row["method"]]
                    entry_id = int(row["entry_id"])
                except (KeyError, ValueError):
                    raise CommandError("Invalid approved row identifier.")
                side, method = row["side"], row["method"]
                qs = model.objects.select_related(parent_field, side + "_disk_breakpoint",
                                                  side + "_mic_breakpoint")
                if apply:
                    qs = qs.select_for_update(of=("self",))
                entry = qs.filter(pk=entry_id).first()
                if entry is None:
                    raise CommandError(f"Missing approved entry {row['model']}:{entry_id}.")
                parent = getattr(entry, parent_field, None)
                status, result, bp = preview_missing_ris(
                    entry, parent, never_resolve, retest=side == "retest",
                    disk=method == "disk", final=final,
                )
                if status != "saved_metadata" or result != row["proposed"]:
                    raise CommandError(f"Review no longer valid for {row['model']}:{entry_id} {side}/{method}.")
                current = review_row(
                    entry, parent, database=db, model=row["model"], side=side, method=method,
                    value_field=value_field, result_field=result_field,
                    status=status, proposed=result, bp=bp,
                )
                if (current["fingerprint"] != row["fingerprint"]
                        or current["comparison"] != "encoded_agrees"):
                    raise CommandError(f"Evidence changed for {row['model']}:{entry_id} {side}/{method}.")
                if apply:
                    updated = model.objects.filter(pk=entry_id).filter(
                        Q(**{result_field: ""}) | Q(**{result_field + "__isnull": True})
                    ).update(**{result_field: result})
                    if updated != 1:
                        raise CommandError("Stored RIS changed during recovery; transaction rolled back.")
                counts[(row["model"], side, method)] += 1
        for (name, side, method), count in sorted(counts.items()):
            self.stdout.write(f"{name} {side} {method}: {count}")
        self.stdout.write(f"{'APPLIED' if apply else 'DRY RUN ONLY'}: {sum(counts.values())} approved results.")
        self.stdout.write("Only missing calculated RIS fields updated." if apply else "No database changes made.")
