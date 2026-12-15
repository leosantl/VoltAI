from decimal import Decimal

# Thresholds documented in docs/decisions/ADR-0010-anomaly-severity-and-impact.md.

_SEVERITY_THRESHOLDS = (
    (Decimal("50"), "critical"),
    (Decimal("25"), "high"),
    (Decimal("10"), "medium"),
)


def classify_severity(deviation_pct: Decimal) -> str:
    """Deterministic severity classification from |deviation_pct| (M3-2): >=50% critical, >=25%
    high, >=10% medium, else low. Uses the absolute value so a large negative deviation (a sharp
    consumption *drop*, which can itself signal a metering fault) is classified on the same scale
    as a large positive one."""
    magnitude = abs(deviation_pct)
    for threshold, severity in _SEVERITY_THRESHOLDS:
        if magnitude >= threshold:
            return severity
    return "low"
