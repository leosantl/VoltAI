import uuid
from fastapi import APIRouter, Depends, UploadFile, File as FastAPIFile, status
from sqlalchemy.ext.asyncio import AsyncSession
from app.auth.dependencies import require_permission
from app.db import get_db_for_session
from app.models.data_source import DataSource
from app.models.file import File
from app.models.ingestion_batch import IngestionBatch
from app.storage import get_file_storage

router = APIRouter(tags=["ingestion"])


@router.post("/meters/import-readings", status_code=status.HTTP_201_CREATED)
async def import_meter_readings(
    file: UploadFile = FastAPIFile(...),
    session: dict = Depends(require_permission("readings.write")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    content = await file.read()

    data_source = DataSource(organization_id=organization_id, type="spreadsheet",
                              name=f"upload:{file.filename}")
    db.add(data_source)
    await db.flush()

    batch = IngestionBatch(organization_id=organization_id, data_source_id=data_source.id,
                            status="processing")
    db.add(batch)
    await db.flush()

    storage = get_file_storage()
    bucket_key = f"{organization_id}/ingestion/{batch.id}/{file.filename}"
    storage.save(bucket_key, content)
    db.add(File(
        organization_id=organization_id, bucket_key=bucket_key,
        original_filename=file.filename, mime_type=file.content_type or "text/csv",
        size_bytes=len(content), purpose="reading_source", ingestion_batch_id=batch.id,
    ))

    batch.status = "succeeded"
    batch.row_count = 0
    batch.error_count = 0
    await db.commit()
    return {"id": str(batch.id), "status": batch.status, "data_source_id": str(data_source.id)}
