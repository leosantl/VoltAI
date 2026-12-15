from decimal import Decimal
import pytest
from app.analytics.adjustment_factors import (
    apply_adjustment_factors, ADJUSTED_LABEL, NOT_ADJUSTED_LABEL,
)


def test_apply_adjustment_factors_is_not_adjusted_when_absent():
    result = apply_adjustment_factors(Decimal("3000.000"), None)
    assert result.adjusted_baseline_consumption is None
    assert result.label == NOT_ADJUSTED_LABEL


def test_apply_adjustment_factors_is_not_adjusted_when_an_empty_dict():
    result = apply_adjustment_factors(Decimal("3000.000"), {})
    assert result.adjusted_baseline_consumption is None
    assert result.label == NOT_ADJUSTED_LABEL


def test_apply_adjustment_factors_applies_a_single_positive_factor():
    result = apply_adjustment_factors(Decimal("3000.000"), {
        "source": "INMET normal climatológica 1991-2020, ajuste aplicado manualmente pelo gestor",
        "factors": {"clima_pct": "5.00"},
    })
    # 3000 * (1 + 5/100) = 3150.000
    assert result.adjusted_baseline_consumption == Decimal("3150.000")
    assert result.label == ADJUSTED_LABEL


def test_apply_adjustment_factors_sums_multiple_factors_including_a_negative_one():
    result = apply_adjustment_factors(Decimal("3000.000"), {
        "source": "Ajuste de clima e produção documentado pelo auditor",
        "factors": {"clima_pct": "-3.00", "producao_pct": "2.00"},
    })
    # total = -1.00; 3000 * 0.99 = 2970.000
    assert result.adjusted_baseline_consumption == Decimal("2970.000")
    assert result.label == ADJUSTED_LABEL


def test_apply_adjustment_factors_rejects_factors_without_a_documented_source():
    with pytest.raises(ValueError, match="source"):
        apply_adjustment_factors(Decimal("3000.000"), {"factors": {"clima_pct": "5.00"}})


def test_apply_adjustment_factors_rejects_a_blank_source():
    with pytest.raises(ValueError, match="source"):
        apply_adjustment_factors(Decimal("3000.000"), {"source": "   ", "factors": {"clima_pct": "5.00"}})


def test_apply_adjustment_factors_rejects_an_unknown_factor_key():
    with pytest.raises(ValueError, match="unknown"):
        apply_adjustment_factors(Decimal("3000.000"), {
            "source": "Teste", "factors": {"umidade_pct": "5.00"},
        })


def test_apply_adjustment_factors_rejects_a_source_with_no_factors():
    with pytest.raises(ValueError, match="factors"):
        apply_adjustment_factors(Decimal("3000.000"), {"source": "Teste", "factors": {}})
