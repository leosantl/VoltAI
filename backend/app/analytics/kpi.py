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


def occupant_count_from_profile(occupancy_profile: dict | None) -> int | None:
    """Number of occupants = sites.occupancy_profile['occupant_count'] when present and a
    positive integer; None (not zero, not assumed) when the site has no occupancy_profile or no
    usable occupant_count — the explicit "nao disponivel" case, distinct from a genuinely
    zero-occupant site."""
    if not occupancy_profile:
        return None
    count = occupancy_profile.get("occupant_count")
    if not isinstance(count, int) or isinstance(count, bool) or count <= 0:
        return None
    return count


def kwh_per_occupant(total_consumption_kwh: Decimal, occupancy_profile: dict | None) -> Decimal | None:
    """kWh/ocupante = consumo total do periodo (kWh) / nro de ocupantes extraido de
    sites.occupancy_profile. Returns None (never a guessed or zero value) when the occupant
    count is not available for this site."""
    occupants = occupant_count_from_profile(occupancy_profile)
    if occupants is None:
        return None
    return (total_consumption_kwh / occupants).quantize(_AREA_SCALE, rounding=ROUND_HALF_UP)


def cost_per_kwh(total_cost_amount: Decimal, total_consumption_kwh: Decimal) -> Decimal | None:
    """Custo por kWh = valor total do periodo (R$) / consumo total do periodo (kWh) — the "analise
    de custo por site" indicator M1-5 asks for. Returns None for zero consumption rather than
    raising or returning an infinite/garbage value."""
    if total_consumption_kwh == 0:
        return None
    return (total_cost_amount / total_consumption_kwh).quantize(_COST_SCALE, rounding=ROUND_HALF_UP)
