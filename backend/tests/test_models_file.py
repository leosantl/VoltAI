def test_files_table_has_expected_columns_and_purpose_check():
    from app.models.file import File
    cols = {c.name for c in File.__table__.columns}
    assert {"id", "organization_id", "bucket_key", "original_filename", "mime_type",
            "size_bytes", "uploaded_by_user_id", "purpose", "created_at", "updated_at"} <= cols
    constraint_names = {c.name for c in File.__table__.constraints}
    assert "ck_files_purpose" in constraint_names
