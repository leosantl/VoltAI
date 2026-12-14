def test_energy_bills_table_has_expected_columns_and_constraints():
    from app.models.energy_bill import EnergyBill
    cols = {c.name for c in EnergyBill.__table__.columns}
    assert {"id", "organization_id", "utility_account_id", "ingestion_batch_id",
            "reference_month", "issue_date", "due_date", "total_amount", "total_consumption",
            "unit", "declared_tariff_modality", "tariff_id", "status", "source_file_id",
            "field_confidence", "confirmed_by_user_id", "confirmed_at",
            "created_at", "updated_at"} <= cols
    assert EnergyBill.__table__.c.organization_id.nullable is False
    assert EnergyBill.__table__.c.source_file_id.nullable is False
    constraint_names = {c.name for c in EnergyBill.__table__.constraints}
    assert "ck_energy_bills_total_amount_nonnegative" in constraint_names
    assert "ck_energy_bills_total_consumption_nonnegative" in constraint_names
    assert "ck_energy_bills_status" in constraint_names
    assert "ck_energy_bills_declared_tariff_modality" in constraint_names
    assert "ck_energy_bills_due_date_after_issue" in constraint_names
