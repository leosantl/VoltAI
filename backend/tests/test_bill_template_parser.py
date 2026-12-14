import datetime
from decimal import Decimal

import pytest


def test_parses_valid_bill_with_full_confidence_and_optional_due_date():
    from app.billing.bill_template_parser import parse_energy_bill_csv
    csv_bytes = (
        "reference_month,issue_date,due_date,total_amount,total_consumption,unit,"
        "declared_tariff_modality,line_description,line_category,line_quantity,line_unit,"
        "line_unit_price,line_amount\n"
        "2026-01-01,2026-01-10,2026-01-25,1500.00,1000.000,kWh,convencional,"
        "Consumo ponta,energy,1000.000,kWh,1.5,1500.00\n"
    ).encode("utf-8")

    parsed = parse_energy_bill_csv(csv_bytes)

    assert parsed.reference_month == datetime.date(2026, 1, 1)
    assert parsed.issue_date == datetime.date(2026, 1, 10)
    assert parsed.due_date == datetime.date(2026, 1, 25)
    assert parsed.total_amount == Decimal("1500.00")
    assert parsed.total_consumption == Decimal("1000.000")
    assert parsed.unit == "kWh"
    assert parsed.declared_tariff_modality == "convencional"
    assert len(parsed.line_items) == 1
    assert parsed.line_items[0].category == "energy"
    assert parsed.line_items[0].unit == "kWh"
    assert parsed.line_item_errors == []
    assert parsed.field_confidence == {
        "reference_month": 1.0, "issue_date": 1.0, "total_amount": 1.0,
        "total_consumption": 1.0, "unit": 1.0, "declared_tariff_modality": 1.0,
    }
    # due_date is optional: its presence/absence never appears in field_confidence at all.
    assert "due_date" not in parsed.field_confidence


def test_due_date_is_optional_and_absence_does_not_lower_confidence():
    from app.billing.bill_template_parser import parse_energy_bill_csv
    csv_bytes = (
        "reference_month,issue_date,due_date,total_amount,total_consumption,unit,"
        "declared_tariff_modality,line_description,line_category,line_quantity,line_unit,"
        "line_unit_price,line_amount\n"
        "2026-01-01,2026-01-10,,1500.00,1000.000,kWh,convencional,"
        "Consumo ponta,energy,1000.000,kWh,1.5,1500.00\n"
    ).encode("utf-8")

    parsed = parse_energy_bill_csv(csv_bytes)

    assert parsed.due_date is None
    assert "due_date" not in parsed.field_confidence
    assert parsed.field_confidence["total_amount"] == 1.0


def test_missing_total_amount_falls_back_to_sum_of_line_items_with_lower_confidence():
    from app.billing.bill_template_parser import parse_energy_bill_csv
    csv_bytes = (
        "reference_month,issue_date,due_date,total_amount,total_consumption,unit,"
        "declared_tariff_modality,line_description,line_category,line_quantity,line_unit,"
        "line_unit_price,line_amount\n"
        "2026-01-01,2026-01-10,,,1000.000,kWh,convencional,"
        "Consumo ponta,energy,800.000,kWh,1.5,1200.00\n"
        "2026-01-01,2026-01-10,,,1000.000,kWh,convencional,"
        "Demanda contratada,demand,50.000,kW,0,300.00\n"
    ).encode("utf-8")

    parsed = parse_energy_bill_csv(csv_bytes)

    assert parsed.total_amount == Decimal("1500.00")
    assert parsed.field_confidence["total_amount"] == 0.6
    assert len(parsed.line_items) == 2


def test_unknown_line_category_is_a_captured_error_other_rows_still_parsed():
    from app.billing.bill_template_parser import parse_energy_bill_csv
    csv_bytes = (
        "reference_month,issue_date,due_date,total_amount,total_consumption,unit,"
        "declared_tariff_modality,line_description,line_category,line_quantity,line_unit,"
        "line_unit_price,line_amount\n"
        "2026-01-01,2026-01-10,,1500.00,1000.000,kWh,convencional,"
        "Item estranho,nonsense,1,un,1,1\n"
        "2026-01-01,2026-01-10,,1500.00,1000.000,kWh,convencional,"
        "Consumo ponta,energy,1000.000,kWh,1.5,1500.00\n"
    ).encode("utf-8")

    parsed = parse_energy_bill_csv(csv_bytes)

    assert len(parsed.line_items) == 1
    assert parsed.line_items[0].category == "energy"
    assert len(parsed.line_item_errors) == 1
    assert parsed.line_item_errors[0].row_number == 2
    assert "nonsense" in parsed.line_item_errors[0].reason


def test_zero_data_rows_raises_bill_parse_error():
    from app.billing.bill_template_parser import parse_energy_bill_csv, BillParseError
    csv_bytes = (
        "reference_month,issue_date,due_date,total_amount,total_consumption,unit,"
        "declared_tariff_modality,line_description,line_category,line_quantity,line_unit,"
        "line_unit_price,line_amount\n"
    ).encode("utf-8")

    with pytest.raises(BillParseError, match="no data rows"):
        parse_energy_bill_csv(csv_bytes)


def test_missing_required_header_field_with_no_fallback_raises_bill_parse_error():
    from app.billing.bill_template_parser import parse_energy_bill_csv, BillParseError
    csv_bytes = (
        "reference_month,issue_date,due_date,total_amount,total_consumption,unit,"
        "declared_tariff_modality,line_description,line_category,line_quantity,line_unit,"
        "line_unit_price,line_amount\n"
        ",2026-01-10,,1500.00,1000.000,kWh,convencional,"
        "Consumo ponta,energy,1000.000,kWh,1.5,1500.00\n"
    ).encode("utf-8")

    with pytest.raises(BillParseError, match="reference_month"):
        parse_energy_bill_csv(csv_bytes)
