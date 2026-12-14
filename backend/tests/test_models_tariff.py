def test_tariffs_table_has_expected_columns_and_constraints():
    from app.models.tariff import Tariff
    cols = {c.name for c in Tariff.__table__.columns}
    assert {"id", "organization_id", "utility_account_id", "modality", "effective_from",
            "effective_to", "rates", "source", "created_at", "updated_at"} <= cols
    assert Tariff.__table__.c.organization_id.nullable is False
    assert Tariff.__table__.c.effective_from.nullable is False
    constraint_names = {c.name for c in Tariff.__table__.constraints}
    assert "ck_tariffs_modality" in constraint_names
    assert "ck_tariffs_effective_range" in constraint_names
