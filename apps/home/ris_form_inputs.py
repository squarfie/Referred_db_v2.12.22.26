"""Form input comparison and preservation for partially submitted antibiotic rows."""
from decimal import Decimal, InvalidOperation


NUMERIC_FIELDS = frozenset((
    "ab_Disk_value", "ab_MIC_value", "ab_Retest_DiskValue", "ab_Retest_MICValue",
))


def equivalent(field, current, submitted):
    if current == submitted or (current in (None, "") and submitted in (None, "")):
        return True
    if field in NUMERIC_FIELDS and current not in (None, "") and submitted not in (None, ""):
        try:
            return Decimal(str(current)) == Decimal(str(submitted))
        except (InvalidOperation, ValueError, TypeError):
            return False
    return False


def entry_values_match(entry, values):
    return all(equivalent(field, getattr(entry, field), value)
               for field, value in values.items())


def preserve_omitted_inputs(post, code, entry, *, retest=False,
                            disk_value, mic_value, disk_enris, mic_enris, mic_operand, alert_mic):
    """An absent control is not an instruction to erase its persisted field.

    An explicitly submitted blank remains a deliberate clear. An unchecked
    MIC alert checkbox is only interpreted as false when MIC controls are present.
    """
    if entry is None:
        return disk_value, mic_value, disk_enris, mic_enris, mic_operand, alert_mic
    prefix = "retest_" if retest else ""
    attrs = ("ab_Retest_DiskValue", "ab_Retest_MICValue", "ab_Retest_Disk_enRIS",
             "ab_Retest_MIC_enRIS", "ab_Retest_MIC_operand", "ab_Retest_AlertMIC") if retest else (
             "ab_Disk_value", "ab_MIC_value", "ab_Disk_enRIS",
             "ab_MIC_enRIS", "ab_MIC_operand", "ab_AlertMIC")
    keys = ("disk", "mic", "disk_enris", "mic_enris", "mic_operand")
    values = [disk_value, mic_value, disk_enris, mic_enris, mic_operand]
    for i, key in enumerate(keys):
        if f"{prefix}{key}_{code}" not in post:
            values[i] = getattr(entry, attrs[i])
    if f"{prefix}alert_mic_{code}" not in post and not any(
            f"{prefix}{key}_{code}" in post for key in ("mic", "mic_enris", "mic_operand")):
        alert_mic = getattr(entry, attrs[5])
    return *values, alert_mic


def save_without_breakpoint_refresh(entry, defaults, *, retest=False, context_unchanged):
    """Persist non-calculation edits without resetting existing breakpoints.

    Alert changes retain the existing refresh behavior because they can depend
    on breakpoint alert thresholds.
    """
    if entry is None or not context_unchanged:
        return False
    inputs = ("ab_Retest_DiskValue", "ab_Retest_MICValue", "ab_Retest_MIC_operand",
              "ab_Retest_AlertMIC") if retest else (
              "ab_Disk_value", "ab_MIC_value", "ab_MIC_operand", "ab_AlertMIC")
    if not entry_values_match(entry, {name: defaults[name] for name in inputs}):
        return False
    changes = []
    for field, value in defaults.items():
        if not equivalent(field, getattr(entry, field), value):
            setattr(entry, field, value)
            changes.append(field)
    if changes:
        entry.save(update_fields=changes)
    return True
