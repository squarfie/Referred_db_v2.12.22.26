"""Preview missing historical RIS against saved metadata and the current catalog."""
from collections import Counter
from contextlib import nullcontext

from django.core.management.base import BaseCommand
from django.db import connection, transaction
from django.db.models import Q

from apps.home.models import AntibioticEntry
from apps.home_final.models import Final_AntibioticEntry
from apps.home.ris_save import METHODS
from apps.home.ris_recovery import preview_missing_ris
from apps.home.ris_review import review_row, csv_safe, review_csv_writer
from apps.home.ris_catalog_diagnostics import CatalogDiagnostics, make_interpretation_preview_resolver
from apps.home_final.utils import _year_as_int


class Command(BaseCommand):
    help = "Preview historical calculated RIS without writing results or breakpoint links."

    def add_arguments(self, parser):
        parser.add_argument("--method", choices=("disk", "mic", "all"), default="all")
        parser.add_argument("--accession", help="Optionally restrict to one accession.")
        parser.add_argument("--diagnostics", action="store_true",
                            help="Show aggregate catalog years, emerging-only rules and threshold patterns.")
        parser.add_argument("--review-csv", help="Write candidates and their evidence to a new local CSV.")
        parser.add_argument("--top", type=int, default=10,
                            help="Maximum number of patterns per diagnostic category.")

    def handle(self, *args, **options):
        resolver = make_interpretation_preview_resolver()
        diagnostics = CatalogDiagnostics() if options["diagnostics"] else None
        self.stdout.write("Interpretation-only preview: specimen flag codes do not restrict RIS.")
        self.stdout.write(f"Database: {connection.settings_dict['NAME']}")
        csv_context = review_csv_writer(options["review_csv"]) if options["review_csv"] else nullcontext(None)
        review_counts = Counter()
        with csv_context as writer, transaction.atomic():
            if connection.vendor == "postgresql":
                with connection.cursor() as cursor:
                    cursor.execute("SET TRANSACTION READ ONLY")
            for model, parent_field, final in (
                (AntibioticEntry, "ab_idNum_referred", False),
                (Final_AntibioticEntry, "ab_idNum_f_referred", True),
            ):
                for side, method, value_field, result_field in METHODS:
                    if options["method"] not in (method, "all"):
                        continue
                    retest, disk = side == "retest", method == "disk"
                    encoded_field = result_field.replace("_RIS", "_enRIS")
                    queryset = (
                        model.objects.filter(**{value_field + "__isnull": False})
                        .filter(Q(**{result_field: ""}) | Q(**{result_field + "__isnull": True}))
                        .select_related(parent_field, side + "_disk_breakpoint", side + "_mic_breakpoint")
                    )
                    if options["accession"]:
                        queryset = queryset.filter(ab_AccessionNo=options["accession"])
                    counts, comparisons = Counter(), Counter()
                    for entry in queryset.iterator(chunk_size=500):
                        parent = getattr(entry, parent_field, None)
                        status, proposed, bp = preview_missing_ris(
                            entry, parent, resolver, retest=retest, disk=disk, final=final,
                        )
                        counts[status] += 1
                        if diagnostics is not None:
                            diagnostics.record(status, entry, parent, bp, final=final,
                                               retest=retest, disk=disk)
                        if options["accession"]:
                            code = entry.ab_Retest_Abx_code if retest else entry.ab_Abx_code
                            evidence = (f" | breakpoint={bp.pk} org={bp.Org} year={bp.Year} flag_spec_code={bp.Spec_code!r}"
                                        if bp is not None else "")
                            self.stdout.write(
                                f"  {model.__name__} {side} {method} {code} "
                                f"value={getattr(entry, value_field)} "
                                f"encoded={getattr(entry, encoded_field)!r} "
                                f"preview={proposed!r} status={status}{evidence}"
                            )
                        if not proposed:
                            continue
                        if writer is not None:
                            row = review_row(
                                entry, parent, database=connection.settings_dict["NAME"],
                                model=model.__name__, side=side, method=method,
                                value_field=value_field, result_field=result_field,
                                status=status, proposed=proposed, bp=bp,
                            )
                            writer.writerow(csv_safe(row))
                            review_counts[(status, row["comparison"])] += 1
                        encoded = str(getattr(entry, encoded_field) or "").strip().upper()
                        comparisons[status + (
                            "_encoded_missing" if not encoded else
                            "_encoded_agrees" if encoded == proposed else "_encoded_differs"
                        )] += 1
                        if bp is not None:
                            date = getattr(parent, "f_Spec_Date" if final else "Spec_Date")
                            comparisons["catalog_exact_year" if _year_as_int(bp.Year) == date.year
                                        else "catalog_previous_year"] += 1
                            comparisons["catalog_organism_specific_or_group" if bp.Org
                                        else "catalog_generic_organism"] += 1
                    self.stdout.write(f"\n{model.__name__} {side} {method}:")
                    self.stdout.write(f"  missing_stored: {sum(counts.values())}")
                    for key, count in sorted(counts.items()):
                        self.stdout.write(f"  {key}: {count}")
                    for key, count in sorted(comparisons.items()):
                        self.stdout.write(f"  {key}: {count}")
            if diagnostics is not None:
                self.stdout.write("\n=== AGGREGATE DIAGNOSTIC PATTERNS (RAW AND FINAL COMBINED) ===")
                for line in diagnostics.lines(max(1, options["top"])):
                    self.stdout.write(line)
        if options["review_csv"]:
            self.stdout.write(f"Review CSV: {options['review_csv']} ({sum(review_counts.values())} candidates)")
            self.stdout.write("Review only. Mark individual saved-evidence rows YES after verification.")
        self.stdout.write("READ-ONLY PREVIEW COMPLETE. No data or associations changed.")
