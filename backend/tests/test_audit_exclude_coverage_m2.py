def test_all_m2_models_have_a_single_id_primary_key():
    # Imported lazily: these modules don't exist until Tasks 3/12/15 land.
    from app.models.tariff import Tariff
    from app.models.energy_bill import EnergyBill
    from app.models.bill_line_item import BillLineItem
    from app.audit.interceptor import AUDITED_EXCLUDE

    for model in (Tariff, EnergyBill, BillLineItem):
        pk_cols = list(model.__table__.primary_key.columns)
        assert len(pk_cols) == 1 and pk_cols[0].name == "id", (
            f"{model.__name__} has a non-single-id primary key and must be added to "
            "AUDITED_EXCLUDE (see RolePermission's entry for why)"
        )
        assert model not in AUDITED_EXCLUDE
