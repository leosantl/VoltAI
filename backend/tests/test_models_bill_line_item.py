def test_bill_line_items_table_has_expected_columns_and_constraints():
    from app.models.bill_line_item import BillLineItem
    cols = {c.name for c in BillLineItem.__table__.columns}
    assert {"id", "organization_id", "energy_bill_id", "description", "category", "quantity",
            "unit", "unit_price", "amount", "created_at", "updated_at"} <= cols
    assert BillLineItem.__table__.c.organization_id.nullable is False
    constraint_names = {c.name for c in BillLineItem.__table__.constraints}
    assert "ck_bill_line_items_category" in constraint_names
    assert "ck_bill_line_items_unit_required_for_quantities" in constraint_names
