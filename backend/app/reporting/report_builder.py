from dataclasses import dataclass, field


@dataclass
class ReportLine:
    """ADR-0026 / Jornada 5's own acceptance criterion: every number this report shows carries
    its own `source_table`/`source_ids`, never just a bare value -- a line with an empty
    `source_ids` can never be constructed from real rows below."""
    label: str
    value: str
    unit: str
    source_table: str
    source_ids: list[str] = field(default_factory=list)


def build_executive_report_lines(bill_rows: list[dict], savings_rows: list[dict]) -> list[ReportLine]:
    lines: list[ReportLine] = []
    for row in bill_rows:
        lines.append(ReportLine(
            label=f"Custo auditado -- {row['site_name']}", value=str(row["total_amount"]),
            unit="BRL", source_table="energy_bills", source_ids=[row["id"]]))
        lines.append(ReportLine(
            label=f"Consumo auditado -- {row['site_name']}", value=str(row["total_consumption"]),
            unit="kWh", source_table="energy_bills", source_ids=[row["id"]]))
    for row in savings_rows:
        lines.append(ReportLine(
            label=f"Economia verificada -- {row['site_name']}", value=str(row["verified_savings"]),
            unit="kWh", source_table="savings_measurements", source_ids=[row["id"]]))
    return lines


def build_technical_report_lines(anomaly_rows: list[dict], audit_rows: list[dict]) -> list[ReportLine]:
    lines: list[ReportLine] = []
    for row in anomaly_rows:
        lines.append(ReportLine(
            label=f"Anomalia {row['severity']} -- {row['site_name']}",
            value=str(row["estimated_impact_amount"]), unit="BRL",
            source_table="anomalies", source_ids=[row["id"]]))
    for row in audit_rows:
        lines.append(ReportLine(
            label=f"Auditoria: {row['action']} em {row['entity_type']}",
            value=row["entity_id"], unit="entity_id",
            source_table="audit_logs", source_ids=[row["id"]]))
    return lines
