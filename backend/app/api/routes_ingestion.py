import uuid
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File as FastAPIFile, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.auth.dependencies import require_permission
from app.db import get_db_for_session
from app.ingestion.csv_parser import parse_meter_readings_csv
from app.models.data_source import DataSource
from app.models.file import File
from app.models.ingestion_batch import IngestionBatch
from app.models.meter import Meter
from app.models.meter_reading import MeterReading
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

    meters = (await db.execute(
        select(Meter).where(Meter.organization_id == organization_id)
    )).scalars().all()
    meter_id_by_serial = {m.serial_number: m.id for m in meters}

    parsed = parse_meter_readings_csv(content, meter_id_by_serial)
    for reading in parsed.readings:
        db.add(MeterReading(
            organization_id=organization_id, meter_id=reading.meter_id, ts=reading.ts,
            value=reading.value, unit=reading.unit, reading_type=reading.reading_type,
            quality="good", data_source_id=data_source.id, ingestion_batch_id=batch.id,
        ))

    batch.row_count = len(parsed.readings)
    batch.error_count = len(parsed.errors)
    if parsed.errors and not parsed.readings:
        batch.status = "failed"
        batch.error_summary = "; ".join(e.reason for e in parsed.errors[:5])
    elif parsed.errors:
        batch.status = "partially_failed"
        batch.error_summary = "; ".join(e.reason for e in parsed.errors[:5])
    else:
        batch.status = "succeeded"
    await db.commit()
    return {
        "id": str(batch.id), "status": batch.status, "row_count": batch.row_count,
        "error_count": batch.error_count, "data_source_id": str(data_source.id),
    }


@router.get("/ingestion-batches/{batch_id}")
async def get_ingestion_batch(
    batch_id: uuid.UUID,
    session: dict = Depends(require_permission("readings.read")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    batch = (await db.execute(
        select(IngestionBatch).where(IngestionBatch.id == batch_id,
                                      IngestionBatch.organization_id == organization_id)
    )).scalar_one_or_none()
    if batch is None:
        raise HTTPException(status_code=404, detail="batch not found")
    return {
        "id": str(batch.id), "status": batch.status, "row_count": batch.row_count,
        "error_count": batch.error_count, "error_summary": batch.error_summary,
    }
