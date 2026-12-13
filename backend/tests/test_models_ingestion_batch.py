def test_ingestion_batches_table_has_expected_columns_and_status_check():
    from app.models.ingestion_batch import IngestionBatch
    cols = {c.name for c in IngestionBatch.__table__.columns}
    assert {"id", "organization_id", "data_source_id", "status", "started_at", "finished_at",
            "error_summary", "row_count", "error_count", "created_at", "updated_at"} <= cols
    assert IngestionBatch.__table__.c.data_source_id.nullable is False
    constraint_names = {c.name for c in IngestionBatch.__table__.constraints}
    assert "ck_ingestion_batches_status" in constraint_names
