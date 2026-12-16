import io
from openpyxl import Workbook
from app.reporting.report_builder import ReportLine

XLSX_HEADER = ["label", "value", "unit", "source_table", "source_ids"]


def export_xlsx(lines: list[ReportLine]) -> bytes:
    wb = Workbook()
    sheet = wb.active
    sheet.append(XLSX_HEADER)
    for line in lines:
        sheet.append([line.label, line.value, line.unit, line.source_table,
                       ";".join(line.source_ids)])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
