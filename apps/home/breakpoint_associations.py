def reset_side_breakpoints(entry, side):
    """Remove only known associations belonging exclusively to the edited side."""
    if side not in ("site", "retest"):
        raise ValueError("Invalid breakpoint side")
    other = "retest" if side == "site" else "site"
    fields = [f"{side}_{method}_breakpoint" for method in ("disk", "mic")]
    old = {getattr(entry, field + "_id") for field in fields} - {None}
    keep = {getattr(entry, f"{other}_{method}_breakpoint_id") for method in ("disk", "mic")} - {None}
    # Unknown legacy links cannot safely be attributed to either side.
    if old - keep:
        entry.ab_breakpoints_id.remove(*(old - keep))
    snapshots = dict(getattr(entry, 'breakpoint_snapshots', {}) or {})
    for method in ('disk', 'mic'):
        snapshots[f'{side}_{method}'] = None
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
