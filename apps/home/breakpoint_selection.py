"""Select catalog breakpoints using organism taxonomy, never display panels."""


def _text(value):
    return str(value or "").strip().lower()


def has_thresholds(bp):
    """Nonblank threshold information, not a guarantee of interpretability."""
    return any(_text(getattr(bp, field, None)) not in ("", "-")
               for field in ("R_val", "I_val", "SDD_val", "S_val"))


def is_flag_only(bp):
    """Identify threshold-free emerging rules, not general missing breakpoints."""
    return not has_thresholds(bp) and (
        _text(getattr(bp, "Spec_code", "")) not in ("", "-")
        or any(bool(getattr(bp, name, False)) for name in (
            "Emerging_specimen", "Emerging_Org_Flag", "Emerging_Abx_Flag"))
        or any(_text(getattr(bp, name, "")) not in ("", "-") for name in (
            "Emerging_Pheno_Flag", "Emerging_Pheno_Flag_Other"))
    )


def select_catalog_breakpoint(candidates, organism_keys, target_year, year_as_int, *,
                              interpretation_only=False, allow_future_year=False):
    """Return (breakpoint, reason) for one antibiotic, method and guideline.

    Legacy flag selection and RIS selection are separate. RIS ignores specimen
    metadata and skips threshold-free flag records, without guessing past a
    blank general breakpoint at the most applicable year/organism rank.
    Opt-in retrospective previews may select the earliest future year only
    if no exact or previous year exists; normal encoding remains unchanged.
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
    if interpretation_only:
        candidates = [bp for bp in candidates if not is_flag_only(bp)]
        if not candidates:
            return None, "emerging_rules_only"
    else:
        candidates = [bp for bp in candidates if not _text(bp.Spec_code)]
        if not candidates:
            return None, "specimen_specific_only"

    by_year = {}
    for bp in candidates:
        year = year_as_int(bp.Year)
        if year is not None:
            by_year.setdefault(year, []).append(bp)
    if not by_year:
        return None, "invalid_breakpoint_year"
    eligible = [year for year in by_year if target_year is None or year <= target_year]
    if eligible:
        year = max(eligible)
    elif interpretation_only and allow_future_year:
        year = min(by_year)
    else:
        return None, "future_year_only"
    best_rank = max(ranks.get(_text(bp.Org), 0) for bp in by_year[year])
    best = [bp for bp in by_year[year] if ranks.get(_text(bp.Org), 0) == best_rank]
    if interpretation_only and not any(has_thresholds(bp) for bp in best):
        return min(best, key=lambda bp: bp.pk), "no_thresholds"
    signatures = {(bp.R_val, bp.I_val, bp.SDD_val, bp.S_val, bp.Potency) for bp in best}
    if len(signatures) != 1:
        return None, "conflicting_breakpoints"
    return min(best, key=lambda bp: bp.pk), "matched"
