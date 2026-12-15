# backend/app/analytics/anomaly_explanation.py
from datetime import date
from decimal import Decimal

# M3-4: deterministic, template-only explanation from already-calculated fields — never a
# free-form LLM output (architecture.md section 7). See ADR-0011: a real LLM "fluency layer" is
# explicitly unimplemented in this phase, not merely disabled behind a flag.

_TYPE_LABELS = {
    "spike": "Pico de consumo",
    "night_consumption": "Consumo noturno fora do padrao",
    "drift": "Mudanca brusca e sustentada de consumo",
    "cross_site_deviation": "Desvio de consumo entre unidades comparaveis",
}


def explain_anomaly(
    anomaly_type: str, severity: str, period_start: date, period_end: date,
    deviation_pct: Decimal, estimated_impact_amount: Decimal | None,
) -> str:
    """Builds the deterministic sentence from fields the detection/severity/impact pipeline has
    already computed — nothing here derives a new number, it only formats existing ones. The
    period is always rendered as the explicit `period_start`/`period_end` range so the sentence
    stays auditable against the stored row without re-deriving anything."""
    label = _TYPE_LABELS.get(anomaly_type, anomaly_type)
    direction = "acima" if deviation_pct >= 0 else "abaixo"
    period = (
        period_start.isoformat() if period_start == period_end
        else f"{period_start.isoformat()} a {period_end.isoformat()}"
    )
    sentence = (
        f"{label} identificado em {period}: {abs(deviation_pct)}% {direction} do padrao "
        f"esperado (severidade {severity})."
    )
    if estimated_impact_amount is not None:
        sentence += f" Impacto financeiro estimado: R$ {estimated_impact_amount}."
    else:
        sentence += (
            " Impacto financeiro não pôde ser estimado (nenhuma tarifa vigente cadastrada "
            "para este site)."
        )
    return sentence
