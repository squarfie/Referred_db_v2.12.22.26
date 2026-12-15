"""Batch-linked Raw/Final data audit events for the Receiving tracking timeline.

Use Django's existing LogEntry table so existing installations need no migration.
These records describe successful operations; they never store patient identifiers,
AST values, or other sensitive old/new values in free-form messages.
"""
import json

from django.contrib.admin.models import CHANGE, LogEntry
from django.contrib.contenttypes.models import ContentType

from apps.home.models import Batch_Table


DATA_ACTIVITY_PREFIX = "referred_data_activity"
ACTIVITY_LABELS = {
    "raw_saved": ("Raw Data saved", "Raw Data"),
    "final_saved": ("Final Data edited", "Final Data"),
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
    return result
