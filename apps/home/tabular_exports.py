"""Additional formats for authorized tabular report exports."""
import csv
import re
from functools import wraps
from io import BytesIO
from pathlib import PurePath

from django.http import HttpResponse
from openpyxl import load_workbook


def safe_text_cell(value):
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def text_export(filename, file_format, sheets):
    response = HttpResponse(content_type=(
        "text/tab-separated-values; charset=utf-8" if file_format == "tsv" else "text/csv; charset=utf-8"
    ))
    response.write("\ufeff")
    writer = csv.writer(response, delimiter="\t" if file_format == "tsv" else ",")
    for title, rows in sheets:
        if len(sheets) > 1:
            writer.writerow([safe_text_cell(title)])
        for row in rows:
            writer.writerow([safe_text_cell(value) for value in row])
        if len(sheets) > 1:
            writer.writerow([])
    response["Content-Disposition"] = f'attachment; filename="{filename}.{file_format}"'
    return response


def with_table_formats(view):
    """Keep the existing authorized workbook export as the source of report data."""
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        response = view(request, *args, **kwargs)
        file_format = request.GET.get("export_format")
        if file_format not in {"csv", "tsv"} or response.status_code != 200:
            return response
        if "spreadsheetml.sheet" not in response.get("Content-Type", ""):
            return response
        data = b"".join(response.streaming_content) if response.streaming else response.content
        workbook = load_workbook(BytesIO(data), read_only=True, data_only=True)
        disposition = response.get("Content-Disposition", "")
        match = re.search(r'filename="?([^";]+)', disposition)
        filename = PurePath(match.group(1)).stem if match else "report"
        try:
            sheets = [(sheet.title, sheet.values) for sheet in workbook.worksheets]
            return text_export(filename, file_format, sheets)
        finally:
            workbook.close()
            response.close()
    return wrapped
