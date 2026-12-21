"""Count site-tested flagged antibiotics and the subset lacking a Final Data ARSRL result."""
from collections import Counter, defaultdict

from django.db.models import OuterRef, Subquery
from django.db.models.functions import Coalesce, Trim, Upper

from apps.home.models import Antibiotic_List
from apps.home_final.models import Final_AntibioticEntry, Final_Data
from apps.home_final.services.concordance import ast_base_code
from apps.receiving.models import LaboratoryIsolate


# A measured value or a real interpretation is evidence of testing.
# Placeholder interpretations (NT, ND, N/A, etc.) are not results.
TESTED_INTERPRETATIONS = {"S", "I", "R", "SDD", "NS"}


def _tested(disk, mic, *interpretations):
    return (
        disk is not None or mic is not None
        or any((value or "").strip().upper() in TESTED_INTERPRETATIONS
               for value in interpretations)
    )


def _antibiotic_code(whonet, base):
    return ast_base_code(whonet or "") or ast_base_code(base or "")


def counts_by_site(year, site=""):
    """Return (site-tested counts, ARSRL-not-tested counts) by sentinel site.

    Each count uses distinct (Final Data isolate, flagged antibiotic) pairs.

    A retest for the same antibiotic by either method, even on a separate
    entry, satisfies the requirement. Use receipt date/site when available;
    older Final Data without a receiving record uses its referral date/site.
    """
    flagged = {
        code
        for whonet, base in Antibiotic_List.objects.filter(For_N439=True).values_list(
            "Whonet_Abx", "Abx_code"
        )
        for code in (_antibiotic_code(whonet, base), ast_base_code(base))
        if code
    }
    if not flagged:
        return {}, {}

    receiving = LaboratoryIsolate.objects.filter(accession_number=OuterRef("f_AccessionNo"))
    receipt = "accession_range__laboratory_receiving__receipt"
    finals = Final_Data.objects.annotate(
        monitoring_date=Coalesce(
            Subquery(receiving.values(receipt + "__lab_date_received")[:1]),
            "f_Referral_Date",
        ),
        monitoring_site=Upper(Trim(Coalesce(
            Subquery(receiving.values(receipt + "__site__SiteCode")[:1]),
            "f_SiteCode",
        ))),
    ).filter(monitoring_date__year=year).exclude(monitoring_site="")
    if site:
        finals = finals.filter(monitoring_site=site.strip().upper())

    site_by_id = dict(finals.values_list("pk", "monitoring_site"))
    tested_by_site = defaultdict(set)
    tested_by_ars = defaultdict(set)
    entries = Final_AntibioticEntry.objects.filter(
        ab_idNum_f_referred_id__in=finals.values("pk")
    ).values_list(
        "ab_idNum_f_referred_id", "ab_Abx_code", "ab_Abx",
        "ab_Disk_value", "ab_MIC_value", "ab_Disk_RIS", "ab_Disk_enRIS",
        "ab_MIC_RIS", "ab_MIC_enRIS",
        "ab_Retest_Abx_code", "ab_Retest_Abx",
        "ab_Retest_DiskValue", "ab_Retest_MICValue", "ab_Retest_Disk_RIS",
        "ab_Retest_Disk_enRIS", "ab_Retest_MIC_RIS", "ab_Retest_MIC_enRIS",
    )
    for row in entries.iterator(chunk_size=2000):
        isolate_id, site_whonet, site_base = row[:3]
        ars_whonet, ars_base = row[9:11]
        site_code = _antibiotic_code(site_whonet, site_base)
        ars_code = _antibiotic_code(ars_whonet, ars_base)
        if site_code in flagged and _tested(*row[3:9]):
            tested_by_site[isolate_id].add(site_code)
        if ars_code in flagged and _tested(*row[11:]):
            tested_by_ars[isolate_id].add(ars_code)

    site_counts = Counter()
    missing_counts = Counter()
    for isolate_id, antibiotics in tested_by_site.items():
        site_code = site_by_id.get(isolate_id)
        if site_code:
            site_counts[site_code] += len(antibiotics)
            missing_counts[site_code] += len(antibiotics - tested_by_ars[isolate_id])
    return dict(site_counts), dict(missing_counts)
