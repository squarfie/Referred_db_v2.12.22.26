"""Small, append-only records of scientific-date and storage changes."""
from .models import LaboratoryBiobank, LaboratoryRecordChange


STORAGE_FIELDS = (
    "lyo_box_name", "lyo_box_number", "lyo_position", "refrigerator_number", "lyo_location",
    "supplementary_box_name", "supplementary_box_number", "supplementary_position",
    "freezer_number", "supplementary_location", "storage_location", "storage_box", "box_position",
    "preservation_method", "container", "skimmed_milk", "tsbg", "remarks",
    "lyo_date_encoded", "supplementary_date_encoded",
)
DATE_FIELDS = ("date_harvested", "date_lyophilized")


def snapshot(bank, fields):
    return {field: (value.isoformat() if hasattr(value, "isoformat") else value)
            for field in fields for value in [getattr(bank, field)]}


def record_change(bank, kind, before, user, note="", force=False):
    after = snapshot(bank, before)
    changed = [key for key in before if before[key] != after[key]]
    if changed or force:
        return LaboratoryRecordChange.objects.create(
            isolate=bank.isolate, kind=kind, before={key: before[key] for key in changed},
            after={key: after[key] for key in changed}, performed_by=user, note=note,
        )


def history_rows(isolate):
    for entry in isolate.record_changes.select_related("performed_by"):
        entry.changes = [(LaboratoryBiobank._meta.get_field(key).verbose_name.capitalize(),
                          entry.before.get(key), value) for key, value in entry.after.items()]
        yield entry
