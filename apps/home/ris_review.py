"""Evidence records for reviewing missing historical calculated interpretations."""
import hashlib
import json
import csv
from contextlib import contextmanager
from pathlib import Path


FIELDS = (
    "database", "model", "entry_id", "accession", "side", "method",
    "antibiotic", "organism", "specimen_year", "measurement", "operand",
    "encoded", "stored", "proposed", "status", "comparison", "evidence",
    "breakpoint_id", "breakpoint_organism", "breakpoint_year", "guideline",
    "R", "I", "S", "SDD", "fingerprint", "approved",
)


def string(value):
    return "" if value is None else str(value)


def review_row(entry, parent, *, database, model, side, method, value_field,
               result_field, status, proposed, bp=None):
    """Return a reproducible review record without saving anything."""
    retest = side == "retest"
    final = model == "Final_AntibioticEntry"
    prefix = "f_" if final else ""
    legacy_prefix = "ab_Ret_" if retest else "ab_"
    encoded = string(getattr(entry, result_field.replace("_RIS", "_enRIS")))
    encoded_normalized = encoded.strip().upper()
    row = {
        "database": database, "model": model, "entry_id": entry.pk,
        "accession": getattr(entry, "ab_AccessionNo", ""),
        "side": side, "method": method,
        "antibiotic": getattr(entry, "ab_Retest_Abx_code" if retest else "ab_Abx_code", ""),
        "organism": getattr(parent, prefix + ("ars_OrgCode" if retest else "Site_Org"), ""),
        "specimen_year": getattr(getattr(parent, prefix + "Spec_Date", None), "year", ""),
        "measurement": getattr(entry, value_field),
        "operand": "" if method == "disk" else getattr(
            entry, "ab_Retest_MIC_operand" if retest else "ab_MIC_operand", ""),
        "encoded": encoded, "stored": getattr(entry, result_field),
        "proposed": proposed, "status": status,
        "comparison": ("encoded_missing" if not encoded_normalized else
                       "encoded_agrees" if encoded_normalized == proposed else "encoded_differs"),
    }
    key = side + "_" + method
    snapshots = getattr(entry, "breakpoint_snapshots", {}) or {}
    attached_bp = getattr(entry, key + "_breakpoint", None)
    if status == "catalog_proposed":
        row["evidence"] = "current_catalog"
        source = bp
    elif key in snapshots:
        snapshot = snapshots[key] or {}
        row.update(evidence="saved_snapshot", breakpoint_id=getattr(attached_bp, "pk", ""),
                   breakpoint_organism=snapshot.get("organism"),
                   breakpoint_year=snapshot.get("year"), guideline=snapshot.get("guideline"))
        row.update({letter: snapshot.get(letter) for letter in ("R", "I", "S", "SDD")})
        source = None
    elif attached_bp is not None:
        row["evidence"] = "saved_explicit_reference"
        source = attached_bp
    else:
        row["evidence"] = "saved_legacy_thresholds"
        row.update({letter: getattr(entry, legacy_prefix + letter + "_breakpoint", "")
                    for letter in ("R", "I", "S", "SDD")})
        source = None
    if source is not None:
        row.update(breakpoint_id=source.pk, breakpoint_organism=source.Org,
                   breakpoint_year=source.Year, guideline=source.Guidelines)
        row.update({letter: getattr(source, letter + "_val") for letter in ("R", "I", "S", "SDD")})
    values = {name: string(row.get(name)) for name in FIELDS if name not in ("fingerprint", "approved")}
    values["fingerprint"] = hashlib.sha256(
        json.dumps(values, sort_keys=True, ensure_ascii=False).encode("utf-8")
    ).hexdigest()
    values["approved"] = ""
    return values


def csv_safe(row):
    """Keep user-encoded text from becoming a spreadsheet formula."""
    return {key: ("'" + value if value.lstrip().startswith(("=", "+", "-", "@")) else value)
            for key, value in row.items()}


def eligible_saved_review(row):
    """Initial recovery is limited to individually approved saved-evidence rows."""
    return (
        row.get("approved", "").strip().upper() == "YES"
        and row.get("status") == "saved_metadata"
        and row.get("comparison") == "encoded_agrees"
        and row.get("proposed") in ("R", "I", "S", "SDD")
    )


@contextmanager
def review_csv_writer(path):
    """Create a new review file, removing it if the export fails."""
    target = Path(path)
    with target.open("x", newline="", encoding="utf-8-sig") as stream:
        try:
            writer = csv.DictWriter(stream, fieldnames=FIELDS)
            writer.writeheader()
            yield writer
        except BaseException:
            stream.close()
            target.unlink()
            raise
