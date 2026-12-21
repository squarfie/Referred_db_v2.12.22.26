import csv
from io import BytesIO

from django.http import Http404, HttpResponse
from openpyxl import Workbook
from itertools import chain
from apps.home.tabular_exports import text_export, word_export


def safe_cell(value):
    # Prevent spreadsheet formula execution from user-supplied text.
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def export_table(filename, file_format, headers, rows):
    if file_format in {"tsv", "docx"}:
        sheets = [("Report", chain([headers], rows))]
        return word_export(filename, sheets) if file_format == "docx" else text_export(filename, file_format, sheets)
    if file_format == "csv":
        response = HttpResponse(content_type="text/csv; charset=utf-8")
        response.write("\ufeff")
        writer = csv.writer(response)
        writer.writerow(headers)
        for row in rows:
            writer.writerow([safe_cell(value) for value in row])
    elif file_format == "xlsx":
        workbook = Workbook(write_only=True)
        sheet = workbook.create_sheet("Report")
        sheet.freeze_panes = "A2"
        sheet.append(list(headers))
        for row in rows:
            sheet.append([safe_cell(value) for value in row])
        stream = BytesIO()
        workbook.save(stream)
        response = HttpResponse(stream.getvalue(), content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    else:
        raise Http404("Unknown export format")
    response["Content-Disposition"] = f'attachment; filename="{filename}.{file_format}"'
    return response
