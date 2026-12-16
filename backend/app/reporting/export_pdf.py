import io
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas
from app.reporting.report_builder import ReportLine


def export_pdf(lines: list[ReportLine], title: str) -> bytes:
    buf = io.BytesIO()
    pdf = canvas.Canvas(buf, pagesize=A4)
    width, height = A4
    y = height - 50
    pdf.setFont("Helvetica-Bold", 14)
    pdf.drawString(40, y, title)
    y -= 30
    pdf.setFont("Helvetica", 9)
    for line in lines:
        if y < 50:
            pdf.showPage()
            pdf.setFont("Helvetica", 9)
            y = height - 50
        text = (f"{line.label}: {line.value} {line.unit} "
                f"[{line.source_table}:{';'.join(line.source_ids)}]")
        pdf.drawString(40, y, text)
        y -= 16
    pdf.save()
    return buf.getvalue()
