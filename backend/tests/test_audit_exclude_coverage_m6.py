import pytest


@pytest.mark.parametrize("module_path, class_name", [
    ("app.models.baseline", "Baseline"),
    ("app.models.savings_measurement", "SavingsMeasurement"),
])
def test_model_has_a_single_id_primary_key_and_is_not_audit_excluded(module_path, class_name):
    import importlib
    from app.audit.interceptor import AUDITED_EXCLUDE

    module = importlib.import_module(module_path)
    model = getattr(module, class_name)
    pk_cols = list(model.__table__.primary_key.columns)
    assert len(pk_cols) == 1 and pk_cols[0].name == "id", (
        f"{class_name} has a non-single-id primary key and must be added to AUDITED_EXCLUDE"
    )
    assert model not in AUDITED_EXCLUDE
