import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from sqlalchemy import select
from app.analytics.anomaly_detection import (
    ReadingPoint, SiteConsumptionSummary, detect_spikes, detect_night_consumption, detect_drift,
    detect_cross_site_deviation,
)
from app.analytics.anomaly_pipeline import finalize_anomaly_candidate
from app.db import tenant_scoped_session
from app.models.anomaly import Anomaly
from app.models.meter import Meter
from app.models.meter_reading import MeterReading
from app.models.site import Site
from app.models.tariff import Tariff

_LOOKBACK_DAYS = 30


async def _current_tariff_rates(session, utility_account_id, as_of: date) -> dict | None:
    if utility_account_id is None:
        return None
    tariff = (await session.execute(
        select(Tariff).where(
            Tariff.utility_account_id == utility_account_id,
            Tariff.effective_from <= as_of,
            (Tariff.effective_to.is_(None)) | (Tariff.effective_to >= as_of),
        )
    )).scalars().first()
    return tariff.rates if tariff else None


async def _already_open(session, site_id, anomaly_type, period_start, period_end) -> bool:
    row = (await session.execute(
        select(Anomaly.id).where(
            Anomaly.site_id == site_id, Anomaly.anomaly_type == anomaly_type,
            Anomaly.period_start == period_start, Anomaly.period_end == period_end,
            Anomaly.status.in_(("open", "investigating")),
        )
    )).first()
    return row is not None


async def _persist_if_new(session, organization_id: str, record: dict) -> bool:
    if await _already_open(session, record["site_id"], record["anomaly_type"],
                            record["period_start"], record["period_end"]):
        return False
    session.add(Anomaly(
        organization_id=uuid.UUID(organization_id), site_id=uuid.UUID(record["site_id"]),
        meter_id=uuid.UUID(record["meter_id"]) if record["meter_id"] else None,
        period_start=record["period_start"], period_end=record["period_end"],
        anomaly_type=record["anomaly_type"], severity=record["severity"],
        estimated_impact_amount=record["estimated_impact_amount"], confidence=record["confidence"],
        methodology_version=record["methodology_version"], assumptions=record["assumptions"],
        data_source_ids=[uuid.UUID(x) for x in record["data_source_ids"]],
        status=record["status"], explanation_text=record["explanation_text"],
    ))
    return True


async def run_anomaly_detection_for_organization(organization_id: str) -> int:
    """M3-1/M3-2/M3-4 end to end for one organization: loads real `sites`/`meters`/
    `meter_readings`/`tariffs` through `tenant_scoped_session` (RLS-enforced, same as every HTTP
    route), runs the four pure detectors per meter plus the cross-site detector once per
    organization, and persists each new candidate as an `anomalies` row — skipping any candidate
    that duplicates an already-open/investigating anomaly for the same site/type/period (Task 19's
    idempotency guarantee). Returns the number of new rows created."""
    today = date.today()
    window_start = datetime.now(timezone.utc) - timedelta(days=_LOOKBACK_DAYS)
    created = 0

    async for session in tenant_scoped_session(organization_id):
        sites = (await session.execute(select(Site).where(Site.organization_id == organization_id))).scalars().all()
        site_summaries: list[SiteConsumptionSummary] = []

        for site in sites:
            meters = (await session.execute(select(Meter).where(Meter.site_id == site.id))).scalars().all()
            site_total = Decimal("0")
            site_source_ids: list[str] = []

            for meter in meters:
                rows = (await session.execute(
                    select(MeterReading).where(MeterReading.meter_id == meter.id,
                                                 MeterReading.ts >= window_start)
                    .order_by(MeterReading.ts)
                )).scalars().all()
                points = [ReadingPoint(id=str(r.id), ts=r.ts, value=r.value) for r in rows]
                site_total += sum((p.value for p in points), Decimal("0"))
                site_source_ids += [p.id for p in points]

                rates = await _current_tariff_rates(session, meter.utility_account_id, today)
                candidates = (
                    detect_spikes(str(site.id), str(meter.id), points)
                    + detect_night_consumption(str(site.id), str(meter.id), points, site.operating_hours)
                    + detect_drift(str(site.id), str(meter.id), points)
                )
                for candidate in candidates:
                    record = finalize_anomaly_candidate(candidate, rates)
                    if await _persist_if_new(session, organization_id, record):
                        created += 1

            if meters:
                site_summaries.append(SiteConsumptionSummary(
                    site_id=str(site.id), site_type=site.type, area_m2=site.area_m2,
                    total_consumption_kwh=site_total, data_source_ids=site_source_ids,
                ))

        for candidate in detect_cross_site_deviation(site_summaries, window_start.date(), today):
            record = finalize_anomaly_candidate(candidate, None)
            if await _persist_if_new(session, organization_id, record):
                created += 1

        await session.commit()

    return created
