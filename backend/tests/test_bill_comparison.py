from dataclasses import dataclass
from datetime import date
from decimal import Decimal


@dataclass
class _FakeBill:
    issue_date: date
    declared_tariff_modality: str | None
    reference_month: date = date(2026, 1, 1)
    id: str = "bill-1"
    total_amount: Decimal = Decimal("100.00")
    total_consumption: Decimal = Decimal("10.000")


@dataclass
class _FakeTariff:
    modality: str


@dataclass
class _FakeLineItem:
    category: str
    quantity: Decimal


def test_tariff_mismatch_is_reported_when_declared_modality_differs_from_effective_tariff():
    from app.billing.comparison import compare_bill
    bill = _FakeBill(issue_date=date(2026, 1, 10), declared_tariff_modality="branca")
    effective_tariff = _FakeTariff(modality="convencional")

    result = compare_bill(bill, line_items=[], effective_tariff=effective_tariff,
                           authorized_demand_kw=None, previous_bills=[])

    rules = {inc.rule for inc in result.inconsistencies}
    assert "tariff_mismatch" in rules


def test_no_effective_tariff_is_reported_as_its_own_rule():
    from app.billing.comparison import compare_bill
    bill = _FakeBill(issue_date=date(2026, 1, 10), declared_tariff_modality="convencional")

    result = compare_bill(bill, line_items=[], effective_tariff=None,
                           authorized_demand_kw=None, previous_bills=[])

    rules = {inc.rule for inc in result.inconsistencies}
    assert rules == {"no_effective_tariff"}
    assert "tariff_mismatch" not in rules


def test_demand_exceeded_without_penalty_is_reported():
    from app.billing.comparison import compare_bill
    from datetime import date
    bill = _FakeBill(issue_date=date(2026, 1, 10), declared_tariff_modality="convencional")
    effective_tariff = _FakeTariff(modality="convencional")
    line_items = [_FakeLineItem(category="demand", quantity=Decimal("80.000"))]

    result = compare_bill(bill, line_items=line_items, effective_tariff=effective_tariff,
                           authorized_demand_kw=Decimal("50.000"), previous_bills=[])

    rules = {inc.rule for inc in result.inconsistencies}
    assert "demand_exceeded_without_penalty" in rules


def test_demand_within_limit_is_not_reported():
    from app.billing.comparison import compare_bill
    from datetime import date
    bill = _FakeBill(issue_date=date(2026, 1, 10), declared_tariff_modality="convencional")
    effective_tariff = _FakeTariff(modality="convencional")
    line_items = [_FakeLineItem(category="demand", quantity=Decimal("40.000"))]

    result = compare_bill(bill, line_items=line_items, effective_tariff=effective_tariff,
                           authorized_demand_kw=Decimal("50.000"), previous_bills=[])

    assert result.inconsistencies == []


def test_demand_exceeded_with_penalty_line_item_is_not_reported():
    from app.billing.comparison import compare_bill
    from datetime import date
    bill = _FakeBill(issue_date=date(2026, 1, 10), declared_tariff_modality="convencional")
    effective_tariff = _FakeTariff(modality="convencional")
    line_items = [
        _FakeLineItem(category="demand", quantity=Decimal("80.000")),
        _FakeLineItem(category="penalty", quantity=Decimal("1")),
    ]

    result = compare_bill(bill, line_items=line_items, effective_tariff=effective_tariff,
                           authorized_demand_kw=Decimal("50.000"), previous_bills=[])

    assert result.inconsistencies == []


def test_demand_check_is_skipped_when_site_has_no_authorized_demand_registered():
    from app.billing.comparison import compare_bill
    from datetime import date
    bill = _FakeBill(issue_date=date(2026, 1, 10), declared_tariff_modality="convencional")
    effective_tariff = _FakeTariff(modality="convencional")
    line_items = [_FakeLineItem(category="demand", quantity=Decimal("999.000"))]

    result = compare_bill(bill, line_items=line_items, effective_tariff=effective_tariff,
                           authorized_demand_kw=None, previous_bills=[])

    assert result.inconsistencies == []
