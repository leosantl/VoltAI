from decimal import Decimal

# M8-1's own acceptance criterion: a reading outside its unit's physically plausible range is
# marked quality='suspect', NEVER discarded silently (architecture.md section 8: "leitura fora de
# faixa física plausível é marcada quality = 'suspect', não descartada silenciosamente"). Pure,
# DB-free, no ML -- fixed, documented, revisable ranges per unit (ADR-0010's "round number"
# philosophy), not a statistically fitted model.

READING_VALIDATION_METHODOLOGY_VERSION = "reading_validation.v1"

# (low, high) inclusive, per meters.unit (ck_meters_unit: 'kWh','kW','m3'). Generous,
# order-of-magnitude bounds for a single interval reading from a commercial/industrial site meter.
PLAUSIBLE_RANGES: dict[str, tuple[Decimal, Decimal]] = {
    "kWh": (Decimal("0"), Decimal("100000")),
    "kW": (Decimal("0"), Decimal("20000")),
    "m3": (Decimal("0"), Decimal("50000")),
}


def validate_reading_quality(value: Decimal, unit: str) -> str:
    """Returns 'good' or 'suspect' -- never raises, never drops the reading. An unrecognized unit
    is itself treated conservatively as 'suspect' (never silently assumed in-range)."""
    bounds = PLAUSIBLE_RANGES.get(unit)
    if bounds is None:
        return "suspect"
    low, high = bounds
    return "good" if low <= value <= high else "suspect"
