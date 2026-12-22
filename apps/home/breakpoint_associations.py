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
    for field in fields:
        setattr(entry, field, None)
    if keep:
        entry.ab_breakpoints_id.add(*keep)
