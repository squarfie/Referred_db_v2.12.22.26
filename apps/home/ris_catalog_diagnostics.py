"""Read-only evidence for the interpretation-only breakpoint matching policy."""
from collections import Counter
from functools import lru_cache

from django.db.models import Q

from apps.home.models import BreakpointsTable
from apps.home.breakpoint_selection import (
    has_thresholds, is_flag_only, select_catalog_breakpoint,
)
from apps.home_final.utils import _organism_panel_keys, _panel_key_filter, _year_as_int


def norm(value):
    return str(value or "").strip().lower()


@lru_cache(maxsize=10000)
def catalog_rows(code, org, method):
    """Return eligible organism/antibiotic/method rows, without a specimen filter."""
    keys = _organism_panel_keys(org)
    return tuple(
        BreakpointsTable.objects.filter(
            Q(Antibiotic_list_id=code.upper()) | Q(Whonet_Abx__iexact=code),
            Test_Method__iexact=method,
            Guidelines__iexact="CLSI",
        ).filter(_panel_key_filter(keys))
    )


def make_interpretation_preview_resolver():
    """Preview the corrected policy without changing the live flagging workflow."""
    @lru_cache(maxsize=10000)
    def cached(code, year, org, method):
        keys = _organism_panel_keys(org)
        candidates = catalog_rows(code, org, method)
        if not candidates:
            queryset = BreakpointsTable.objects.filter(
                Q(Antibiotic_list_id=code.upper()) | Q(Whonet_Abx__iexact=code),
                Test_Method__iexact=method,
            )
            if not queryset.exists():
                return None, "no_antibiotic_method"
            if not queryset.filter(Guidelines__iexact="CLSI").exists():
                return None, "no_clsi"
            return None, "no_organism_match"
        return select_catalog_breakpoint(
            candidates, keys, year, _year_as_int, interpretation_only=True,
        )

    def resolve(code, year, org, method):
        return cached(norm(code), year, norm(org), str(method or "").strip().upper())

    return resolve


class CatalogDiagnostics:
    def __init__(self):
        self.details = Counter()

    def record(self, status, entry, parent, bp, *, final, retest, disk):
        prefix = "f_" if final else ""
        date = getattr(parent, prefix + "Spec_Date", None)
        year = getattr(date, "year", None)
        org = norm(getattr(parent, prefix + ("ars_OrgCode" if retest else "Site_Org"), None))
        code = norm(entry.ab_Retest_Abx_code if retest else entry.ab_Abx_code)
        method = "DISK" if disk else "MIC"
        if status == "future_year_only":
            years = [_year_as_int(row.Year) for row in catalog_rows(code, org, method)
                     if not is_flag_only(row)]
            earliest = min((y for y in years if y is not None), default=None)
            self.details[(status, f"specimen year={year} earliest catalog year={earliest}")] += 1
        elif status == "emerging_rules_only":
            rows = catalog_rows(code, org, method)
            flag_specs = sorted({norm(row.Spec_code) for row in rows if norm(row.Spec_code)})
            self.details[(status, f"{code.upper()} org={org} flag_spec_codes={','.join(flag_specs) or '(blank)'}")] += 1
        elif status in ("matched_but_not_interpretable", "no_thresholds") and bp is not None:
            self.details[("uninterpretable_threshold_type",
                          "nonblank thresholds unresolved" if has_thresholds(bp)
                          else "all thresholds blank/dash")] += 1
            self.details[(status, f"{code.upper()} org={bp.Org} year={bp.Year} "
                          f"R={bp.R_val!r} I={bp.I_val!r} SDD={bp.SDD_val!r} S={bp.S_val!r}")] += 1
        elif status == "catalog_proposed" and bp is not None and norm(bp.Spec_code):
            self.details[("catalog_proposed_with_flag_spec_code",
                          f"{code.upper()} org={bp.Org} year={bp.Year}")] += 1
        elif status in ("no_antibiotic_method", "no_organism_match"):
            self.details[(status, f"{code.upper()} org={org} specimen year={year}")] += 1

    def lines(self, limit):
        for category in sorted({key for key, _ in self.details}):
            yield f"  {category} (top {limit} patterns):"
            counts = Counter({detail: count for (key, detail), count in self.details.items() if key == category})
            for detail, count in counts.most_common(limit):
                yield f"    {count}: {detail}"
