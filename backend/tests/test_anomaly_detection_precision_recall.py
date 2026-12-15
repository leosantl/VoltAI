from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from app.analytics.anomaly_detection import (
    ReadingPoint, SiteConsumptionSummary, detect_spikes, detect_night_consumption, detect_drift,
    detect_cross_site_deviation,
)


def _pt(id_, day, hour, value):
    return ReadingPoint(id=id_, ts=datetime(day.year, day.month, day.day, hour,
                                             tzinfo=timezone.utc), value=Decimal(value))


def _precision_recall(flagged: set, labeled_positive: set) -> tuple[Decimal, Decimal]:
    true_positives = flagged & labeled_positive
    precision = (Decimal(len(true_positives)) / Decimal(len(flagged))) if flagged else Decimal("1")
    recall = Decimal(len(true_positives)) / Decimal(len(labeled_positive))
    return precision, recall


def test_detect_spikes_precision_and_recall_on_a_labeled_synthetic_month():
    labeled_positive = {date(2026, 1, 15)}
    readings = [
        _pt(f"r{i}", date(2026, 1, 1) + timedelta(days=i), 12,
            "250" if (date(2026, 1, 1) + timedelta(days=i)) in labeled_positive else "100")
        for i in range(20)
    ]
    flagged = {c.period_start for c in detect_spikes("s1", "m1", readings)}
    precision, recall = _precision_recall(flagged, labeled_positive)
    assert precision == Decimal("1"), f"false positives: {flagged - labeled_positive}"
    assert recall == Decimal("1"), f"missed: {labeled_positive - flagged}"


def test_detect_night_consumption_precision_and_recall_on_a_labeled_synthetic_month():
    labeled_positive = {date(2026, 1, 15)}
    readings = []
    for i in range(20):
        day = date(2026, 1, 1) + timedelta(days=i)
        readings.append(_pt(f"r{i}-day", day, 12, "50"))
        readings.append(_pt(f"r{i}-night", day, 2, "80" if day in labeled_positive else "20"))
    flagged = {c.period_start for c in detect_night_consumption("s1", "m1", readings)}
    precision, recall = _precision_recall(flagged, labeled_positive)
    assert precision == Decimal("1"), f"false positives: {flagged - labeled_positive}"
    assert recall == Decimal("1"), f"missed: {labeled_positive - flagged}"


def test_detect_drift_precision_and_recall_on_a_labeled_synthetic_level_shift():
    readings = [
        _pt(f"r{i}", date(2026, 1, 1) + timedelta(days=i), 12, "140" if i >= 7 else "100")
        for i in range(14)
    ]
    candidates = detect_drift("s1", "m1", readings)
    assert len(candidates) == 1
    assert candidates[0].period_start == date(2026, 1, 8)  # exactly the labeled shift start
    no_shift_readings = [
        _pt(f"r{i}", date(2026, 1, 1) + timedelta(days=i), 12, "100") for i in range(14)
    ]
    assert detect_drift("s1", "m1", no_shift_readings) == []  # zero false positives on flat data


def test_detect_cross_site_deviation_precision_and_recall_on_a_labeled_peer_group():
    sites = [
        SiteConsumptionSummary(site_id="outlier", site_type="store", area_m2=Decimal("100"),
                                total_consumption_kwh=Decimal("600"), data_source_ids=["b1"]),
        SiteConsumptionSummary(site_id="normal-1", site_type="store", area_m2=Decimal("100"),
                                total_consumption_kwh=Decimal("100"), data_source_ids=["b2"]),
        SiteConsumptionSummary(site_id="normal-2", site_type="store", area_m2=Decimal("100"),
                                total_consumption_kwh=Decimal("110"), data_source_ids=["b3"]),
    ]
    flagged = {c.site_id for c in detect_cross_site_deviation(sites, date(2026, 1, 1), date(2026, 1, 31))}
    assert flagged == {"outlier"}
