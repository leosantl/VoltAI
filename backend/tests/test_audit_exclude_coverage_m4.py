def test_forecast_model_has_a_single_id_primary_key_and_is_not_excluded_from_audit():
    # Imported lazily: this module doesn't exist until Task 3 lands.
    from app.models.forecast import Forecast
    from app.audit.interceptor import AUDITED_EXCLUDE

    pk_cols = list(Forecast.__table__.primary_key.columns)
    assert len(pk_cols) == 1 and pk_cols[0].name == "id", (
        "Forecast has a non-single-id primary key and must be added to AUDITED_EXCLUDE "
        "(see RolePermission's entry for why)"
    )
    assert Forecast not in AUDITED_EXCLUDE


def test_dashboard_routes_never_import_or_reference_forecast():
    # Fase 5's audited-bill dashboard aggregation and this phase's forecast engine must never be
    # silently mixed into one number — see this plan's "AUDITED-only discipline" conventions note.
    import app.api.routes_dashboard as routes_dashboard
    assert "Forecast" not in dir(routes_dashboard)
