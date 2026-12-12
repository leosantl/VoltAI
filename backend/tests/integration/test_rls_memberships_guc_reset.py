import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from app.config import settings

APP_ROLE_URL = settings.database_url.replace("voltai:voltai@", "voltai_app:voltai_app@")

DEMO_ORG_NAME = "VoltAI Demo Org"


@pytest.mark.asyncio
async def test_memberships_query_survives_guc_reset_on_pooled_connection():
    """Regression test for the GUC empty-string reset bug.

    Postgres's set_config(..., true) sets a GUC for the current transaction
    only. Once that transaction ends, a later statement on the SAME physical
    (pooled) connection sees current_setting('app.current_org', true) return
    '' (empty string) rather than NULL. The 0008 memberships_isolation policy
    cast that straight to ::uuid with no guard, so any later query on
    memberships from a connection that had previously set tenant context
    would hard-crash with "invalid input syntax for type uuid: \"\"".

    This test keeps a single connection open across two separate
    transactions to reproduce that exact scenario and proves the fixed
    policy (NULLIF guard) neither crashes nor leaks rows.
    """
    engine = create_async_engine(APP_ROLE_URL)
    async with engine.connect() as conn:
        org_id = (await conn.execute(
            text("SELECT id FROM organizations WHERE name = :n"), {"n": DEMO_ORG_NAME}
        )).scalar()
        assert org_id is not None, "seeded demo org not found"
        await conn.commit()

        # First transaction: set tenant context and read that org's rows.
        await conn.execute(text("SELECT set_config('app.current_org', :o, true)"), {"o": str(org_id)})
        first_count = (await conn.execute(text("SELECT count(*) FROM memberships"))).scalar()
        assert first_count > 0  # seeded demo org has at least one membership
        await conn.commit()  # transaction ends; app.current_org GUC resets on this connection

        # Second, later statement on the SAME physical connection, with no
        # app.current_org set for this new transaction. Must not raise and
        # must not leak rows (bare empty-string GUC must not satisfy any
        # organization_id, nor crash the ::uuid cast).
        result = await conn.execute(text("SELECT count(*) FROM memberships"))
        assert result.scalar() == 0
        await conn.commit()
    await engine.dispose()
