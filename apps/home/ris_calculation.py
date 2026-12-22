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
