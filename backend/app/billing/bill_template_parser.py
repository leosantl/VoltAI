import csv
import io
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation

ALLOWED_LINE_CATEGORIES = {"energy", "demand", "tax", "fee", "penalty", "other"}

# `BILL_TEMPLATES` is a registry so a future concessionária-specific layout can be added as a
# new entry (architecture.md §11's "parser por template cadastrável por concessionária") without
# a schema change. V1 ships exactly one template; `parse_energy_bill_csv` only implements it.
BILL_TEMPLATES = {"default_v1"}


class BillParseError(Exception):
    """Raised when the uploaded CSV cannot be parsed into a bill at all (e.g. no data rows, or
    a required header field has no value and no deterministic fallback). The caller (the upload
    route) catches this and marks the ingestion_batch as 'failed' without creating any
    energy_bills row — the uploaded file itself is still preserved in `files` regardless, since
    storage happens before parsing is attempted."""


@dataclass
class LineItemError:
    row_number: int
    reason: str


@dataclass
class ParsedLineItem:
    description: str
    category: str
    quantity: Decimal
    unit: str | None
    unit_price: Decimal
    amount: Decimal


@dataclass
class ParsedBill:
    reference_month: date
    issue_date: date
    due_date: date | None
    total_amount: Decimal
    total_consumption: Decimal
    unit: str
    declared_tariff_modality: str | None
    line_items: list[ParsedLineItem] = field(default_factory=list)
    line_item_errors: list[LineItemError] = field(default_factory=list)
    field_confidence: dict[str, float] = field(default_factory=dict)


def parse_energy_bill_csv(content: bytes, template: str = "default_v1") -> ParsedBill:
    if template not in BILL_TEMPLATES:
        raise BillParseError(f"unknown bill template: {template!r}")

    rows = list(csv.DictReader(io.StringIO(content.decode("utf-8"))))
    if not rows:
        raise BillParseError("uploaded file has no data rows")

    first = rows[0]
    field_confidence: dict[str, float] = {}

    def _required_date(key: str) -> date:
        raw = (first.get(key) or "").strip()
        if not raw:
            raise BillParseError(f"missing required field: {key}")
        try:
            value = date.fromisoformat(raw)
        except ValueError:
            raise BillParseError(f"unparsable {key}: {raw!r}")
        field_confidence[key] = 1.0
        return value

    reference_month = _required_date("reference_month")
    issue_date = _required_date("issue_date")

    due_date_raw = (first.get("due_date") or "").strip()
    due_date = date.fromisoformat(due_date_raw) if due_date_raw else None

    total_consumption_raw = (first.get("total_consumption") or "").strip()
    if not total_consumption_raw:
        raise BillParseError("missing required field: total_consumption")
    try:
        total_consumption = Decimal(total_consumption_raw)
    except InvalidOperation:
        raise BillParseError(f"unparsable total_consumption: {total_consumption_raw!r}")
    field_confidence["total_consumption"] = 1.0

    unit = (first.get("unit") or "").strip()
    if not unit:
        raise BillParseError("missing required field: unit")
    field_confidence["unit"] = 1.0

    declared_tariff_modality = (first.get("declared_tariff_modality") or "").strip() or None
    if declared_tariff_modality is not None:
        field_confidence["declared_tariff_modality"] = 1.0

    line_items: list[ParsedLineItem] = []
    line_item_errors: list[LineItemError] = []
    for row_number, row in enumerate(rows, start=2):  # header is row 1
        category = (row.get("line_category") or "other").strip() or "other"
        if category not in ALLOWED_LINE_CATEGORIES:
            line_item_errors.append(LineItemError(row_number, f"unknown line_category: {category!r}"))
            continue
        try:
            quantity = Decimal(row["line_quantity"])
            unit_price = Decimal(row["line_unit_price"])
            amount = Decimal(row["line_amount"])
        except (InvalidOperation, KeyError, TypeError):
            line_item_errors.append(LineItemError(row_number, "invalid numeric value in line item"))
            continue
        line_items.append(ParsedLineItem(
            description=(row.get("line_description") or "").strip() or "Item",
            category=category, quantity=quantity,
            unit=(row.get("line_unit") or "").strip() or None,
            unit_price=unit_price, amount=amount,
        ))

    total_amount_raw = (first.get("total_amount") or "").strip()
    if total_amount_raw:
        try:
            total_amount = Decimal(total_amount_raw)
        except InvalidOperation:
            raise BillParseError(f"unparsable total_amount: {total_amount_raw!r}")
        field_confidence["total_amount"] = 1.0
    elif line_items:
        total_amount = sum((li.amount for li in line_items), Decimal("0"))
        field_confidence["total_amount"] = 0.6  # best-effort fallback derivation
    else:
        raise BillParseError(
            "missing required field: total_amount (and no valid line items to derive it from)"
        )

    return ParsedBill(
        reference_month=reference_month, issue_date=issue_date, due_date=due_date,
        total_amount=total_amount, total_consumption=total_consumption, unit=unit,
        declared_tariff_modality=declared_tariff_modality, line_items=line_items,
        line_item_errors=line_item_errors, field_confidence=field_confidence,
    )
