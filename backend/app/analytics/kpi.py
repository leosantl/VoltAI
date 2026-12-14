from decimal import Decimal, ROUND_HALF_UP

# Formulas documented in docs/decisions/ADR-0008-kpi-formulas.md (M1-5's literal acceptance
# criterion: "formulas documentadas em docs/decisions/ e cobertas por teste unitario").

_AREA_SCALE = Decimal("0.01")
_COST_SCALE = Decimal("0.0001")


def kwh_per_m2(total_consumption_kwh: Decimal, area_m2: Decimal) -> Decimal:
    """kWh/m2 = consumo total do periodo (kWh) / sites.area_m2. `sites.area_m2` already has a
    `CHECK (area_m2 > 0)` constraint at the database level (ck_sites_area_m2_positive), so this
    never sees a non-positive value in production; the guard below is still enforced here so the
    formula is correct in isolation, independent of any caller's own validation."""
    if area_m2 <= 0:
        raise ValueError("area_m2 must be positive")
    return (total_consumption_kwh / area_m2).quantize(_AREA_SCALE, rounding=ROUND_HALF_UP)
