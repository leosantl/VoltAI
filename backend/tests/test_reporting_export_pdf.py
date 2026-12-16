from pypdf import PdfReader
import io
from app.reporting.report_builder import ReportLine
from app.reporting.export_pdf import export_pdf


def test_export_pdf_produces_a_valid_pdf_mentioning_every_line_and_its_source():
    lines = [
        ReportLine(label="Custo -- Loja A", value="1000.00", unit="BRL",
                   source_table="energy_bills", source_ids=["b1"]),
    ]
    content = export_pdf(lines, title="Relatório Executivo")
    reader = PdfReader(io.BytesIO(content))
    text = "\n".join(page.extract_text() for page in reader.pages)
    assert "Relatório Executivo" in text
    assert "Custo -- Loja A" in text
    assert "energy_bills" in text
    assert "b1" in text
