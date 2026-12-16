import csv
import io
from app.reporting.report_builder import ReportLine

CSV_HEADER = ["label", "value", "unit", "source_table", "source_ids"]


def export_csv(lines: list[ReportLine]) -> bytes:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(CSV_HEADER)
    for line in lines:
        writer.writerow([line.label, line.value, line.unit, line.source_table,
                          ";".join(line.source_ids)])
    return buf.getvalue().encode("utf-8")
