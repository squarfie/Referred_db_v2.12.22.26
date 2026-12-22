"""Read-only inventory of numerical results that have no stored RIS."""
from collections import Counter

from django.core.management.base import BaseCommand
from django.db import connection, transaction
from django.db.models import Q

from apps.home.models import AntibioticEntry
from apps.home_final.models import Final_AntibioticEntry
from apps.home.ris_calculation import calculate_entry_ris
from apps.home.ris_save import METHODS
from apps.home_final.utils import make_cached_breakpoint_resolver


class Command(BaseCommand):
    help = "Audit blank historical RIS without changing values or breakpoint links."

    def add_arguments(self, parser):
        parser.add_argument("--method", choices=("disk", "mic", "all"), default="disk")
        parser.add_argument("--catalog-candidates", action="store_true",
                            help="Report existing resolver candidates for review, never as recovered historical RIS.")

    def handle(self, *args, **options):
        resolver = make_cached_breakpoint_resolver()
        self.stdout.write(f"Database: {connection.settings_dict['NAME']}")
        with transaction.atomic():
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
                    retest = side == "retest"
                    queryset = (model.objects.filter(**{value_field + "__isnull": False})
                                .filter(Q(**{result_field: ""}) | Q(**{result_field + "__isnull": True}))
                                .select_related(parent_field, side + "_disk_breakpoint", side + "_mic_breakpoint")
                                .prefetch_related("ab_breakpoints_id"))
                    counts = Counter()
                    for entry in queryset.iterator(chunk_size=500):
                        counts["missing_stored"] += 1
                        if calculate_entry_ris(entry, is_retest=retest, is_disk=method == "disk"):
                            counts["calculable_from_saved_metadata"] += 1
                            continue
                        code = entry.ab_Retest_Abx_code if retest else entry.ab_Abx_code
                        code = (code or "").strip().upper()
                        linked = [
                            bp for bp in entry.ab_breakpoints_id.all()
                            if code and (bp.Test_Method or "").strip().upper() == method.upper()
                            and code in {(bp.Whonet_Abx or "").strip().upper(),
                                         str(bp.Antibiotic_list_id or "").strip().upper()}
                        ]
                        if linked:
                            counts["linked_method_and_code_for_review"] += 1
                            continue
                        parent = getattr(entry, parent_field)
                        prefix = "f_" if final else ""
                        org = getattr(parent, prefix + ("ars_OrgCode" if retest else "Site_Org"), None)
                        date = getattr(parent, prefix + "Spec_Date", None)
                        if not (code and org and date):
                            counts["missing_parent_context"] += 1
                        elif options["catalog_candidates"]:
                            candidate = resolver(code, date.year, org, method.upper())
                            if candidate is None:
                                counts["no_catalog_candidate"] += 1
                            else:
                                counts["catalog_candidate_only_not_historical_proof"] += 1
                        else:
                            counts["parent_context_available_not_resolved"] += 1
                    self.stdout.write(f"\n{model.__name__} {side} {method}:")
                    for key, count in sorted(counts.items()):
                        self.stdout.write(f"  {key}: {count}")
        self.stdout.write("READ-ONLY AUDIT COMPLETE. No interpretations or associations changed.")
