def test_all_m1_models_have_a_single_id_primary_key():
    # Imported lazily: these modules don't exist until Tasks 8/27/32/56/53/59/63 land.
    from app.models.region import Region
    from app.models.site import Site
    from app.models.utility_account import UtilityAccount
    from app.models.meter import Meter
    from app.models.data_source import DataSource
    from app.models.file import File
    from app.models.ingestion_batch import IngestionBatch
    from app.models.meter_reading import MeterReading
    from app.audit.interceptor import AUDITED_EXCLUDE

    for model in (Region, Site, UtilityAccount, Meter, DataSource, File,
                  IngestionBatch, MeterReading):
        pk_cols = list(model.__table__.primary_key.columns)
        assert len(pk_cols) == 1 and pk_cols[0].name == "id", (
            f"{model.__name__} has a non-single-id primary key and must be added to "
            "AUDITED_EXCLUDE (see RolePermission's entry for why)"
        )
        assert model not in AUDITED_EXCLUDE
