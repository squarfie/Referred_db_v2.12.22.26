"""Shared calculation for numeric clinical breakpoint thresholds."""
from decimal import Decimal, InvalidOperation


def determine_ris(value, r_breakpoint, i_breakpoint, s_breakpoint,
                  sdd_breakpoint, is_disk=False, operand=""):
    def number(raw):
        result = Decimal(str(raw).strip())
        if not result.is_finite() or result < 0:
            raise ValueError
        if is_disk and result != result.to_integral_value():
            raise ValueError
        return result

    def interval(raw):
        if raw is None or str(raw).strip() in ("", "-"):
            return None
        parts = str(raw).strip().split("-")
        if len(parts) not in (1, 2):
            raise ValueError
        low, high = number(parts[0]), number(parts[-1])
        if low > high:
            raise ValueError
        return low, high

    try:
        v = number(value)
        r = number(r_breakpoint) if r_breakpoint not in (None, "", "-") else None
        s = number(s_breakpoint) if s_breakpoint not in (None, "", "-") else None
        i, sdd = interval(i_breakpoint), interval(sdd_breakpoint)
    except (InvalidOperation, ValueError, TypeError):
        return ""
    if r is not None and s is not None and (r >= s if is_disk else s >= r):
        return ""

    # Each category is an explicit closed interval. Do not infer missing categories.
    inf = Decimal("Infinity")
    ranges = []
    if r is not None:
        ranges.append(("R", Decimal(0) if is_disk else r, r if is_disk else inf))
    if s is not None:
        ranges.append(("S", s if is_disk else Decimal(0), inf if is_disk else s))
    for label, bounds in (("I", i), ("SDD", sdd)):
        if bounds:
            ranges.append((label, *bounds))

    operand = str(operand or "").strip()
    if operand not in ("", "<", "<=", ">", ">=") or (is_disk and operand):
        return ""
    low, high = (Decimal(0), v) if operand in ("<", "<=") else (
        (v, inf) if operand in (">", ">=") else (v, v))
    if operand == "<" and v == 0:
        return ""
    # Conservative for strict inequalities: include the boundary rather than
    # assuming a particular dilution series.
    matches = [label for label, a, b in ranges if a <= low and high <= b]
    overlaps = [label for label, a, b in ranges if a <= high and low <= b]
    return matches[0] if len(matches) == 1 and overlaps == matches else ""


def calculate_entry_ris(entry, *, is_retest=False, is_disk=False):
    """Use explicit method references; never share ambiguous legacy thresholds."""
    side = "retest" if is_retest else "site"
    disk_value = entry.ab_Retest_DiskValue if is_retest else entry.ab_Disk_value
    mic_value = entry.ab_Retest_MICValue if is_retest else entry.ab_MIC_value
    value = disk_value if is_disk else mic_value
    if value is None:
        return ""
    disk_bp = getattr(entry, f"{side}_disk_breakpoint", None)
    mic_bp = getattr(entry, f"{side}_mic_breakpoint", None)
    bp = disk_bp if is_disk else mic_bp
    snapshots = getattr(entry, 'breakpoint_snapshots', {}) or {}
    key = f"{side}_{'disk' if is_disk else 'mic'}"
    if key in snapshots:
        snapshot = snapshots[key]
        if not snapshot or (snapshot.get('method') or '').upper() != ('DISK' if is_disk else 'MIC'):
            return ""
        thresholds = tuple(snapshot.get(k) for k in ('R', 'I', 'S', 'SDD'))
    elif bp is not None:
        if (bp.Test_Method or "").upper() != ("DISK" if is_disk else "MIC"):
            return ""
        thresholds = (bp.R_val, bp.I_val, bp.S_val, bp.SDD_val)
    elif disk_bp is not None or mic_bp is not None or (disk_value is not None and mic_value is not None):
        return ""
    else:
        prefix = "ab_Ret_" if is_retest else "ab_"
        thresholds = tuple(getattr(entry, prefix + key + "_breakpoint") for key in ("R", "I", "S", "SDD"))
    operand = "" if is_disk else getattr(entry, "ab_Retest_MIC_operand" if is_retest else "ab_MIC_operand", "")
    return determine_ris(value, *thresholds, is_disk=is_disk, operand=operand)
