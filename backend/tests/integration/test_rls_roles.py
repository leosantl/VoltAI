import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from app.config import settings

APP_ROLE_URL = settings.database_url.replace("voltai:voltai@", "voltai_app:voltai_app@")


@pytest.mark.asyncio
async def test_system_roles_visible_without_org_context_custom_roles_are_not():
    engine = create_async_engine(APP_ROLE_URL)
    async with engine.begin() as conn:
        await conn.execute(text(
            "INSERT INTO organizations (name) VALUES ('RLS Role Test Org')"))
        org_id = (await conn.execute(text(
            "SELECT id FROM organizations WHERE name='RLS Role Test Org'"))).scalar()
        # RLS policy WITH CHECK requires app.current_org to match the row's
        # organization_id for org-scoped inserts; set it for this transaction
        # only so it does not leak into the later read-side assertions below.
        await conn.execute(text(
            "SELECT set_config('app.current_org', :o, true)"), {"o": str(org_id)})
        await conn.execute(text(
            "INSERT INTO roles (organization_id, name, is_system_role) VALUES (:o, 'custom_role', false)"),
            {"o": org_id})
    async with engine.connect() as conn:
        system_count = (await conn.execute(text(
            "SELECT count(*) FROM roles WHERE is_system_role = true"))).scalar()
        custom_count = (await conn.execute(text(
            "SELECT count(*) FROM roles WHERE name = 'custom_role'"))).scalar()
    assert system_count > 0       # system roles (org_id IS NULL) remain visible
    assert custom_count == 0      # org-scoped custom role invisible without app.current_org
    await engine.dispose()
