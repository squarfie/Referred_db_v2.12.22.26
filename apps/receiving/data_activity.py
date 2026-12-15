"""Batch-linked Raw/Final data audit events for the Receiving tracking timeline.

Use Django's existing LogEntry table so existing installations need no migration.
These records describe successful operations; they never store patient identifiers,
AST values, or other sensitive old/new values in free-form messages.
"""
import json

from django.contrib.admin.models import CHANGE, LogEntry
from django.contrib.contenttypes.models import ContentType

from apps.home.models import Batch_Table, Referred_Data


DATA_ACTIVITY_PREFIX = "referred_data_activity"
ACTIVITY_LABELS = {
    "raw_saved": ("Raw Data saved", "Raw Data"),
    "raw_initial_encoded": ("Raw Data initially encoded", "Raw Data"),
    "raw_edited": ("Raw Data edited", "Raw Data"),
    "raw_imported": ("Raw Data imported", "Raw Data"),
    "final_saved": ("Final Data edited", "Final Data"),
    "final_initial_copied": ("Final Data initially copied", "Final Data"),
    "final_batch_copied": ("Raw Data copied to Final", "Final Data"),
    "final_isolate_copied": ("Raw accession copied to Final", "Final Data"),
    "final_copy_undone": ("Final copy undone", "Final Data"),
    "released": ("Report released", "Verification"),
}


def record_data_activity(*, batch_id, user, action, accession="", fields=(), details=""):
    """Record an audit event in the same DB transaction as the mutation.

    Caller must invoke only AFTER a successful write. The event fails closed:
    if its insert fails, the enclosing atomic transaction must roll back.
    """
    if not batch_id or not user or not user.is_authenticated:
        return None
    if action not in ACTIVITY_LABELS:
        raise ValueError("Unknown data activity")
    payload = {
        "type": DATA_ACTIVITY_PREFIX,
        "action": action,
        "accession": str(accession or "")[:255],
        "fields": sorted({str(field) for field in fields})[:100],
        "details": str(details or "")[:300],
    }
    return LogEntry.objects.create(
        user_id=user.pk,
        content_type=ContentType.objects.get_for_model(Batch_Table),
        object_id=str(batch_id),
        object_repr=f"Batch {batch_id}",
        action_flag=CHANGE,
        change_message=json.dumps(payload),
    )



def record_raw_import(*, isolate, user, created=False, fields=()):
    """Attribute uploads even before an accession is assigned to a batch."""
    action = "raw_import_created" if created else "raw_import_updated"
    payload = {
        "type": DATA_ACTIVITY_PREFIX,
        "action": action,
        "fields": sorted({str(field) for field in fields})[:100],
    }
    return LogEntry.objects.create(
        user_id=user.pk,
        content_type=ContentType.objects.get_for_model(Referred_Data),
        object_id=str(isolate.pk),
        object_repr=f"Raw record {isolate.pk}",
        action_flag=CHANGE,
        change_message=json.dumps(payload),
    )


def record_raw_encoding(*, isolate, user, changed_fields=(), previously_encoded=False, import_source=False):
    """Attribute a Raw save to the logged-in user; preserve original encoder.

    A first-encoder claim is only made for a blank, pre-generated record
    being substantively encoded for the first time. Pre-existing/legacy
    content and previously audited records are always treated as edits.
    """
    if not isolate.Batch_id_id:
        return None
    if import_source:
        action = "raw_imported"
    else:
        from django.db import transaction
        # Locks serialize simultaneous first-encoding claims for this record.
        with transaction.atomic():
            type(isolate).objects.select_for_update().get(pk=isolate.pk)
            prior = LogEntry.objects.filter(
                content_type=ContentType.objects.get_for_model(Batch_Table),
                object_id=str(isolate.Batch_id_id),
                change_message__contains='"accession": "' + str(isolate.AccessionNo) + '"',
            )
            # If pre-existing content or an earlier attributed save exists,
            # never call this user the historical original encoder.
            action = (
                "raw_initial_encoded"
                if not previously_encoded and not prior.exists() and changed_fields
                else "raw_edited"
            )
            return record_data_activity(
                batch_id=isolate.Batch_id_id, user=user, action=action,
                accession=isolate.AccessionNo, fields=changed_fields,
            )
    return record_data_activity(
        batch_id=isolate.Batch_id_id, user=user, action=action,
        accession=isolate.AccessionNo, fields=changed_fields,
    )


def batch_data_activity(batch):
    """Return safely parsed batch-specific events; skip unrelated admin LogEntries."""
    content_type = ContentType.objects.get_for_model(Batch_Table)
    result = []
    events = LogEntry.objects.filter(
        content_type=content_type, object_id=str(batch.pk),
    ).select_related("user").order_by("action_time", "pk")
    for event in events:
        try:
            payload = json.loads(event.change_message)
        except (TypeError, ValueError):
            continue
        if not isinstance(payload, dict) or payload.get("type") != DATA_ACTIVITY_PREFIX:
            continue
        action = payload.get("action")
        if action not in ACTIVITY_LABELS:
            continue
        label, source = ACTIVITY_LABELS[action]
        parts = []
        if payload.get("accession"):
            parts.append("Accession " + str(payload["accession"]))
        if payload.get("fields"):
            parts.append("Updated fields: " + ", ".join(str(f) for f in payload["fields"][:20]))
        if payload.get("details"):
            parts.append(str(payload["details"]))
        result.append({
            "when": event.action_time,
            "label": label,
            "actor": event.user,
            "description": " — ".join(parts),
            "source": source,
        })
    # Prior Raw-after-Final corrections already had Django admin audit entries
    # before this feature. Reuse their real actor/time without backdating
    # ordinary saves or inventing historic editors.
    raw_lookup = dict(
        Referred_Data.objects.filter(Batch_id=batch)
        .values_list("pk", "AccessionNo")
    )
    raw_ids = list(raw_lookup)
    if raw_ids:
        legacy = LogEntry.objects.filter(
            content_type=ContentType.objects.get_for_model(Referred_Data),
            object_id__in=[str(pk) for pk in raw_ids],
        ).select_related("user").order_by("action_time", "pk")
        for event in legacy:
            try:
                payload = json.loads(event.change_message)
            except (TypeError, ValueError):
                continue
            if not isinstance(payload, dict):
                continue
            if payload.get("type") == DATA_ACTIVITY_PREFIX and payload.get("action") in {
                "raw_import_created", "raw_import_updated",
            }:
                fields = payload.get("fields") or []
                result.append({
                    "when": event.action_time,
                    "label": (
                        "Raw Data initially imported"
                        if payload["action"] == "raw_import_created"
                        else "Raw Data updated by import"
                    ),
                    "actor": event.user,
                    "description": "Accession " + (
                        raw_lookup.get(int(event.object_id), str(event.object_id))
                        if str(event.object_id).isdigit() else str(event.object_id)
                    ) + (
                        " — Updated fields: " + ", ".join(str(name) for name in fields[:20])
                        if isinstance(fields, list) and fields else ""
                    ),
                    "source": "Raw Data",
                })
                continue
            if payload.get("action") != "raw_edit_after_final_copy":
                continue
            if any(
                entry["source"] == "Raw Data"
                and entry["label"] in {"Raw Data saved", "Raw Data edited", "Raw Data initially encoded"}
                and entry["actor"] == event.user
                and abs((entry["when"] - event.action_time).total_seconds()) < 5
                for entry in result
            ):
                # This edit is already represented by the new batch-linked
                # audit event. Avoid duplicate entries for the same save.
                continue
            fields = payload.get("changed_fields") or []
            result.append({
                "when": event.action_time,
                "label": "Raw Data edited after Final copy",
                "actor": event.user,
                "description": "Accession " + (
                        raw_lookup.get(int(event.object_id), str(event.object_id))
                        if str(event.object_id).isdigit() else str(event.object_id)
                    ) + (
                    " — Updated fields: " + ", ".join(str(name) for name in fields[:20])
                    if isinstance(fields, list) and fields else ""
                ),
                "source": "Raw Data",
            })
    return result
