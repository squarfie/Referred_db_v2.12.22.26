from io import BytesIO

from django.http import HttpResponse
from django.utils import timezone
from openpyxl import Workbook
from openpyxl.styles import Font

from .activity import batch_full_activity


def history_workbook(records, start, end):
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Activity History"
    headings = ("Date received", "Event date and time", "User", "Module", "Activity", "Batch reference", "Tracking number", "Details")
    sheet.append(headings)
    for cell in sheet[1]:
        cell.font = Font(bold=True)
    sheet.freeze_panes = "A2"
    for column, width in zip("ABCDEFGH", (17, 24, 22, 22, 32, 30, 24, 70)):
        sheet.column_dimensions[column].width = width

    for custody in records.iterator(chunk_size=100):
        batch = custody.batch
        receipt = batch.laboratory_accession.laboratory_receiving.receipt
        for event in batch_full_activity(batch):
            when = event["when"]
            if timezone.is_aware(when):
                when = timezone.localtime(when).replace(tzinfo=None)
            actor = event["actor"]
            sheet.append((
                receipt.date_received, when,
                (actor.get_full_name() or actor.get_username()) if actor else "Not recorded",
                event["source"], event["label"], batch.bat_Batch_Code or batch.bat_Batch_Name,
                receipt.tracking_number, event["description"],
            ))
            row = sheet[sheet.max_row]
            row[0].number_format = "yyyy-mm-dd"
            row[1].number_format = "yyyy-mm-dd hh:mm:ss"
            for cell in row[2:]:
                if isinstance(cell.value, str):
                    cell.data_type = "s"
    sheet.auto_filter.ref = sheet.dimensions
    stream = BytesIO()
    workbook.save(stream)
    response = HttpResponse(stream.getvalue(), content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    response["Content-Disposition"] = f'attachment; filename="tracking-history-{start}-{end}.xlsx"'
    return response
