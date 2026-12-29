"""One physical address per box/position, shared by validation and the box map."""
from collections import defaultdict
from hashlib import sha256
import re

from django.db import connection
from .models import LaboratoryBiobank


def normalized(value):
    return " ".join(str(value or "").split()).upper()


def position_code(value):
    text = normalized(value)
    numeric = re.fullmatch(r"(?:(?:VIAL|POSITION)\s*)?(\d+)", text)
    return str(int(numeric[1])) if numeric else text


def addresses(bank):
    sections = (
        ("lyo", "Lyophilized", bank.lyo_location, bank.refrigerator_number, bank.lyo_box_name, bank.lyo_box_number, bank.lyo_position),
        ("supplementary", "Supplementary", bank.supplementary_location, bank.freezer_number, bank.supplementary_box_name, bank.supplementary_box_number, bank.supplementary_position),
        ("other", "Other storage", bank.storage_location, "", bank.storage_box, "", bank.box_position),
    )
    for section, label, location, device, name, number, position in sections:
        name, number = normalized(name), normalized(number)
        position = position_code(position)
        if not (name or number) or not position:
            continue
        # Treat "ECO Box 1" and box name ECO / box number 1 consistently.
        match = re.fullmatch(r"(.+?)\s+BOX\s+(\d+)", name)
        if match and (not number or position_code(number) == str(int(match[2]))):
            name, number = match[1], str(int(match[2]))
        if number.isdecimal():
            number = str(int(number))
        box_key = (section, normalized(location), normalized(device), name, number)
        yield {
            "box_key": box_key, "key": (*box_key, position), "position": position,
            "section": label, "location": location, "device": device,
            "box": " · ".join(part for part in (name, f"Box {number}" if number else "") if part),
        }


def lock_storage():
    # Serialize storage writes across accession ranges, including previously
    # empty positions. Row locks alone cannot protect a slot that has no row.
    if connection.vendor == "postgresql":
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(%s)", [78521043])


def validate_storage(bank, *, allow_shared=False, note=""):
    from .workflow import WorkflowError
    proposed = {address["key"] for address in addresses(bank)}
    conflicts = set()
    for other in LaboratoryBiobank.objects.exclude(isolate_id=bank.isolate_id).select_related("isolate").iterator():
        for address in addresses(other):
            if address["key"] in proposed:
                conflicts.add(other.isolate.accession_number)
    if conflicts and not (allow_shared and note.strip()):
        raise WorkflowError("Storage position already used by " + ", ".join(sorted(conflicts)) +
                            ". Choose another position, or confirm shared storage with a note.")
    return bool(conflicts)


def box_maps():
    from apps.home.models import Organism_List

    organism_names = {}
    for code, name in Organism_List.objects.order_by("pk").values_list("Whonet_Org_Code", "Organism"):
        organism_names.setdefault(normalized(code), (name or "").strip())
    boxes = {}
    for bank in LaboratoryBiobank.objects.select_related("isolate").order_by("isolate__accession_number"):
        for address in addresses(bank):
            key = address["box_key"]
            if key not in boxes:
                boxes[key] = {**address, "id": sha256(repr(key).encode()).hexdigest()[:20], "slots": defaultdict(list), "count": 0}
            box = boxes[key]
            box["count"] += 1
            code = bank.whonet_code or bank.isolate.approved_organism_code
            box["slots"][address["position"]].append({
                "isolate": bank.isolate, "organism": code,
                "organism_name": organism_names.get(normalized(code), ""),
                "date": bank.date_lyophilized,
            })
    return sorted(boxes.values(), key=lambda box: box["box_key"])


def map_positions(box):
    """Reference uses nine columns and 81 numbered vials; retain named slots too."""
    numeric = [int(key) for key in box["slots"] if key.isdecimal() and 1 <= int(key) <= 900]
    coordinates = [re.fullmatch(r"([A-Z])([1-9]\d?)", key) for key in box['slots']]
    coordinates = [match for match in coordinates if match and int(match[2]) <= 24]
    box['columns'] = 9
    if numeric:
        capacity = max(81, ((max(numeric) + 8) // 9) * 9)
        keys = [str(i) for i in range(1, capacity + 1)]
    elif coordinates:
        box['columns'] = max(int(match[2]) for match in coordinates)
        last_row = max(ord(match[1]) for match in coordinates)
        keys = [chr(row) + str(column) for row in range(ord('A'), last_row + 1)
                for column in range(1, box['columns'] + 1)]
    else:
        keys = []
    keys += sorted(set(box["slots"]) - set(keys))
    return [{"position": key, "label": 'Vial' if key.isdecimal() else 'Position',
             "records": box["slots"].get(key, []), "duplicate": len(box["slots"].get(key, [])) > 1} for key in keys]
