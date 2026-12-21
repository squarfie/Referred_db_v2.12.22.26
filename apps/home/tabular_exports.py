"""Additional formats for authorized tabular report exports."""
import csv
import re
from functools import wraps
from io import BytesIO
from pathlib import PurePath
from xml.etree import ElementTree as ET
from zipfile import ZipFile, ZIP_DEFLATED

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


W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
ET.register_namespace("w", W)


def word_element(parent, name, **attrs):
    return ET.SubElement(parent, f"{{{W}}}{name}", {f"{{{W}}}{key}": str(value) for key, value in attrs.items()})


def word_paragraph(parent, value, bold=False):
    paragraph = word_element(parent, "p")
    run = word_element(paragraph, "r")
    properties = word_element(run, "rPr")
    word_element(properties, "sz", val=18)
    if bold:
        word_element(properties, "b")
    text = word_element(run, "t")
    text.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
    text.text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", "" if value is None else str(value))


def word_table(body, rows, columns):
    table = word_element(body, "tbl")
    properties = word_element(table, "tblPr")
    borders = word_element(properties, "tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        word_element(borders, edge, val="single", sz=4, color="B8CDD8")
    grid = word_element(table, "tblGrid")
    width = 13800 // len(columns)
    for _ in columns:
        word_element(grid, "gridCol", w=width)
    for row_index, values in enumerate(rows):
        row = word_element(table, "tr")
        if row_index == 0:
            word_element(word_element(row, "trPr"), "tblHeader")
        for index in columns:
            cell = word_element(row, "tc")
            if row_index == 0:
                word_element(word_element(cell, "tcPr"), "shd", fill="DCEFF4")
            word_paragraph(cell, values[index] if index < len(values) else "", bold=row_index == 0)


def word_export(filename, sheets):
    document = ET.Element(f"{{{W}}}document")
    body = word_element(document, "body")
    word_paragraph(body, filename.replace("-", " ").replace("_", " ").title(), bold=True)
    for title, values in sheets:
        rows = list(values)
        if not rows:
            continue
        word_paragraph(body, title, bold=True)
        column_count = max(len(row) for row in rows)
        if not column_count:
            continue
        # Wide tables are divided into readable panels with the first column repeated.
        for start in range(1, column_count, 7) if column_count > 8 else [0]:
            columns = [0, *range(start, min(start + 7, column_count))] if column_count > 8 else list(range(column_count))
            word_table(body, rows, columns)
            word_paragraph(body, "")
    section = word_element(body, "sectPr")
    word_element(section, "pgSz", w=15840, h=12240, orient="landscape")
    word_element(section, "pgMar", top=900, bottom=900, left=900, right=900)
    buffer = BytesIO()
    with ZipFile(buffer, "w", ZIP_DEFLATED) as package:
        package.writestr("[Content_Types].xml", '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')
        package.writestr("_rels/.rels", '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>')
        package.writestr("word/document.xml", ET.tostring(document, encoding="utf-8", xml_declaration=True))
    response = HttpResponse(buffer.getvalue(), content_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document")
    response["Content-Disposition"] = f'attachment; filename="{filename}.docx"'
    return response


def with_table_formats(view):
    """Keep the existing authorized workbook export as the source of report data."""
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        response = view(request, *args, **kwargs)
        file_format = request.GET.get("export_format")
        if file_format not in {"csv", "tsv", "docx"} or response.status_code != 200:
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
            return word_export(filename, sheets) if file_format == "docx" else text_export(filename, file_format, sheets)
        finally:
            workbook.close()
            response.close()
    return wrapped
