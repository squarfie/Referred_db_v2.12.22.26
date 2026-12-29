"""Read-only aggregate audit of receiving and historical Raw Data inventory."""
from collections import defaultdict

from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction
from django.db.models import Count, Exists, F, OuterRef, Q, Subquery, Sum
from django.db.models.functions import Coalesce, Trim, Upper

from apps.home.models import Referred_Data, SiteData
from apps.laboratory.pan_s import raw_cohort
from apps.laboratory.referral_monitoring import RECEIPT, cohort, summary_data
from apps.receiving.models import LaboratoryIsolate, LaboratoryReceiving


METRICS = (
    "received", "rejected", "accepted", "lab_accessions", "n439",
    "raw", "raw_linked", "raw_without_lab_link", "linked_site_mismatch",
    "lab_without_raw", "site_id_blank", "main_lab_id_blank",
    "summary_raw", "inventory_raw", "summary_received", "summary_rejected",
    "summary_accepted", "summary_n439",
)


def normalized(value):
    return (value or "").strip().upper() or "(NO SITE)"


class Command(BaseCommand):
    help = "Compare recorded receiving totals, Raw Data and report counts without changing records."

    def add_arguments(self, parser):
        parser.add_argument("--year", type=int, required=True)

    def handle(self, *args, **options):
        year = options["year"]
        if not 1900 <= year <= 2100:
            raise CommandError("Year must be between 1900 and 2100.")
        # On PostgreSQL, take a consistent read-only snapshot of the database.
        # An outer transaction (e.g. Django TestCase) already controls isolation.
        outer = connection.in_atomic_block
        with transaction.atomic():
            if connection.vendor == "postgresql" and not outer:
                with connection.cursor() as cursor:
                    cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            self.audit(year)

    def audit(self, year):
        f = {"year": year, "stage": "referral", "site": "", "week": ""}
        table = defaultdict(lambda: dict.fromkeys(METRICS, 0))
        site_field = RECEIPT + "__site__SiteCode"

        def add(site, field, value):
            table[normalized(site)][field] += value or 0

        receipts = LaboratoryReceiving.objects.filter(receipt__lab_date_received__year=year)
        for row in receipts.order_by().values("receipt__site__SiteCode").annotate(
            received=Sum("total_isolates_received"),
            rejected=Sum("isolates_rejected"), accepted=Sum("isolates_accepted"),
        ):
            for field in ("received", "rejected", "accepted"):
                add(row["receipt__site__SiteCode"], field, row[field])

        raw_link = Referred_Data.objects.filter(AccessionNo=OuterRef("accession_number"))
        for row in cohort(f).annotate(has_raw=Exists(raw_link)).order_by().values(site_field).annotate(
            accessions=Count("pk"),
            n439=Count("pk", filter=Q(for_n439=True)),
            missing=Count("pk", filter=Q(has_raw=False)),
        ):
            site = row[site_field]
            add(site, "lab_accessions", row["accessions"])
            add(site, "n439", row["n439"])
            add(site, "lab_without_raw", row["missing"])

        linked = LaboratoryIsolate.objects.filter(accession_number=OuterRef("AccessionNo")).order_by("pk")
        raw = raw_cohort(f).annotate(
            has_lab=Exists(linked),
            lab_site=Upper(Trim(Subquery(linked.values(site_field)[:1]))),
            audit_site_id=Trim("Site_Org"), audit_main_id=Trim("ars_OrgCode"),
        )
        for row in raw.order_by().values("monitoring_site").annotate(
            total=Count("pk"),
            linked_total=Count("pk", filter=Q(has_lab=True)),
            historical=Count("pk", filter=Q(has_lab=False)),
            mismatch=Count("pk", filter=Q(has_lab=True) & ~Q(lab_site=F("monitoring_site"))),
            blank_site_id=Count("pk", filter=Q(audit_site_id="")),
            blank_main_id=Count("pk", filter=Q(audit_main_id="")),
        ):
            site = row["monitoring_site"]
            for field, key in (
                ("raw", "total"), ("raw_linked", "linked_total"),
                ("raw_without_lab_link", "historical"), ("linked_site_mismatch", "mismatch"),
                ("site_id_blank", "blank_site_id"), ("main_lab_id_blank", "blank_main_id"),
            ):
                add(site, field, row[key])

        # Reproduce the actual report's displayed totals, including its site list.
        site_codes = set(SiteData.objects.order_by().values_list("SiteCode", flat=True))
        site_codes.update(cohort(f).order_by().values_list(site_field, flat=True))
        _, sites, rows, categories, _ = summary_data(f, {code for code in site_codes if code})
        labels = {
            "Overall Received": "summary_received", "Overall Rejected": "summary_rejected",
            "Overall Accepted": "summary_accepted", "Total Raw Data Isolates": "summary_raw",
            "FOR N439 - Tagged Isolates": "summary_n439",
        }
        for row in rows:
            if row["label"] in labels:
                for site, count in zip(sites, row["counts"]):
                    add(site, labels[row["label"]], count)
        inventory = next(category for category in categories if category.get("raw_inventory"))
        for site, count in zip(sites, inventory["counts"]):
            add(site, "inventory_raw", count)

        # The report excludes blank site codes and missing usable reporting dates.
        all_raw = Referred_Data.objects.annotate(
            audit_date=Coalesce(Subquery(linked.values(RECEIPT + "__lab_date_received")[:1]),
                                "Referral_Date", "RefDate", "Default_Year"),
            audit_site=Upper(Trim("SiteCode")),
        )
        undated = all_raw.filter(audit_date__isnull=True).count()
        no_site = all_raw.filter(audit_date__year=year, audit_site="").count()
        dated_total = all_raw.filter(audit_date__year=year).count()
        self.stdout.write(f"INVENTORY AUDIT | {year} | no database writes")
        self.stdout.write("site\t" + "\t".join(METRICS))
        for site, values in sorted(table.items()):
            if any(values.values()):
                self.stdout.write(site + "\t" + "\t".join(str(values[field]) for field in METRICS))
        totals = {field: sum(values[field] for values in table.values()) for field in METRICS}
        self.stdout.write("TOTAL\t" + "\t".join(str(totals[field]) for field in METRICS))
        self.stdout.write(f"Raw records with a reporting date in {year}: {dated_total}")
        self.stdout.write(f"Raw records excluded for blank site in {year}: {no_site}")
        self.stdout.write(f"Raw records with no usable reporting date (all years): {undated}")
        self.stdout.write("Raw without lab link means no exact accession match; not proof of historical acceptance or rejection.")
        self.stdout.write("Lab without Raw means no exact accession match anywhere in Raw Data.")
        self.stdout.write("Blank ID records are included in Raw totals. N439 is counted only from stored lab tags.")
        self.stdout.write("Raw and receiving totals need not agree; never fabricate missing receiving or N439 records.")
