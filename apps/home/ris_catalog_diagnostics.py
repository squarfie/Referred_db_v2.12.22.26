"""Aggregate read-only evidence for unresolved historical results."""
from collections import Counter
from functools import lru_cache

from django.db.models import Q

from apps.home.models import BreakpointsTable
from apps.home.breakpoint_selection import specimen_code_tokens, select_catalog_breakpoint
from apps.home_final.utils import _organism_panel_keys, _panel_key_filter, _year_as_int


def norm(value):
    return str(value or "").strip().lower()


@lru_cache(maxsize=10000)
def catalog_rows(code, org, method):
    """Same identity and organism filters as the current resolver."""
    keys = _organism_panel_keys(org)
    return tuple(
        BreakpointsTable.objects.filter(
            Q(Antibiotic_list_id=code.upper()) | Q(Whonet_Abx__iexact=code),
            Test_Method__iexact=method,
            Guidelines__iexact="CLSI",
        ).filter(_panel_key_filter(keys))
        .values_list("Year", "Spec_code")
    )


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
        if status in ("future_year_only", "specimen_specific_only"):
            rows = catalog_rows(code, org, method)
            if status == "future_year_only":
                valid_years = [_year_as_int(y) for y, specimen in rows if specimen in (None, "")]
                valid_years = [y for y in valid_years if y is not None]
                earliest = min(valid_years, default=None)
                self.details[(status, f"specimen year={year} earliest general catalog year={earliest}")] += 1
            else:
                specimen = getattr(parent, prefix + "Spec_Type", None)
                group = getattr(specimen, "Specimen_Code_Grp", None)
                keys = {norm(getattr(specimen, "Specimen_code", None)),
                        norm(getattr(group, "Specimen_code", None))} - {""}
                eligible = {token for y, s in rows
                            if _year_as_int(y) is not None and year is not None and _year_as_int(y) <= year
                            for token in specimen_code_tokens(s)}
                available = {token for _, s in rows for token in specimen_code_tokens(s)}
                if not keys:
                    reason = "missing specimen code/group"
                elif keys & eligible:
                    reason = "matching specimen/group in eligible year"
                elif keys & available:
                    reason = "matching specimen/group only outside eligible year"
                else:
                    reason = "no matching specimen/group"
                self.details[(status, reason)] += 1
                self.details[("specimen_candidate_codes",
                              f"isolate={','.join(sorted(keys)) or '(blank)'} "
                              f"catalog={','.join(sorted(available)) or '(blank)'}")] += 1
        elif status in ("matched_but_not_interpretable", "specimen_matched_but_not_interpretable") and bp is not None:
            # Group by the actual reference row's thresholds, rather than
            # emitting isolate IDs or individual patient records.
            threshold_values = (bp.R_val, bp.I_val, bp.SDD_val, bp.S_val)
            blank = all(norm(v) in ("", "-") for v in threshold_values)
            self.details[("uninterpretable_threshold_type",
                          "all thresholds blank/dash" if blank else "nonblank thresholds unresolved")] += 1
            self.details[(status,
                          f"{code.upper()} org={bp.Org} year={bp.Year} "
                          f"R={bp.R_val!r} I={bp.I_val!r} SDD={bp.SDD_val!r} S={bp.S_val!r}")] += 1
        elif status in ("no_antibiotic_method", "no_organism_match"):
            self.details[(status, f"{code.upper()} org={org} specimen year={year}")] += 1

    def lines(self, limit):
        categories = sorted({category for category, _ in self.details})
        for category in categories:
            yield f"  {category} (top {limit} patterns):"
            counts = Counter({detail: count for (key, detail), count in self.details.items() if key == category})
            for detail, count in counts.most_common(limit):
                yield f"    {count}: {detail}"

def make_specimen_preview_resolver():
    """Use the same antibiotic/method/taxonomy filters; never select future years."""
    @lru_cache(maxsize=10000)
    def resolve(code, year, org, method, specimen_keys):
        organism_keys = _organism_panel_keys(org)
        candidates = BreakpointsTable.objects.filter(
            Q(Antibiotic_list_id=code.upper()) | Q(Whonet_Abx__iexact=code),
            Test_Method__iexact=method, Guidelines__iexact="CLSI",
        ).filter(_panel_key_filter(organism_keys))
        return select_catalog_breakpoint(
            candidates, organism_keys, year, _year_as_int, specimen_keys=specimen_keys,
        )
    return resolve
