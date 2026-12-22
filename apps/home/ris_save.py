"""Recalculate only results whose persisted calculation inputs changed."""
from decimal import Decimal, InvalidOperation

from apps.home.ris_calculation import calculate_entry_ris


METHODS = (
    ("site", "disk", "ab_Disk_value", "ab_Disk_RIS"),
    ("site", "mic", "ab_MIC_value", "ab_MIC_RIS"),
    ("retest", "disk", "ab_Retest_DiskValue", "ab_Retest_Disk_RIS"),
    ("retest", "mic", "ab_Retest_MICValue", "ab_Retest_MIC_RIS"),
)

FIELDS = {"breakpoint_snapshots"}
for side, method, value_field, _ in METHODS:
    retest = side == "retest"
    prefix = "ab_Ret_" if retest else "ab_"
    FIELDS.update((value_field, f"{side}_{method}_breakpoint_id",
                   "ab_Retest_Abx_code" if retest else "ab_Abx_code",
                   "ab_Ret_Org" if retest else "ab_Site_Org"))
    FIELDS.update(prefix + key + "_breakpoint" for key in ("R", "I", "S", "SDD"))
    if method == "mic":
        FIELDS.add("ab_Retest_MIC_operand" if retest else "ab_MIC_operand")
FIELDS = tuple(sorted(FIELDS))


def _number(value):
    if value is None:
        return None
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return value


def _text(value):
    return str(value or "").strip().upper()


def _signature(data, side, method, value_field):
    retest = side == "retest"
    key = f"{side}_{method}"
    snapshots = data.get("breakpoint_snapshots") or {}
    reference = data.get(key + "_breakpoint_id")
    if key in snapshots:
        source = ("snapshot", snapshots[key])
    elif reference is not None:
        source = ("reference", reference)
    else:
        prefix = "ab_Ret_" if retest else "ab_"
        source = ("legacy", tuple(data.get(prefix + k + "_breakpoint")
                                  for k in ("R", "I", "S", "SDD")))
    operand = data.get("ab_Retest_MIC_operand" if retest else "ab_MIC_operand")
    return (_number(data.get(value_field)),
            _text(data.get("ab_Retest_Abx_code" if retest else "ab_Abx_code")),
            _text(data.get("ab_Ret_Org" if retest else "ab_Site_Org")),
            _text(operand) if method == "mic" else "", source)


def changed_methods(before, after):
    return tuple(spec for spec in METHODS
                 if _signature(before, *spec[:3]) != _signature(after, *spec[:3]))


def prepare_ris_save(sender, instance, *, using, update_fields=None, raw=False, **kwargs):
    """Capture the old persisted inputs; respect partial saves and fixture loads."""
    instance._ris_pending = ()
    if raw or getattr(instance, "_preserve_ris_on_save", False):
        return
    if update_fields is not None and not any(
            name in update_fields or (name.endswith("_id") and name[:-3] in update_fields)
            for name in FIELDS):
        return
    before = (sender._base_manager.using(using).filter(pk=instance.pk)
              .values(*FIELDS).first() if instance.pk is not None else None)
    if before is None:
        # A copied/imported explicit nonblank result must not be silently replaced.
        instance._ris_pending = tuple(spec for spec in METHODS
                                      if not getattr(instance, spec[3], ""))
        return
    after = dict(before)
    for name in FIELDS:
        if (update_fields is None or name in update_fields
                or (name.endswith("_id") and name[:-3] in update_fields)):
            after[name] = getattr(instance, name)
    instance._ris_pending = changed_methods(before, after)


def update_saved_ris(sender, instance, *, using=None, update_fields=None, raw=False, **kwargs):
    if raw or getattr(instance, "_preserve_ris_on_save", False):
        return
    # Direct calls in existing calculation tests intentionally request all methods.
    methods = getattr(instance, "_ris_pending", METHODS)
    if not methods:
        return
    real_save = sender is not None and using is not None
    # A partial save may leave unrelated unsaved values on the caller's instance.
    source = (sender._base_manager.using(using).get(pk=instance.pk)
              if real_save and update_fields is not None else instance)
    updates = {}
    for side, method, _, result_field in methods:
        result = calculate_entry_ris(source, is_retest=side == "retest", is_disk=method == "disk")
        if result != (getattr(source, result_field) or ""):
            setattr(instance, result_field, result)
            updates[result_field] = result
    if updates:
        if real_save:
            # No recursive save/recalculation. Later registered receivers see the new values.
            sender._base_manager.using(using).filter(pk=instance.pk).update(**updates)
        else:
            instance.save(update_fields=list(updates))
