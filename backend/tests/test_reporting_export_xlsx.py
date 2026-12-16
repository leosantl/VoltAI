import io
from openpyxl import load_workbook
from app.reporting.report_builder import ReportLine
from app.reporting.export_xlsx import export_xlsx


def test_export_xlsx_includes_a_source_column_for_every_line():
    lines = [
        ReportLine(label="Custo -- Loja A", value="1000.00", unit="BRL",
                   source_table="energy_bills", source_ids=["b1", "b2"]),
    ]
    content = export_xlsx(lines)
    wb = load_workbook(io.BytesIO(content))
    sheet = wb.active
    header = [cell.value for cell in sheet[1]]
    assert header == ["label", "value", "unit", "source_table", "source_ids"]
    data_row = [cell.value for cell in sheet[2]]
    assert data_row == ["Custo -- Loja A", "1000.00", "BRL", "energy_bills", "b1;b2"]
