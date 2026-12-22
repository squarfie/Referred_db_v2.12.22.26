"""Aggregate catalog evidence, not a determination of clinical applicability."""
from collections import defaultdict
from apps.home.breakpoint_selection import has_thresholds, is_flag_only


def norm(value):
    return str(value or "").strip().upper()


def joined(values):
    return "|".join(sorted({str(value) for value in values if value not in (None, "")}))


# Distinguish a missing catalog entry from a present, threshold-free entry.
# None of these statuses establishes that the published standard has no rule.
REVIEW_REASONS = {
    "future_year_only": "historical_catalog_coverage_gap",
    "no_antibiotic_method": "test_identity_or_catalog_gap",
    "no_organism_match": "taxonomy_or_catalog_gap",
    "no_clsi": "guideline_coverage_gap",
    "no_thresholds": "matched_catalog_row_without_thresholds",
    "emerging_rules_only": "flag_rules_only_in_loaded_catalog",
    "matched_but_not_interpretable": "threshold_or_measurement_review",
    "conflicting_breakpoints": "conflicting_catalog_rows",
    "missing_parent_context": "missing_isolate_context",
    "missing_lookup_context": "missing_isolate_context",
    "invalid_breakpoint_year": "invalid_catalog_year",
    "unusable_explicit_metadata": "saved_metadata_review",
    "saved_metadata": "saved_calculation_available_review",
    "catalog_proposed": "current_catalog_calculation_available_review",
}


def review_reason(status):
    return REVIEW_REASONS.get(status, "unclassified_review_required")


def comparison(encoded, proposed):
    if not proposed:
        return "no_proposal_encoded_present" if norm(encoded) else "no_proposal_encoded_missing"
    if not norm(encoded):
        return "encoded_missing"
    return "encoded_agrees" if norm(encoded) == norm(proposed) else "encoded_differs"


class CatalogCoverage:
    """Index the loaded catalog once. Alternative test codes are review hints only."""

    def __init__(self, breakpoints, antibiotics, year_as_int):
        self.by_code = defaultdict(dict)
        self.by_family = defaultdict(dict)
        self.antibiotics = defaultdict(list)
        self.year_as_int = year_as_int
        for bp in breakpoints:
            for code in {norm(bp.Whonet_Abx), norm(bp.Antibiotic_list_id)} - {""}:
                self.by_code[code][bp.pk] = bp
            if norm(bp.Abx_code):
                self.by_family[norm(bp.Abx_code)][bp.pk] = bp
        for antibiotic in antibiotics:
            self.antibiotics[norm(antibiotic.Whonet_Abx)].append(antibiotic)

    def evidence(self, code, method, organism_keys, year):
        code, method = norm(code), norm(method)
        keys = {norm(key) for key in organism_keys} - {""}
        # These comparisons deliberately mirror the resolver's DB comparisons
        # (case-insensitive WHONET/method, exact FK target, no trimming DB fields).
        # Normalized-only matches are reported separately as possible data issues.
        possible = list(self.by_code.get(code, {}).values())
        exact = [bp for bp in possible if code and (
            str(bp.Whonet_Abx or "").upper() == code or bp.Antibiotic_list_id == code)]
        exact_method = [bp for bp in exact if str(bp.Test_Method or "").upper() == method]
        clsi = [bp for bp in exact_method if str(bp.Guidelines or "").upper() == "CLSI"]
        matched = [bp for bp in clsi if not bp.Org or str(bp.Org).upper() in keys]
        general = [bp for bp in matched if not is_flag_only(bp)]
        threshold = [bp for bp in general if has_thresholds(bp)]
        eligible = [bp for bp in general if year is not None and
                    (self.year_as_int(bp.Year) is not None and self.year_as_int(bp.Year) <= year)]
        # Prefer exact registry family, otherwise use the WHONET prefix only as a hint.
        registered = self.antibiotics.get(code, [])
        families = {norm(row.Abx_code) for row in registered if norm(row.Abx_code)}
        family_source = "registry" if families else "whonet_prefix_hint"
        families = families or ({code.split("_", 1)[0]} if code else set())
        alternatives = {}
        for family in families:
            for bp in self.by_family.get(family, {}).values():
                if norm(bp.Test_Method) == method and norm(bp.Guidelines) == "CLSI":
                    if norm(bp.Whonet_Abx) != code and norm(bp.Antibiotic_list_id) != code:
                        alternatives[bp.pk] = bp
        alt = joined(f"{bp.Whonet_Abx} [{bp.Potency or 'unspecified'}]"
                     for bp in alternatives.values())
        def years(rows):
            return joined(self.year_as_int(bp.Year) for bp in rows)
        return {
            "registry_exact_code_count": len(registered),
            "registry_methods": joined(row.Test_Method for row in registered),
            "registry_potencies": joined(row.Potency for row in registered),
            "exact_code_catalog_rows": len(exact),
            "normalized_only_code_rows": len(possible) - len(exact),
            "exact_code_methods": joined(bp.Test_Method for bp in exact),
            "exact_method_clsi_rows": len(clsi),
            "catalog_organisms": joined(bp.Org or "(generic)" for bp in clsi),
            "organism_matched_rows": len(matched),
            "matched_catalog_years": years(general),
            "nonblank_threshold_years": years(threshold),
            "historically_eligible_rows": len(eligible),
            "historically_eligible_nonblank_rows": sum(has_thresholds(bp) for bp in eligible),
            "matched_flag_only_rows": len(matched) - len(general),
            "matched_breakpoint_ids": joined(bp.pk for bp in matched),
            "alternate_test_codes_review_only": alt,
            "alternate_family_source": family_source if alt else "",
        }, matched
