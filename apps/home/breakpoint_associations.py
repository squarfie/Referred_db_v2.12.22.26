def reset_side_breakpoints(entry, side):
    """Remove only known associations belonging exclusively to the edited side."""
    if side not in ("site", "retest"):
        raise ValueError("Invalid breakpoint side")
    other = "retest" if side == "site" else "site"
    fields = [f"{side}_{method}_breakpoint" for method in ("disk", "mic")]
    snapshots = dict(getattr(entry, 'breakpoint_snapshots', {}) or {})
    flag_refs = dict(snapshots.get("legacy_flag_refs") or {})

    def legacy_ids(which_side):
        return {flag_refs.get(f"{which_side}_{method}",
                              getattr(entry, f"{which_side}_{method}_breakpoint_id"))
                for method in ("disk", "mic")} - {None}

    old = legacy_ids(side)
    keep = legacy_ids(other)
    # Unknown legacy links cannot safely be attributed to either side.
    if old - keep:
        entry.ab_breakpoints_id.remove(*(old - keep))
    for method in ('disk', 'mic'):
        snapshots[f'{side}_{method}'] = None
        if flag_refs:
            flag_refs[f"{side}_{method}"] = None
    if flag_refs:
        snapshots["legacy_flag_refs"] = flag_refs
    entry.breakpoint_snapshots = snapshots
    for field in fields:
        setattr(entry, field, None)
    if keep:
        entry.ab_breakpoints_id.add(*keep)


def capture_breakpoint_snapshot(entry, side, method, bp):
    snapshots = dict(getattr(entry, "breakpoint_snapshots", {}) or {})
    snapshots[f"{side}_{method}"] = {
        "guideline": bp.Guidelines, "year": bp.Year, "organism": bp.Org,
        "method": bp.Test_Method, "R": bp.R_val, "I": bp.I_val,
        "S": bp.S_val, "SDD": bp.SDD_val,
    }
    entry.breakpoint_snapshots = snapshots


def capture_legacy_flag_links(entry, side, disk_rule, mic_rule):
    """Keep the historical M2M flag source distinct from explicit RIS FKs.

    Record each method even when absent, so later resets can safely remove
    only known legacy links. Old unknown links remain untouched.
    """
    if side not in ("site", "retest"):
        raise ValueError("Invalid breakpoint side")
    snapshots = dict(getattr(entry, "breakpoint_snapshots", {}) or {})
    refs = dict(snapshots.get("legacy_flag_refs") or {})
    ids = set()
    for method, rule in (("disk", disk_rule), ("mic", mic_rule)):
        pk = rule.pk if rule is not None else None
        refs[f"{side}_{method}"] = pk
        if pk is not None:
            ids.add(pk)
    if ids:
        entry.ab_breakpoints_id.add(*ids)
    snapshots["legacy_flag_refs"] = refs
    entry.breakpoint_snapshots = snapshots
