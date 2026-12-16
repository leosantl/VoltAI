from decimal import Decimal
from app.reporting.report_builder import (
    ReportLine, build_executive_report_lines, build_technical_report_lines,
)


def test_every_executive_report_line_carries_its_own_source_table_and_ids():
    bill_rows = [
        {"id": "b1", "site_name": "Loja A", "total_amount": Decimal("1000.00"),
         "total_consumption": Decimal("500.000")},
    ]
    savings_rows = [
        {"id": "s1", "site_name": "Loja A", "verified_savings": Decimal("50.000")},
    ]
    lines = build_executive_report_lines(bill_rows, savings_rows)
    assert all(isinstance(line, ReportLine) for line in lines)
    assert all(line.source_ids for line in lines)  # never an empty list
    bill_line = next(l for l in lines if l.source_table == "energy_bills")
    assert bill_line.source_ids == ["b1"]
    savings_line = next(l for l in lines if l.source_table == "savings_measurements")
    assert savings_line.source_ids == ["s1"]


def test_executive_report_with_no_rows_produces_no_lines_never_a_fabricated_zero():
    lines = build_executive_report_lines([], [])
    assert lines == []


def test_technical_report_includes_anomaly_and_audit_lines_with_traceable_sources():
    anomaly_rows = [{"id": "a1", "site_name": "Loja A", "severity": "high",
                      "estimated_impact_amount": Decimal("200.00")}]
    audit_rows = [{"id": "l1", "action": "update", "entity_type": "energy_bills",
                   "entity_id": "b1"}]
    lines = build_technical_report_lines(anomaly_rows, audit_rows)
    anomaly_line = next(l for l in lines if l.source_table == "anomalies")
    assert anomaly_line.source_ids == ["a1"]
    audit_line = next(l for l in lines if l.source_table == "audit_logs")
    assert audit_line.source_ids == ["l1"]
