import csv
import io
from app.reporting.report_builder import ReportLine
from app.reporting.export_csv import export_csv


def test_export_csv_includes_a_source_column_for_every_line():
    lines = [
        ReportLine(label="Custo -- Loja A", value="1000.00", unit="BRL",
                   source_table="energy_bills", source_ids=["b1"]),
    ]
    content = export_csv(lines)
    rows = list(csv.reader(io.StringIO(content.decode("utf-8"))))
    assert rows[0] == ["label", "value", "unit", "source_table", "source_ids"]
    assert rows[1] == ["Custo -- Loja A", "1000.00", "BRL", "energy_bills", "b1"]


def test_export_csv_of_an_empty_report_still_has_a_header_row():
    content = export_csv([])
    rows = list(csv.reader(io.StringIO(content.decode("utf-8"))))
    assert rows == [["label", "value", "unit", "source_table", "source_ids"]]
