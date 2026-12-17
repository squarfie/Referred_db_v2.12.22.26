import json
import re

from reportlab.lib.utils import simpleSplit
from reportlab.pdfbase.pdfmetrics import stringWidth

from django.utils.html import format_html, format_html_join


TABLE_MARKER = "[[recommendation-table]]\n"


def split_recommendation(value):
    text, marker, payload = (value or "").replace("\r\n", "\n").rpartition(TABLE_MARKER)
    if marker and (not text or text.endswith("\n\n")):
        try:
            rows = json.loads(payload)
        except ValueError:
            pass
        else:
            if (
                isinstance(rows, list)
                and 2 <= len(rows) <= 20
                and isinstance(rows[0], list)
                and 1 <= len(rows[0]) <= 8
                and all(
                    isinstance(row, list)
                    and len(row) == len(rows[0])
                    and all(isinstance(cell, str) for cell in row)
                    for row in rows
                )
            ):
                return text.removesuffix("\n\n"), rows
    return value, []


def recommendation_item_count(value):
    text, rows = split_recommendation(value)
    text = re.sub(r"<br\s*/?>", "\n", text or "", flags=re.IGNORECASE)
    lines = re.split(r"[\r\n]+|(?=\b\d+[.)]\s+)", text)
    return sum(bool(line.strip()) for line in lines) + max(0, len(rows) - 1)


def pdf_page_needs_compact(values):
    return any(pdf_recommendation_row_count(value) > 3 for value in values)


def pdf_recommendation_row_count(value):
    text, rows = split_recommendation(value)
    text = re.sub(r"<br\s*/?>", "\n", text or "", flags=re.IGNORECASE)
    lines = re.split(r"[\r\n]+|(?=\b\d+[.)]\s+)", text)
    # All three report templates use a 979.6pt frame and 7pt Helvetica.
    # Reserve a small margin for cell padding and renderer differences.
    width = 970
    estimated_lines = 0
    for line in lines:
        line = line.strip()
        if not line:
            continue
        font = "Courier" if re.match(r"^(?:SAU|SHL|DNase|PB)\b", line) else "Helvetica"
        wrapped = simpleSplit(line, font, 7, width)
        estimated_lines += sum(
            max(1, int(-(-stringWidth(part, font, 7) // width)))
            for part in wrapped
        )
    return estimated_lines + len(rows)


def pdf_has_long_recommendation(value):
    return pdf_recommendation_row_count(value) > 3


def render_recommendation_table(rows):
    widths = [
        max(42, min(135, max(len(cell) for cell in column) * 5 + 18))
        for column in zip(*rows)
    ]
    scale = min(1, 390 / sum(widths))
    widths = [round(width * scale) for width in widths]
    # xhtml2pdf uses explicit cell widths to size nested tables.
    cell_style = (
        "border:0;"
        "padding:0.25pt 0.5pt!important;text-align:center;vertical-align:middle;font:6pt/1.2 Helvetica,Arial,sans-serif;"
        "font-size:6pt!important;line-height:7.5pt!important;overflow-wrap:anywhere;"
        "-pdf-keep-in-frame-mode:overflow;"
    )
    headers = format_html_join(
        "", '<th scope="col" width="{}pt" style="' + cell_style + 'background:#eef5f8">{}</th>',
        zip(widths, rows[0]),
    )
    body = format_html_join(
        "", '<tr style="height:auto!important">{}</tr>',
        (
            (format_html_join("", '<td width="{}pt" style="' + cell_style + '">{}</td>', zip(widths, row)),)
            for row in rows[1:]
        ),
    )
    return format_html(
        '<table aria-label="Recommendation table" align="left" width="{}pt" '
        'style="width:{}pt!important;max-width:100%;table-layout:auto;border-collapse:collapse;'
        'margin:2pt 0;float:none;white-space:normal"><thead><tr style="height:auto!important">{}</tr></thead><tbody>{}</tbody></table>',
        sum(widths), sum(widths), headers, body,
    )


def chunk_recommendation_report(isolates, max_per_page=2):
    records = list(isolates)
    return [records[index:index + max_per_page] for index in range(0, len(records), max_per_page)]
