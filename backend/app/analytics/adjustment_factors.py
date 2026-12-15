from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP

# M6-2: adjustment is OPTIONAL and EXPLICIT (ADR-0018). Absence is labeled literally "não
# ajustado" -- NEVER assumed neutral by copying baseline_consumption over unchanged, which would
# silently imply "0% adjustment" without anyone having actually decided that. V1 has no external
# climate-data source (architecture.md section 11 item 3) -- every factor here is a manual,
# per-measurement input with a mandatory documented free-text source.

NOT_ADJUSTED_LABEL = "não ajustado"
ADJUSTED_LABEL = "ajustado"

# The only recognized adjustment dimensions for V1 (clima/produção/ocupação, per M6-2's own
# wording), each a signed percentage-point value. Any other key is rejected rather than silently
# ignored -- a typo'd key must never be allowed to look like it was applied when it was not.
RECOGNIZED_FACTOR_KEYS = ("clima_pct", "producao_pct", "ocupacao_pct")


@dataclass
class AdjustmentResult:
    adjusted_baseline_consumption: Decimal | None  # None means "não ajustado" -- never 0% implied
    label: str


def apply_adjustment_factors(
    baseline_consumption: Decimal, adjustment_factors: dict | None,
) -> AdjustmentResult:
    """`adjustment_factors` is the raw jsonb this phase stores on `savings_measurements`, shaped
    `{"source": "<free text>", "factors": {"clima_pct": "...", ...}}`. `None` or `{}` (no factors
    key, or an empty factors dict) means the caller did not provide an adjustment at all -- the
    only two shapes this function treats as "não ajustado." Any other shape must be a *complete*,
    valid adjustment (documented source + at least one recognized factor) or this raises
    ValueError; there is no partial/best-effort adjustment.

    DEVIATION FROM THE PLAN'S LITERAL PSEUDOCODE: the plan's own short-circuit was
    `not adjustment_factors or not adjustment_factors.get("factors")`, which -- because an empty
    `factors` dict is itself falsy -- would silently return "não ajustado" for
    `{"source": "Teste", "factors": {}}` instead of raising. The plan's own test for that exact
    shape (`test_apply_adjustment_factors_rejects_a_source_with_no_factors`) expects a ValueError,
    so the pseudocode's guard is a genuine bug: only a completely empty/absent
    `adjustment_factors` (`None` or `{}`) is "não ajustado"; any dict that carries a `source` or a
    `factors` key at all must pass full validation instead of short-circuiting."""
    if not adjustment_factors:
        return AdjustmentResult(adjusted_baseline_consumption=None, label=NOT_ADJUSTED_LABEL)

    source = adjustment_factors.get("source", "")
    if not isinstance(source, str) or not source.strip():
        raise ValueError(
            "adjustment_factors.source must be a non-blank documented free-text source "
            "when any factor is provided (M6-2: fonte documentada)")

    factors = adjustment_factors.get("factors")
    if not factors:
        raise ValueError("adjustment_factors.factors must have at least one factor when provided")
    unknown = set(factors) - set(RECOGNIZED_FACTOR_KEYS)
    if unknown:
        raise ValueError(f"unknown adjustment factor key(s): {sorted(unknown)}")

    total_pct = sum(Decimal(str(v)) for v in factors.values())
    adjusted = (baseline_consumption * (1 + total_pct / Decimal("100"))).quantize(
        Decimal("0.001"), rounding=ROUND_HALF_UP)
    return AdjustmentResult(adjusted_baseline_consumption=adjusted, label=ADJUSTED_LABEL)
