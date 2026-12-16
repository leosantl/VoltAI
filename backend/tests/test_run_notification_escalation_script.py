import uuid
import pytest
from unittest.mock import AsyncMock, patch
from app.db import AsyncSessionLocal
from app.models.organization import Organization
from scripts.run_notification_escalation import main


@pytest.mark.asyncio
async def test_main_with_an_organization_id_calls_the_job_only_for_that_organization():
    org_id = str(uuid.uuid4())
    with patch(
        "scripts.run_notification_escalation.escalate_stale_critical_notifications_for_organization",
        new=AsyncMock(return_value=0),
    ) as mock_escalate:
        await main(org_id)
    mock_escalate.assert_awaited_once_with(org_id)


@pytest.mark.asyncio
async def test_main_with_no_organization_id_calls_the_job_for_every_organization():
    async with AsyncSessionLocal() as session:
        org_a = Organization(name=f"EscalationScript A {uuid.uuid4()}")
        org_b = Organization(name=f"EscalationScript B {uuid.uuid4()}")
        session.add_all([org_a, org_b])
        await session.commit()
        expected_ids = {str(org_a.id), str(org_b.id)}

    with patch(
        "scripts.run_notification_escalation.escalate_stale_critical_notifications_for_organization",
        new=AsyncMock(return_value=0),
    ) as mock_escalate:
        await main(None)

    called_ids = {call.args[0] for call in mock_escalate.await_args_list}
    assert expected_ids.issubset(called_ids)
