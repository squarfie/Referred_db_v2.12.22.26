"""Select catalog breakpoints using organism taxonomy, never display panels."""


def _text(value):
    return str(value or "").strip().lower()


def specimen_code_tokens(value):
    """WHONET catalog specimen lists may contain pipe-delimited codes."""
    return frozenset(_text(token) for token in str(value or "").split("|") if _text(token))


def select_catalog_breakpoint(candidates, organism_keys, target_year, year_as_int, *, specimen_keys=None):
    """Return (breakpoint, reason); candidates are for one test code and method.

    Keep the existing year-first policy. By default select general rows only.
    Explicit specimen_keys selects only applicable specimen-specific rows for
    a separate, read-only preview.
    """
    candidates = list(candidates)
    if not candidates:
        return None, "no_antibiotic_method"
    candidates = [bp for bp in candidates if _text(bp.Guidelines) == "clsi"]
    if not candidates:
        return None, "no_clsi"
    ranks = {_text(key): i + 1 for i, key in enumerate(organism_keys) if _text(key)}
    candidates = [bp for bp in candidates if not _text(bp.Org) or _text(bp.Org) in ranks]
    if not candidates:
        return None, "no_organism_match"
    if specimen_keys is None:
        candidates = [bp for bp in candidates if not _text(bp.Spec_code)]
        if not candidates:
            return None, "specimen_specific_only"
    else:
        keys = frozenset(_text(key) for key in specimen_keys if _text(key))
        if not keys:
            return None, "missing_specimen_context"
        candidates = [bp for bp in candidates if specimen_code_tokens(bp.Spec_code) & keys]
        if not candidates:
            return None, "no_specimen_match"

    by_year = {}
    for bp in candidates:
        year = year_as_int(bp.Year)
        if year is not None:
            by_year.setdefault(year, []).append(bp)
    if not by_year:
        return None, "invalid_breakpoint_year"
    eligible = [year for year in by_year if target_year is None or year <= target_year]
    if not eligible:
        return None, "future_year_only"
    year = max(eligible)
    best_rank = max(ranks.get(_text(bp.Org), 0) for bp in by_year[year])
    best = [bp for bp in by_year[year] if ranks.get(_text(bp.Org), 0) == best_rank]
    signatures = {(bp.R_val, bp.I_val, bp.SDD_val, bp.S_val, bp.Potency) for bp in best}
    if len(signatures) != 1:
        return None, "conflicting_breakpoints"
    return min(best, key=lambda bp: bp.pk), "matched"
