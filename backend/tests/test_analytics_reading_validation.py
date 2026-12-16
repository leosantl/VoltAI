from decimal import Decimal
from app.analytics.reading_validation import validate_reading_quality, PLAUSIBLE_RANGES


def test_validate_reading_quality_is_good_within_range():
    assert validate_reading_quality(Decimal("1500.000"), "kWh") == "good"


def test_validate_reading_quality_is_good_at_the_lower_boundary():
    assert validate_reading_quality(Decimal("0"), "kWh") == "good"


def test_validate_reading_quality_is_good_at_the_upper_boundary():
    high = PLAUSIBLE_RANGES["kWh"][1]
    assert validate_reading_quality(high, "kWh") == "good"


def test_validate_reading_quality_is_suspect_above_the_range_never_discarded():
    high = PLAUSIBLE_RANGES["kWh"][1]
    assert validate_reading_quality(high + Decimal("0.001"), "kWh") == "suspect"


def test_validate_reading_quality_is_suspect_for_a_negative_value():
    assert validate_reading_quality(Decimal("-1.000"), "kWh") == "suspect"


def test_validate_reading_quality_is_suspect_for_an_unrecognized_unit():
    # Conservative default -- never silently assumed in-range for a unit this function
    # does not know how to judge.
    assert validate_reading_quality(Decimal("10.000"), "lux") == "suspect"


def test_validate_reading_quality_ranges_cover_every_meter_unit():
    assert set(PLAUSIBLE_RANGES) == {"kWh", "kW", "m3"}
