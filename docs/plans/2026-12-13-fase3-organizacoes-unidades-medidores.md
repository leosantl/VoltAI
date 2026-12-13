# Fase 3 — Organizações, Unidades e Medidores (Módulo 1: M1-1, M1-2, M1-3) Implementation Plan

**Goal:** Deliver `regions`, `sites`, `utility_accounts`, `meters` CRUD with real API-level
validation (M1-1, M1-2), plus manual spreadsheet ingestion of `meter_readings` via
`data_sources`/`ingestion_batches`/`files` (M1-3), with working Next.js screens for telas 5-8
(no IoT, no dashboards/KPIs — those are Fase 5/10), on top of the identity/RBAC/RLS/audit
foundation Fase 2 already shipped (`main` @ `0d5703c`).

**Architecture:** Every new domain table carries `organization_id not null` and gets its own RLS
policy (same `voltai_app` role + `SET LOCAL/set_config('app.current_org', ...)` mechanism as
`memberships`/`roles`/`audit_logs`) — no new tenancy mechanism, just applying the existing one to
8 new tables. Every new route is wired through `get_db_for_session` (RLS-enforced), never the
plain superuser-bound `get_db` — this is the exact gap Fase 2 regressed on once already (fixed in
`481df21` for memberships) and this plan treats it as a mandatory, test-guarded convention for
every new route. The audit interceptor is already global (Fase 2's `register_audit_interceptor`
on `AppSessionLocal`) — every new model gets audit rows for free, with zero per-route wiring,
*unless* it has a composite primary key with no single `id` column (none of this phase's new
models do, so no new `AUDITED_EXCLUDE` entries are needed — verified explicitly in Task 2).
Manual reading ingestion (M1-3) parses a CSV synchronously inside the request (no RQ worker
involvement) — small spreadsheets, acceptable for V1; swapping to async later is additive, not a
schema break. Object storage (`files`) is implemented behind a `FileStorage` interface with a
local-filesystem dev-mode backend (ADR-0006) — `architecture.md`'s "S3-compatible, MinIO in dev"
decision is not contradicted, just not wired yet; the interface lets a future `S3FileStorage`
swap in without touching callers. `meters.integration_id`/`data_sources.integration_id` are
nullable UUID columns with **no FK constraint yet**, since the `integrations` table doesn't exist
until Fase 10 — adding that FK later is an additive migration, never a breaking one.

**Tech Stack:** Same as Fase 2 (Python 3.12, FastAPI, SQLAlchemy 2.0 async/asyncpg, Alembic,
PostgreSQL 16, Redis 7, Next.js 15, pytest + pytest-asyncio + httpx + fakeredis) plus: Pandas is
*not* used for M1-3 (the CSV is simple enough for the stdlib `csv` module — Pandas stays reserved
for Fase 4's heavier bill-parsing work per `architecture.md`); **Vitest + @testing-library/react
+ jsdom** are added to the frontend for the first time in this phase (no frontend tests existed
before Fase 3 — the frontend was a placeholder page with zero buttons).

## Assumptions

Every judgment call below is a deliberate, reversible default — flag any of these to the client/
architect if it turns out wrong; none of them are load-bearing for later phases to work around.

1. **Repo state:** `main` @ `0d5703c`, migrations head `0011` (verified via `alembic heads`
   against a live local Postgres), backend tests green, frontend is a single placeholder page with
   no routes/components/tests. This plan's first migration is `0012`.
2. **CRUD scope ("CRUD completo"):** Create + Read (list + detail) + Update. No hard DELETE route
   on any entity — `data-model.md` §1 says soft delete isn't used and physical deletion is
   LGPD-only; "removing" a site/meter/utility_account is modeled as `PATCH .../status` to
   `inactive`, which satisfies "CRUD completo" without violating that convention. No screen in
   this plan has a "Delete" button for this reason — only "Editar"/status-toggle actions, all
   wired to real `PATCH` calls.
3. **Permission codes (new):** `sites.write`/`sites.read` cover `regions`, `sites`, and
   `utility_accounts` (M1-1 groups regions+sites into one backlog story with one pair of screens;
   utility_accounts is a sub-resource of a site with no screen of its own — see #7). `meters.write`/
   `meters.read` cover `meters`. `readings.write`/`readings.read` cover `meter_readings`,
   `ingestion_batches`, `data_sources`, and the `files` rows created by reading imports. This
   follows the exact naming convention already in `data-model.md`'s `permissions` entity
   description (`sites.write` is its own literal example) and the existing `users.manage`/
   `users.view` pairing precedent in `backend/app/seed.py`.
4. **Role grants (new permissions → existing system roles):** `org_admin` and `facility_manager`
   get all six new permissions (both are hands-on operators of a site's physical setup per
   Jornada 1, which has the *Administrador* doing the initial cadastro but doesn't preclude the
   ongoing *Gestor de Unidade* from maintaining it). `auditor` and `executive_viewer` get only the
   three `.read` permissions (view-only, consistent with `auditor`'s existing `users.view`-only
   grant from Fase 2).
5. **`region_id` on `sites` is nullable.** `data-model.md` describes `regions` as an *optional*
   geographic/organizational grouping ("Agrupamento geográfico/organizacional de sites"); nothing
   in M1-1's acceptance criteria requires every site to have a region, and forcing one would block
   an org that doesn't use regions from creating any site at all.
6. **Tela 6 scope (not explicitly described anywhere in the repo — no master 28-screen spec file
   exists under `docs/`, only scattered mentions).** Inferred as: a sites **list + detail** screen.
   The list is a filterable table (by region/status) with a "Nova unidade" button to tela 5; each
   row drills into a detail view at `/sites/[id]` showing the site's own fields plus its
   `utility_accounts` (with an inline "Nova conta de concessionária" quick-create — `utility_accounts`
   has no screen number of its own in the backlog, so it's folded into tela 6's detail view) and its
   `meters` (with a "Novo medidor" button to tela 7, pre-filled with this site). A minimal inline
   region quick-create ("Criar região") lives at the top of the sites list, since `regions` also
   has no screen number of its own.
7. **Tela 8 (minimal, non-IoT) scope:** a meter list/status table — serial number, site, type,
   unit, status, and the *last known reading* (timestamp + value) pulled from `meter_readings`,
   labeled explicitly as "última leitura" rather than any live heartbeat concept. No heartbeat,
   no "communication down" alerting — that's M8-3/Fase 10. An "Importar leituras" button links to
   the M1-3 upload screen.
8. **M1-3 CSV format:** header row `meter_serial_number,ts,value,unit,reading_type`; `ts` is ISO
   8601; unknown `meter_serial_number` / unparsable `value` / unparsable `ts` are captured as
   per-row errors (batch becomes `partially_failed` or `failed`), never raised as an unhandled
   exception that aborts the whole upload. `quality` is always `'good'` for manually uploaded rows
   (no sensor noise concept for human-entered data).
9. **`files.purpose`** gets one additive enum value beyond `data-model.md`'s listed
   `bill_source|evidence|export|other`: `reading_source`, for the spreadsheet a reading-import
   batch preserves. This is an additive extension (new literal in a CHECK constraint), not a
   change to relations/`organization_id`/money typing, so it doesn't require re-approval of
   `data-model.md` itself, just documentation here.
10. **`files.ingestion_batch_id`** is added via a dedicated `ALTER TABLE` migration *after* both
    `files` and `ingestion_batches` exist (Task 61), to keep table-creation order simple (no
    forward-reference FK at creation time) while still matching the ERD's
    `INGESTION_BATCHES ||--o{ FILES : attaches` relationship exactly.
11. **`ALTER DEFAULT PRIVILEGES` from migration `0007` already covers every new table with zero
    extra grants needed.** Verified by reading `0007_create_app_role.py` (runs
    `ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO
    voltai_app`, with no `FOR ROLE` qualifier, so it applies to tables subsequently created by
    whichever role runs the `ALTER DEFAULT PRIVILEGES` statement) and by confirming migrations
    `0008`-`0011` added **no** per-table `GRANT` statements of their own despite creating/altering
    tables (`audit_logs`) after `0007`. ADR-0004 explicitly calls this out too ("Task 30 already
    covers this automatically"). No migration in this plan runs a fresh `GRANT ... TO voltai_app`.
12. **RLS policy SQL uses the corrected pattern from migration `0009a`**
    (`NULLIF(current_setting('app.current_org', true), '')::uuid`), not the original Task 41
    pattern from the Fase 2 plan document — `0009a` fixed a real bug (empty-string GUC reset) found
    after that plan was written, and only `memberships` got the fix applied retroactively. Every
    new table's RLS policy in this plan uses the corrected form from the start.
13. **Test fixture naming:** every new test seeds organizations/users/roles with `uuid4()`-suffixed
    unique names (e.g. `f"Iso Site Org A {uuid4()}"`), never fixed literal strings, to avoid the
    `UniqueViolationError`/stale-row-count pollution that repeatedly required manual `psql` cleanup
    during Fase 2. This is a hard rule for every task below, not just the isolation tests.
14. **Isolation tests:** every RLS-enabling migration task's own test uses the two-org
    `tenant_scoped_session(org_a)` → `tenant_scoped_session(org_b)` pattern (insert under A, assert
    invisible under B) from Fase 2's `test_tenancy_isolation.py::test_org_a_cannot_read_org_b_membership`,
    not just the weaker "invisible with no context at all" `APP_ROLE_URL` pattern — this exceeds
    the phase-advance criterion's "at least one new isolation test" minimum for every one of the 8
    new tables. In addition, dedicated HTTP-level cross-org tests (Tasks 16, 42, 74) prove the
    literal "org-A user gets 403/404 on org-B's `sites`/`meters`/`meter_readings` row" criterion at
    the API layer, not just the DB-session layer.
15. **RLS-wiring regression tests** (the exact `get_db_for_session`-vs-`get_db` class of bug fixed
    in `481df21`) are added explicitly for one representative write route per part (Tasks 13, 39,
    71 — POST `/sites`, POST `/meters`, POST `/meters/import-readings`) using the spying-dependency-
    override technique from `test_memberships_route_enforces_rls.py`. Every other new route in this
    plan is written to use `get_db_for_session` from the start (never `get_db`) as a hard rule
    stated once here, not re-verified with a dedicated spy test per route, to keep the task count
    sane — a code-review checklist item, not a gap.
16. **Object storage (ADR-0006, Task 83):** a `FileStorage` abstract interface
    (`backend/app/storage/base.py`) with one dev-mode implementation, `LocalFileStorage`
    (`backend/app/storage/local.py`), writing under `settings.file_storage_dir` (default
    `./var/storage`, overridable via `VOLTAI_FILE_STORAGE_DIR`). No MinIO/S3 container is added to
    `docker-compose.yml` in this phase.
17. **Frontend test runner:** no frontend tests existed before this phase. Vitest +
    `@testing-library/react` + `jsdom` are added fresh (Task 19). "No non-functional button" is
    verified by a component test per screen that simulates the click and asserts the real API
    function was called with the right arguments — there is no Playwright/browser E2E runner in
    this repo yet, so that is the chosen, explicit verification method for this phase (not a gap;
    a real browser E2E suite is Fase 12's "Suíte E2E completa").
18. **CI:** `.github/workflows/ci.yml` gets a second job (`frontend-test`) running
    `npm ci && npm test` (Task 82) — it does not need Postgres/Redis since frontend tests mock
    `fetch`. The existing backend job is otherwise untouched; new migrations/seed rows run through
    its existing `alembic upgrade head` / `python scripts/seed.py` steps automatically.
19. **Route paths:** `/regions`, `/sites`, `/sites/{site_id}`, `/utility-accounts`, `/meters`,
    `/meters/{meter_id}`, `/meters/{meter_id}/readings`, `/meters/import-readings`,
    `/ingestion-batches/{batch_id}` — all flat, matching the existing `/memberships` convention
    (no nested resource routing elsewhere in the codebase to be consistent with).
20. Numbering in this document restarts at Task 1 (new plan file). Migration revisions continue
    the existing chain from `0012`. ADR numbering continues from `ADR-0006` (the repo already has
    `ADR-0001`-`ADR-0005`).

---

# Part A — M1-1: Regions & Sites (telas 5-6)

### Task 1: Extend permission catalog + role grants for Módulo 1

**Files:**
- Modify: `backend/app/seed.py`
- Test: `backend/tests/integration/test_seed_m1_permissions.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_seed_m1_permissions.py
import pytest
from sqlalchemy import select
from app.db import AsyncSessionLocal
from app.models.permission import Permission
from app.models.role import Role
from app.models.role_permission import RolePermission
from app.seed import seed_permissions_and_system_roles

M1_CODES = {"sites.write", "sites.read", "meters.write", "meters.read",
            "readings.write", "readings.read"}


@pytest.mark.asyncio
async def test_m1_permissions_exist_and_are_granted_to_expected_roles():
    async with AsyncSessionLocal() as session:
        await seed_permissions_and_system_roles(session)
        await session.commit()

        codes = {p.code for p in (await session.execute(select(Permission))).scalars()}
        assert M1_CODES <= codes

        async def granted_codes(role_name: str) -> set[str]:
            role = (await session.execute(
                select(Role).where(Role.name == role_name, Role.organization_id.is_(None))
            )).scalar_one()
            rows = (await session.execute(
                select(Permission.code)
                .join(RolePermission, RolePermission.permission_id == Permission.id)
                .where(RolePermission.role_id == role.id)
            )).scalars().all()
            return set(rows)

        org_admin_codes = await granted_codes("org_admin")
        facility_manager_codes = await granted_codes("facility_manager")
        auditor_codes = await granted_codes("auditor")
        executive_viewer_codes = await granted_codes("executive_viewer")

        assert M1_CODES <= org_admin_codes
        assert M1_CODES <= facility_manager_codes
        assert {"sites.read", "meters.read", "readings.read"} <= auditor_codes
        assert "sites.write" not in auditor_codes
        assert {"sites.read", "meters.read", "readings.read"} <= executive_viewer_codes
        assert "meters.write" not in executive_viewer_codes
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_seed_m1_permissions.py -q`
Expected: FAIL — `assert M1_CODES <= codes` fails, the new codes don't exist yet.

**Step 3: Write minimal implementation**
```python
# backend/app/seed.py (replace PERMISSION_CATALOG and SYSTEM_ROLES)
PERMISSION_CATALOG = [
    ("users.manage", "Create/update/remove users and memberships"),
    ("users.view", "View users and memberships"),
    ("memberships.manage", "Invite/change roles of memberships"),
    ("sites.write", "Create/update regions, sites and utility accounts"),
    ("sites.read", "View regions, sites and utility accounts"),
    ("meters.write", "Create/update meters"),
    ("meters.read", "View meters"),
    ("readings.write", "Import meter readings and manage ingestion batches"),
    ("readings.read", "View meter readings and ingestion batch status"),
]

SYSTEM_ROLES = {
    "org_admin": ["users.manage", "users.view", "memberships.manage",
                  "sites.write", "sites.read", "meters.write", "meters.read",
                  "readings.write", "readings.read"],
    "facility_manager": ["users.view", "sites.write", "sites.read",
                          "meters.write", "meters.read",
                          "readings.write", "readings.read"],
    "auditor": ["users.view", "sites.read", "meters.read", "readings.read"],
    "executive_viewer": ["sites.read", "meters.read", "readings.read"],
}
```

**Step 4: Run test to verify it passes**
Run: `pytest tests/integration/test_seed_m1_permissions.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: seed Modulo 1 permissions (sites/meters/readings) and grant to system roles"`

---

### Task 2: Confirm no new model needs `AUDITED_EXCLUDE`

**Files:**
- Test: `backend/tests/test_audit_exclude_coverage.py`

This is a documentation-as-test task: every model this plan adds (`Region`, `Site`,
`UtilityAccount`, `Meter`, `DataSource`, `File`, `IngestionBatch`, `MeterReading`) has a single
`id` primary key column (confirmed by design in this plan), so none need the composite-PK
exclusion `RolePermission` needed. This test pins that fact so a future refactor that changes a
primary key gets caught immediately instead of crashing audit inserts in production.

**Step 1: Write the failing test**
```python
# backend/tests/test_audit_exclude_coverage.py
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
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/test_audit_exclude_coverage.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.models.region'` (none of these
models exist yet). Leave this test red until Task 63 lands, then it goes green with zero further
changes — it is a pure regression guard, not new production code.

**Step 3-5:** No implementation in this task. Re-run after Task 63 (Step 4 below) to confirm PASS,
then commit as part of Task 63's commit (noted there).

---

### Task 3: `Region` model

**Files:**
- Create: `backend/app/models/region.py`
- Modify: `backend/app/models/__init__.py`
- Test: `backend/tests/test_models_region.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_models_region.py
def test_regions_table_has_expected_columns():
    from app.models.region import Region
    cols = {c.name for c in Region.__table__.columns}
    assert {"id", "organization_id", "name", "parent_region_id",
            "created_at", "updated_at"} <= cols
    assert Region.__table__.c.organization_id.nullable is False
    assert Region.__table__.c.name.nullable is False
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/test_models_region.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.models.region'`

**Step 3: Write minimal implementation**
```python
# backend/app/models/region.py
import uuid
from datetime import datetime
from sqlalchemy import DateTime, ForeignKey, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column
from app.models.base import Base


class Region(Base):
    __tablename__ = "regions"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True,
                                           server_default=func.gen_random_uuid())
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False)
    name: Mapped[str] = mapped_column(nullable=False)
    parent_region_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("regions.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                  server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                  server_default=func.now(),
                                                  onupdate=func.now(), nullable=False)
```
```python
# backend/app/models/__init__.py (append)
from app.models.region import Region  # noqa: F401
```

**Step 4: Run test to verify it passes**
Run: `pytest tests/test_models_region.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add Region model"`

---

### Task 4: Migration `0012_create_regions`

**Files:**
- Create: `backend/migrations/versions/0012_create_regions.py`
- Test: `backend/tests/integration/test_migration_regions.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_migration_regions.py
import uuid
import pytest
from sqlalchemy import text
from app.db import engine


@pytest.mark.asyncio
async def test_regions_table_exists_with_self_referencing_fk():
    async with engine.begin() as conn:
        exists = (await conn.execute(text("SELECT to_regclass('regions')"))).scalar()
        assert exists is not None

        org_id = (await conn.execute(text(
            f"INSERT INTO organizations (name) VALUES ('Region Migration Org {uuid.uuid4()}') "
            "RETURNING id"))).scalar()
        parent_id = (await conn.execute(text(
            "INSERT INTO regions (organization_id, name) VALUES (:o, 'North') RETURNING id"),
            {"o": org_id})).scalar()
        child_id = (await conn.execute(text(
            "INSERT INTO regions (organization_id, name, parent_region_id) "
            "VALUES (:o, 'North-East', :p) RETURNING id"),
            {"o": org_id, "p": parent_id})).scalar()
        assert child_id is not None
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_migration_regions.py -q`
Expected: FAIL — `to_regclass('regions')` is `None`.

**Step 3: Write minimal implementation**
```python
# backend/migrations/versions/0012_create_regions.py
"""create regions"""
from alembic import op
import sqlalchemy as sa

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "regions",
        sa.Column("id", sa.dialects.postgresql.UUID(as_uuid=True), primary_key=True,
                   server_default=sa.text("gen_random_uuid()")),
        sa.Column("organization_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("name", sa.Text, nullable=False),
        sa.Column("parent_region_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("regions.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                   server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False,
                   server_default=sa.text("now()")),
    )


def downgrade() -> None:
    op.drop_table("regions")
```

**Step 4: Run to verify it passes**
Run: `alembic upgrade head && pytest tests/integration/test_migration_regions.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add regions migration"`

---

### Task 5: Migration `0013_rls_regions`

**Files:**
- Create: `backend/migrations/versions/0013_rls_regions.py`
- Test: `backend/tests/integration/test_rls_regions.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_rls_regions.py
import uuid
import pytest
from sqlalchemy import text
from app.db import tenant_scoped_session


@pytest.mark.asyncio
async def test_org_a_cannot_read_org_b_region():
    suffix = uuid.uuid4()
    async for session in tenant_scoped_session(None):
        rows = (await session.execute(text(
            "INSERT INTO organizations (name) VALUES "
            f"('Region Iso A {suffix}'), ('Region Iso B {suffix}') RETURNING id, name"
        ))).all()
        await session.commit()
    by_name = {name: str(oid) for oid, name in rows}
    org_a_id = by_name[f"Region Iso A {suffix}"]
    org_b_id = by_name[f"Region Iso B {suffix}"]

    async for session in tenant_scoped_session(org_a_id):
        region_id = (await session.execute(text(
            "INSERT INTO regions (organization_id, name) VALUES (:o, 'Iso Region') RETURNING id"),
            {"o": org_a_id})).scalar()
        await session.commit()

    async for session in tenant_scoped_session(org_b_id):
        result = await session.execute(text("SELECT id FROM regions WHERE id = :r"), {"r": region_id})
        assert result.first() is None
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_rls_regions.py -q`
Expected: FAIL — without RLS, `voltai_app` sees the row regardless of `app.current_org`.

**Step 3: Write minimal implementation**
```python
# backend/migrations/versions/0013_rls_regions.py
"""enable row-level security on regions"""
from alembic import op

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE regions ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE regions FORCE ROW LEVEL SECURITY")
    op.execute("""
        CREATE POLICY regions_isolation ON regions
        USING (organization_id = NULLIF(current_setting('app.current_org', true), '')::uuid)
    """)


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS regions_isolation ON regions")
    op.execute("ALTER TABLE regions DISABLE ROW LEVEL SECURITY")
```

**Step 4: Run to verify it passes**
Run: `alembic upgrade head && pytest tests/integration/test_rls_regions.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: enable RLS isolation policy on regions"`

---

### Task 6: `POST /regions` route

**Files:**
- Create: `backend/app/api/routes_regions.py`
- Modify: `backend/app/main.py`
- Test: `backend/tests/integration/test_regions_route.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_regions_route.py
import uuid
import pytest
from httpx import ASGITransport, AsyncClient
from fakeredis.aioredis import FakeRedis
from sqlalchemy import select
from app.main import app
from app.auth import dependencies
from app.auth.session import SessionStore
from app.auth.cookies import sign_session_id, COOKIE_NAME
from app.db import AsyncSessionLocal
from app.seed import seed_all, DEMO_USER_EMAIL
from app.models.user import User
from app.models.membership import Membership


async def _admin_cookie(monkeypatch):
    async with AsyncSessionLocal() as session:
        await seed_all(session)
        await session.commit()
        admin = (await session.execute(select(User).where(User.email == DEMO_USER_EMAIL))).scalar_one()
        membership = (await session.execute(
            select(Membership).where(Membership.user_id == admin.id))).scalar_one()
    fake = FakeRedis()
    monkeypatch.setattr(dependencies, "get_redis", lambda: fake)
    store = SessionStore(fake)
    session_id = await store.create(
        {"user_id": str(admin.id), "organization_id": str(membership.organization_id)})
    return sign_session_id(session_id), str(membership.organization_id)


@pytest.mark.asyncio
async def test_post_regions_creates_region_scoped_to_session_org(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    name = f"Southeast {uuid.uuid4()}"
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post("/regions", json={"name": name}, cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 201
    body = resp.json()
    assert body["name"] == name
    assert body["organization_id"] == org_id
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_regions_route.py -q`
Expected: FAIL with `404 Not Found` (route doesn't exist yet).

**Step 3: Write minimal implementation**
```python
# backend/app/api/routes_regions.py
import uuid
from fastapi import APIRouter, Depends, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.auth.dependencies import require_permission
from app.db import get_db_for_session
from app.models.region import Region

router = APIRouter(tags=["regions"])


class RegionWriteRequest(BaseModel):
    name: str
    parent_region_id: uuid.UUID | None = None
    organization_id: uuid.UUID | None = None  # accepted but always ignored server-side


def _region_to_dict(region: Region) -> dict:
    return {
        "id": str(region.id),
        "organization_id": str(region.organization_id),
        "name": region.name,
        "parent_region_id": str(region.parent_region_id) if region.parent_region_id else None,
    }


@router.post("/regions", status_code=status.HTTP_201_CREATED)
async def create_region(
    payload: RegionWriteRequest,
    session: dict = Depends(require_permission("sites.write")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    region = Region(organization_id=organization_id, name=payload.name,
                     parent_region_id=payload.parent_region_id)
    db.add(region)
    await db.commit()
    return _region_to_dict(region)


@router.get("/regions")
async def list_regions(
    session: dict = Depends(require_permission("sites.read")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    rows = (await db.execute(
        select(Region).where(Region.organization_id == organization_id)
    )).scalars().all()
    return [_region_to_dict(r) for r in rows]
```
```python
# backend/app/main.py
from fastapi import FastAPI
from app.api.routes_health import router as health_router
from app.api.routes_auth import router as auth_router
from app.api.routes_memberships import router as memberships_router
from app.api.routes_regions import router as regions_router


def create_app() -> FastAPI:
    application = FastAPI(title="VoltAI Enterprise API")
    application.include_router(health_router)
    application.include_router(auth_router)
    application.include_router(memberships_router)
    application.include_router(regions_router)
    return application


app = create_app()
```

**Step 4: Run test to verify it passes**
Run: `pytest tests/integration/test_regions_route.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add POST/GET /regions routes"`

---

### Task 7: `GET /regions` isolation at the HTTP layer

**Files:**
- Modify: `backend/tests/integration/test_regions_route.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_regions_route.py (append)
from app.models.organization import Organization
from app.models.role import Role


@pytest.mark.asyncio
async def test_get_regions_does_not_leak_other_orgs_regions(monkeypatch):
    cookie, org_a_id = await _admin_cookie(monkeypatch)
    suffix = uuid.uuid4()

    async with AsyncSessionLocal() as session:
        org_b = Organization(name=f"Region Route Iso B {suffix}")
        session.add(org_b)
        await session.flush()
        role_b = Role(organization_id=org_b.id, name="org_admin_b", is_system_role=False)
        session.add(role_b)
        await session.flush()
        user_b = User(email=f"region-iso-b-{suffix}@test.local")
        session.add(user_b)
        await session.flush()
        membership_b = Membership(organization_id=org_b.id, user_id=user_b.id, role_id=role_b.id,
                                   status="active")
        session.add(membership_b)
        await session.commit()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        created = await client.post("/regions", json={"name": f"Org A Only {suffix}"},
                                     cookies={COOKIE_NAME: cookie})
        assert created.status_code == 201
        region_a_name = created.json()["name"]

        fake = FakeRedis()
        monkeypatch.setattr(dependencies, "get_redis", lambda: fake)
        store = SessionStore(fake)
        session_id_b = await store.create(
            {"user_id": str(user_b.id), "organization_id": str(org_b.id)})
        cookie_b = sign_session_id(session_id_b)

        resp_b = await client.get("/regions", cookies={COOKIE_NAME: cookie_b})
    assert resp_b.status_code == 200
    names_visible_to_b = {r["name"] for r in resp_b.json()}
    assert region_a_name not in names_visible_to_b
```
Note: `role_b` here has no permissions granted, but the test only exercises `GET /regions` which
`require_permission("sites.read")` would normally reject with 403 for a bare custom role — to keep
this test focused on *data* isolation (not RBAC, which is already covered by Fase 2's
`require_permission` tests), grant `sites.read` to `role_b` via a `RolePermission` insert before
the final request. Add this import and insert:
```python
from app.models.permission import Permission
from app.models.role_permission import RolePermission
```
and, right after `await session.flush()` for `role_b` above, insert:
```python
        sites_read = (await session.execute(
            select(Permission).where(Permission.code == "sites.read"))).scalar_one()
        session.add(RolePermission(role_id=role_b.id, permission_id=sites_read.id))
```
(`Permission`/`select` are already imported at the top of this test module from Task 6.)

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_regions_route.py::test_get_regions_does_not_leak_other_orgs_regions -q`
Expected: PASS already (Task 5's RLS + Task 6's org-scoped query already satisfy this) — run it now
to confirm it's green, then keep it permanently as this phase's HTTP-level isolation proof for
`regions`, per the phase-advance criterion.

**Step 3-5:** No new implementation.
Run: `pytest tests/integration/test_regions_route.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "test: add HTTP-level cross-org isolation test for GET /regions"`

---

### Task 8: `Site` model

**Files:**
- Create: `backend/app/models/site.py`
- Modify: `backend/app/models/__init__.py`
- Test: `backend/tests/test_models_site.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_models_site.py
def test_sites_table_has_expected_columns_and_check_constraints():
    from app.models.site import Site
    cols = {c.name for c in Site.__table__.columns}
    assert {"id", "organization_id", "region_id", "name", "type", "address", "area_m2",
            "occupancy_profile", "operating_hours", "status", "authorized_demand_kw",
            "created_at", "updated_at"} <= cols
    assert Site.__table__.c.organization_id.nullable is False
    assert Site.__table__.c.area_m2.nullable is False
    constraint_names = {c.name for c in Site.__table__.constraints}
    assert "ck_sites_area_m2_positive" in constraint_names
    assert "ck_sites_authorized_demand_kw_positive" in constraint_names
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/test_models_site.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.models.site'`

**Step 3: Write minimal implementation**
```python
# backend/app/models/site.py
import uuid
from datetime import datetime
from decimal import Decimal
from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Numeric, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column
from app.models.base import Base


class Site(Base):
    __tablename__ = "sites"
    __table_args__ = (
        CheckConstraint("area_m2 > 0", name="ck_sites_area_m2_positive"),
        CheckConstraint(
            "authorized_demand_kw IS NULL OR authorized_demand_kw > 0",
            name="ck_sites_authorized_demand_kw_positive",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True,
                                           server_default=func.gen_random_uuid())
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False)
    region_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("regions.id"), nullable=True)
    name: Mapped[str] = mapped_column(nullable=False)
    type: Mapped[str] = mapped_column(nullable=False, server_default="other")
    address: Mapped[str | None] = mapped_column(Text, nullable=True)
    area_m2: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    occupancy_profile: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    operating_hours: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    status: Mapped[str] = mapped_column(nullable=False, server_default="active")
    authorized_demand_kw: Mapped[Decimal | None] = mapped_column(Numeric(10, 3), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                  server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                  server_default=func.now(),
                                                  onupdate=func.now(), nullable=False)
```
```python
# backend/app/models/__init__.py (append)
from app.models.site import Site  # noqa: F401
```

**Step 4: Run test to verify it passes**
Run: `pytest tests/test_models_site.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add Site model with area/demand CHECK constraints"`

---

### Task 9: Migration `0014_create_sites`

**Files:**
- Create: `backend/migrations/versions/0014_create_sites.py`
- Test: `backend/tests/integration/test_migration_sites.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_migration_sites.py
import uuid
import pytest
from sqlalchemy import text
from app.db import engine


@pytest.mark.asyncio
async def test_sites_table_rejects_non_positive_area():
    async with engine.begin() as conn:
        org_id = (await conn.execute(text(
            f"INSERT INTO organizations (name) VALUES ('Site Migration Org {uuid.uuid4()}') "
            "RETURNING id"))).scalar()
        with pytest.raises(Exception):
            await conn.execute(text(
                "INSERT INTO sites (organization_id, name, area_m2) VALUES (:o, 'Bad Site', 0)"),
                {"o": org_id})


@pytest.mark.asyncio
async def test_sites_table_rejects_non_positive_authorized_demand_when_present():
    async with engine.begin() as conn:
        org_id = (await conn.execute(text(
            f"INSERT INTO organizations (name) VALUES ('Site Migration Org 2 {uuid.uuid4()}') "
            "RETURNING id"))).scalar()
        with pytest.raises(Exception):
            await conn.execute(text(
                "INSERT INTO sites (organization_id, name, area_m2, authorized_demand_kw) "
                "VALUES (:o, 'Bad Demand Site', 100, -5)"),
                {"o": org_id})


@pytest.mark.asyncio
async def test_sites_table_accepts_valid_row_without_region():
    async with engine.begin() as conn:
        org_id = (await conn.execute(text(
            f"INSERT INTO organizations (name) VALUES ('Site Migration Org 3 {uuid.uuid4()}') "
            "RETURNING id"))).scalar()
        site_id = (await conn.execute(text(
            "INSERT INTO sites (organization_id, name, area_m2) VALUES (:o, 'Good Site', 250.5) "
            "RETURNING id"), {"o": org_id})).scalar()
        assert site_id is not None
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_migration_sites.py -q`
Expected: FAIL with `UndefinedTable: relation "sites" does not exist`

**Step 3: Write minimal implementation**
```python
# backend/migrations/versions/0014_create_sites.py
"""create sites"""
from alembic import op
import sqlalchemy as sa

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "sites",
        sa.Column("id", sa.dialects.postgresql.UUID(as_uuid=True), primary_key=True,
                   server_default=sa.text("gen_random_uuid()")),
        sa.Column("organization_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("region_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("regions.id"), nullable=True),
        sa.Column("name", sa.Text, nullable=False),
        sa.Column("type", sa.Text, nullable=False, server_default="other"),
        sa.Column("address", sa.Text, nullable=True),
        sa.Column("area_m2", sa.Numeric(10, 2), nullable=False),
        sa.Column("occupancy_profile", sa.dialects.postgresql.JSONB, nullable=True),
        sa.Column("operating_hours", sa.dialects.postgresql.JSONB, nullable=True),
        sa.Column("status", sa.Text, nullable=False, server_default="active"),
        sa.Column("authorized_demand_kw", sa.Numeric(10, 3), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                   server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False,
                   server_default=sa.text("now()")),
        sa.CheckConstraint("area_m2 > 0", name="ck_sites_area_m2_positive"),
        sa.CheckConstraint(
            "authorized_demand_kw IS NULL OR authorized_demand_kw > 0",
            name="ck_sites_authorized_demand_kw_positive",
        ),
    )


def downgrade() -> None:
    op.drop_table("sites")
```

**Step 4: Run to verify it passes**
Run: `alembic upgrade head && pytest tests/integration/test_migration_sites.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add sites migration with area/demand CHECK constraints"`

---

### Task 10: Migration `0015_rls_sites`

**Files:**
- Create: `backend/migrations/versions/0015_rls_sites.py`
- Test: `backend/tests/integration/test_rls_sites.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_rls_sites.py
import uuid
import pytest
from sqlalchemy import text
from app.db import tenant_scoped_session


@pytest.mark.asyncio
async def test_org_a_cannot_read_org_b_site():
    suffix = uuid.uuid4()
    async for session in tenant_scoped_session(None):
        rows = (await session.execute(text(
            "INSERT INTO organizations (name) VALUES "
            f"('Site Iso A {suffix}'), ('Site Iso B {suffix}') RETURNING id, name"
        ))).all()
        await session.commit()
    by_name = {name: str(oid) for oid, name in rows}
    org_a_id = by_name[f"Site Iso A {suffix}"]
    org_b_id = by_name[f"Site Iso B {suffix}"]

    async for session in tenant_scoped_session(org_a_id):
        site_id = (await session.execute(text(
            "INSERT INTO sites (organization_id, name, area_m2) VALUES (:o, 'Iso Site', 100) "
            "RETURNING id"), {"o": org_a_id})).scalar()
        await session.commit()

    async for session in tenant_scoped_session(org_b_id):
        result = await session.execute(text("SELECT id FROM sites WHERE id = :s"), {"s": site_id})
        assert result.first() is None
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_rls_sites.py -q`
Expected: FAIL — row is visible cross-org without RLS.

**Step 3: Write minimal implementation**
```python
# backend/migrations/versions/0015_rls_sites.py
"""enable row-level security on sites"""
from alembic import op

revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE sites ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE sites FORCE ROW LEVEL SECURITY")
    op.execute("""
        CREATE POLICY sites_isolation ON sites
        USING (organization_id = NULLIF(current_setting('app.current_org', true), '')::uuid)
    """)


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS sites_isolation ON sites")
    op.execute("ALTER TABLE sites DISABLE ROW LEVEL SECURITY")
```

**Step 4: Run to verify it passes**
Run: `alembic upgrade head && pytest tests/integration/test_rls_sites.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: enable RLS isolation policy on sites"`

---

### Task 11: `SiteWriteRequest` API-level validation (area/demand)

**Files:**
- Create: `backend/app/api/routes_sites.py`
- Test: `backend/tests/test_routes_sites_validation.py`

This proves M1-1's "validação (área > 0, demanda autorizada > 0 quando informada)" at the **API**
layer (Pydantic, returns `422`), not only the DB `CHECK` constraint from Task 9 — the backlog
explicitly distinguishes "rejected in the API, not just the form" for M1-2's analogous rule, and
the same principle applies here.

**Step 1: Write the failing test**
```python
# backend/tests/test_routes_sites_validation.py
import pytest
from pydantic import ValidationError


def test_area_m2_must_be_positive():
    from app.api.routes_sites import SiteWriteRequest
    with pytest.raises(ValidationError):
        SiteWriteRequest(name="Bad", area_m2=0)
    with pytest.raises(ValidationError):
        SiteWriteRequest(name="Bad", area_m2=-10)


def test_authorized_demand_kw_must_be_positive_when_present():
    from app.api.routes_sites import SiteWriteRequest
    with pytest.raises(ValidationError):
        SiteWriteRequest(name="Bad", area_m2=100, authorized_demand_kw=0)
    # None (not informed) is allowed
    req = SiteWriteRequest(name="Good", area_m2=100, authorized_demand_kw=None)
    assert req.authorized_demand_kw is None
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/test_routes_sites_validation.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.api.routes_sites'`

**Step 3: Write minimal implementation**
```python
# backend/app/api/routes_sites.py
import uuid
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, field_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.auth.dependencies import require_permission
from app.db import get_db_for_session
from app.models.site import Site

router = APIRouter(tags=["sites"])


class SiteWriteRequest(BaseModel):
    name: str
    region_id: uuid.UUID | None = None
    type: str = "other"
    address: str | None = None
    area_m2: float
    authorized_demand_kw: float | None = None
    status: str = "active"
    organization_id: uuid.UUID | None = None  # accepted but always ignored server-side

    @field_validator("area_m2")
    @classmethod
    def area_must_be_positive(cls, v: float) -> float:
        if v <= 0:
            raise ValueError("area_m2 must be > 0")
        return v

    @field_validator("authorized_demand_kw")
    @classmethod
    def demand_must_be_positive_when_present(cls, v: float | None) -> float | None:
        if v is not None and v <= 0:
            raise ValueError("authorized_demand_kw must be > 0 when informed")
        return v
```

**Step 4: Run test to verify it passes**
Run: `pytest tests/test_routes_sites_validation.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add SiteWriteRequest with area/demand validation"`

---

### Task 12: `POST /sites` route

**Files:**
- Modify: `backend/app/api/routes_sites.py`
- Modify: `backend/app/main.py`
- Test: `backend/tests/integration/test_sites_route_create.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_sites_route_create.py
import uuid
import pytest
from httpx import ASGITransport, AsyncClient
from fakeredis.aioredis import FakeRedis
from sqlalchemy import select
from app.main import app
from app.auth import dependencies
from app.auth.session import SessionStore
from app.auth.cookies import sign_session_id, COOKIE_NAME
from app.db import AsyncSessionLocal
from app.seed import seed_all, DEMO_USER_EMAIL
from app.models.user import User
from app.models.membership import Membership


async def _admin_cookie(monkeypatch):
    async with AsyncSessionLocal() as session:
        await seed_all(session)
        await session.commit()
        admin = (await session.execute(select(User).where(User.email == DEMO_USER_EMAIL))).scalar_one()
        membership = (await session.execute(
            select(Membership).where(Membership.user_id == admin.id))).scalar_one()
    fake = FakeRedis()
    monkeypatch.setattr(dependencies, "get_redis", lambda: fake)
    store = SessionStore(fake)
    session_id = await store.create(
        {"user_id": str(admin.id), "organization_id": str(membership.organization_id)})
    return sign_session_id(session_id), str(membership.organization_id)


@pytest.mark.asyncio
async def test_post_sites_creates_site_scoped_to_session_org(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(
            "/sites",
            json={"name": f"Loja Centro {uuid.uuid4()}", "area_m2": 320.0,
                  "authorized_demand_kw": 75.0, "type": "retail"},
            cookies={COOKIE_NAME: cookie},
        )
    assert resp.status_code == 201
    body = resp.json()
    assert body["organization_id"] == org_id
    assert body["area_m2"] == "320.00" or body["area_m2"] == "320.0"


@pytest.mark.asyncio
async def test_post_sites_rejects_non_positive_area_with_422(monkeypatch):
    cookie, _ = await _admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(
            "/sites", json={"name": "Bad", "area_m2": 0}, cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_post_sites_ignores_client_supplied_organization_id(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    spoofed = "99999999-9999-9999-9999-999999999999"
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(
            "/sites",
            json={"name": f"Spoof Test {uuid.uuid4()}", "area_m2": 50, "organization_id": spoofed},
            cookies={COOKIE_NAME: cookie},
        )
    assert resp.status_code == 201
    assert resp.json()["organization_id"] == org_id
    assert resp.json()["organization_id"] != spoofed
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_sites_route_create.py -q`
Expected: FAIL with `404 Not Found` (no `/sites` route registered yet).

**Step 3: Write minimal implementation**
```python
# backend/app/api/routes_sites.py (append)
def _site_to_dict(site: Site) -> dict:
    return {
        "id": str(site.id),
        "organization_id": str(site.organization_id),
        "region_id": str(site.region_id) if site.region_id else None,
        "name": site.name,
        "type": site.type,
        "address": site.address,
        "area_m2": str(site.area_m2),
        "authorized_demand_kw": str(site.authorized_demand_kw) if site.authorized_demand_kw is not None else None,
        "status": site.status,
    }


@router.post("/sites", status_code=status.HTTP_201_CREATED)
async def create_site(
    payload: SiteWriteRequest,
    session: dict = Depends(require_permission("sites.write")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    site = Site(
        organization_id=organization_id, name=payload.name, region_id=payload.region_id,
        type=payload.type, address=payload.address, area_m2=payload.area_m2,
        authorized_demand_kw=payload.authorized_demand_kw, status=payload.status,
    )
    db.add(site)
    await db.commit()
    return _site_to_dict(site)
```
```python
# backend/app/main.py
from app.api.routes_sites import router as sites_router
# ... application.include_router(sites_router)
```

**Step 4: Run test to verify it passes**
Run: `pytest tests/integration/test_sites_route_create.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add POST /sites route with server-side org scoping"`

---

### Task 13: RLS-wiring regression test for `POST /sites`

**Files:**
- Create: `backend/tests/integration/test_sites_route_enforces_rls.py`

Guards against the exact `get_db`-vs-`get_db_for_session` regression fixed in `481df21`, for this
phase's primary write route — see Assumption 15.

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_sites_route_enforces_rls.py
import uuid
import pytest
from fastapi import Depends
from httpx import ASGITransport, AsyncClient
from fakeredis.aioredis import FakeRedis
from sqlalchemy import select, text
from app.main import app
from app.auth import dependencies
from app.auth.session import SessionStore
from app.auth.cookies import sign_session_id, COOKIE_NAME
from app.db import AsyncSessionLocal, get_db_for_session, tenant_scoped_session
from app.seed import seed_all, DEMO_USER_EMAIL
from app.models.user import User
from app.models.membership import Membership


@pytest.mark.asyncio
async def test_post_sites_route_is_wired_through_the_rls_enforced_voltai_app_session(monkeypatch):
    async with AsyncSessionLocal() as session:
        await seed_all(session)
        await session.commit()
        admin = (await session.execute(select(User).where(User.email == DEMO_USER_EMAIL))).scalar_one()
        membership = (await session.execute(
            select(Membership).where(Membership.user_id == admin.id))).scalar_one()

    fake = FakeRedis()
    monkeypatch.setattr(dependencies, "get_redis", lambda: fake)
    store = SessionStore(fake)
    session_id = await store.create(
        {"user_id": str(admin.id), "organization_id": str(membership.organization_id)})
    cookie = sign_session_id(session_id)

    observed_current_user = []

    async def spying_get_db_for_session(session: dict = Depends(dependencies.get_current_session)):
        async for db in tenant_scoped_session(session.get("organization_id")):
            row = await db.execute(text("SELECT current_user"))
            observed_current_user.append(row.scalar())
            yield db

    app.dependency_overrides[get_db_for_session] = spying_get_db_for_session
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.post(
                "/sites", json={"name": f"RLS Wiring {uuid.uuid4()}", "area_m2": 42},
                cookies={COOKIE_NAME: cookie},
            )
    finally:
        app.dependency_overrides.pop(get_db_for_session, None)

    assert resp.status_code == 201
    assert observed_current_user, (
        "get_db_for_session override was never invoked -- POST /sites is still wired to the "
        "plain, superuser-bound get_db instead of the RLS-enforced get_db_for_session"
    )
    assert all(user == "voltai_app" for user in observed_current_user)
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_sites_route_enforces_rls.py -q`
Expected: PASS already, since Task 12 already used `get_db_for_session` — run it now to confirm,
then keep it as the permanent regression guard (mirrors how Fase 2 only discovered the original bug
after the fact; this time the test exists from the start).

**Step 3-5:** No new implementation.
Run: `pytest tests/integration/test_sites_route_enforces_rls.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "test: guard POST /sites against the get_db/get_db_for_session regression"`

---

### Task 14: `GET /sites` (list, filter by `region_id`)

**Files:**
- Modify: `backend/app/api/routes_sites.py`
- Test: `backend/tests/integration/test_sites_route_list.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_sites_route_list.py
import uuid
import pytest
from httpx import ASGITransport, AsyncClient
from fakeredis.aioredis import FakeRedis
from sqlalchemy import select
from app.main import app
from app.auth import dependencies
from app.auth.session import SessionStore
from app.auth.cookies import sign_session_id, COOKIE_NAME
from app.db import AsyncSessionLocal
from app.seed import seed_all, DEMO_USER_EMAIL
from app.models.user import User
from app.models.membership import Membership


async def _admin_cookie(monkeypatch):
    async with AsyncSessionLocal() as session:
        await seed_all(session)
        await session.commit()
        admin = (await session.execute(select(User).where(User.email == DEMO_USER_EMAIL))).scalar_one()
        membership = (await session.execute(
            select(Membership).where(Membership.user_id == admin.id))).scalar_one()
    fake = FakeRedis()
    monkeypatch.setattr(dependencies, "get_redis", lambda: fake)
    store = SessionStore(fake)
    session_id = await store.create(
        {"user_id": str(admin.id), "organization_id": str(membership.organization_id)})
    return sign_session_id(session_id)


@pytest.mark.asyncio
async def test_get_sites_lists_only_session_orgs_sites_and_filters_by_region(monkeypatch):
    cookie = await _admin_cookie(monkeypatch)
    suffix = uuid.uuid4()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        region_resp = await client.post(
            "/regions", json={"name": f"Filter Region {suffix}"}, cookies={COOKIE_NAME: cookie})
        region_id = region_resp.json()["id"]

        await client.post("/sites", json={"name": f"In Region {suffix}", "area_m2": 10,
                                           "region_id": region_id}, cookies={COOKIE_NAME: cookie})
        await client.post("/sites", json={"name": f"No Region {suffix}", "area_m2": 20},
                           cookies={COOKIE_NAME: cookie})

        all_sites = await client.get("/sites", cookies={COOKIE_NAME: cookie})
        filtered = await client.get(f"/sites?region_id={region_id}", cookies={COOKIE_NAME: cookie})

    all_names = {s["name"] for s in all_sites.json()}
    assert f"In Region {suffix}" in all_names and f"No Region {suffix}" in all_names
    filtered_names = {s["name"] for s in filtered.json()}
    assert filtered_names == {f"In Region {suffix}"}
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_sites_route_list.py -q`
Expected: FAIL with `404 Not Found` on `GET /sites`.

**Step 3: Write minimal implementation**
```python
# backend/app/api/routes_sites.py (append)
@router.get("/sites")
async def list_sites(
    region_id: uuid.UUID | None = None,
    session: dict = Depends(require_permission("sites.read")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    query = select(Site).where(Site.organization_id == organization_id)
    if region_id is not None:
        query = query.where(Site.region_id == region_id)
    rows = (await db.execute(query)).scalars().all()
    return [_site_to_dict(s) for s in rows]
```

**Step 4: Run test to verify it passes**
Run: `pytest tests/integration/test_sites_route_list.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add GET /sites route with region_id filter"`

---

### Task 15: `GET /sites/{site_id}`

**Files:**
- Modify: `backend/app/api/routes_sites.py`
- Test: `backend/tests/integration/test_sites_route_detail.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_sites_route_detail.py
import uuid
import pytest
from httpx import ASGITransport, AsyncClient
from fakeredis.aioredis import FakeRedis
from sqlalchemy import select
from app.main import app
from app.auth import dependencies
from app.auth.session import SessionStore
from app.auth.cookies import sign_session_id, COOKIE_NAME
from app.db import AsyncSessionLocal
from app.seed import seed_all, DEMO_USER_EMAIL
from app.models.user import User
from app.models.membership import Membership


async def _admin_cookie(monkeypatch):
    async with AsyncSessionLocal() as session:
        await seed_all(session)
        await session.commit()
        admin = (await session.execute(select(User).where(User.email == DEMO_USER_EMAIL))).scalar_one()
        membership = (await session.execute(
            select(Membership).where(Membership.user_id == admin.id))).scalar_one()
    fake = FakeRedis()
    monkeypatch.setattr(dependencies, "get_redis", lambda: fake)
    store = SessionStore(fake)
    session_id = await store.create(
        {"user_id": str(admin.id), "organization_id": str(membership.organization_id)})
    return sign_session_id(session_id)


@pytest.mark.asyncio
async def test_get_site_by_id_returns_404_for_unknown_id(monkeypatch):
    cookie = await _admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get(f"/sites/{uuid.uuid4()}", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_get_site_by_id_returns_the_site(monkeypatch):
    cookie = await _admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        created = await client.post(
            "/sites", json={"name": f"Detail Site {uuid.uuid4()}", "area_m2": 99},
            cookies={COOKIE_NAME: cookie})
        site_id = created.json()["id"]
        resp = await client.get(f"/sites/{site_id}", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 200
    assert resp.json()["id"] == site_id
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_sites_route_detail.py -q`
Expected: FAIL with `404` for the wrong reason (route doesn't exist) on the "returns the site" test.

**Step 3: Write minimal implementation**
```python
# backend/app/api/routes_sites.py (append)
@router.get("/sites/{site_id}")
async def get_site(
    site_id: uuid.UUID,
    session: dict = Depends(require_permission("sites.read")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    site = (await db.execute(
        select(Site).where(Site.id == site_id, Site.organization_id == organization_id)
    )).scalar_one_or_none()
    if site is None:
        raise HTTPException(status_code=404, detail="site not found")
    return _site_to_dict(site)
```

**Step 4: Run test to verify it passes**
Run: `pytest tests/integration/test_sites_route_detail.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add GET /sites/{site_id} route"`

---

### Task 16: Cross-org HTTP isolation test — `GET /sites/{id}` → 404

**Files:**
- Modify: `backend/tests/integration/test_sites_route_detail.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_sites_route_detail.py (append)
from app.models.organization import Organization
from app.models.role import Role
from app.models.permission import Permission
from app.models.role_permission import RolePermission


@pytest.mark.asyncio
async def test_org_b_gets_404_reading_org_as_site(monkeypatch):
    cookie_a = await _admin_cookie(monkeypatch)
    suffix = uuid.uuid4()

    async with AsyncSessionLocal() as session:
        org_b = Organization(name=f"Site Detail Iso B {suffix}")
        session.add(org_b)
        await session.flush()
        role_b = Role(organization_id=org_b.id, name="site_reader_b", is_system_role=False)
        session.add(role_b)
        await session.flush()
        sites_read = (await session.execute(
            select(Permission).where(Permission.code == "sites.read"))).scalar_one()
        session.add(RolePermission(role_id=role_b.id, permission_id=sites_read.id))
        user_b = User(email=f"site-detail-iso-b-{suffix}@test.local")
        session.add(user_b)
        await session.flush()
        session.add(Membership(organization_id=org_b.id, user_id=user_b.id, role_id=role_b.id,
                                status="active"))
        await session.commit()

    fake = FakeRedis()
    monkeypatch.setattr(dependencies, "get_redis", lambda: fake)
    store = SessionStore(fake)
    session_id_b = await store.create({"user_id": str(user_b.id), "organization_id": str(org_b.id)})
    cookie_b = sign_session_id(session_id_b)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        created = await client.post(
            "/sites", json={"name": f"Org A Secret Site {suffix}", "area_m2": 10},
            cookies={COOKIE_NAME: cookie_a})
        site_id = created.json()["id"]

        resp_b = await client.get(f"/sites/{site_id}", cookies={COOKIE_NAME: cookie_b})
    assert resp_b.status_code == 404
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_sites_route_detail.py::test_org_b_gets_404_reading_org_as_site -q`
Expected: PASS already (Task 10's RLS + Task 15's org-scoped query already enforce this) — run it
now to confirm green, then keep as the permanent HTTP-level cross-org regression test for `sites`
required by the phase-advance criterion.

**Step 3-5:** No new implementation.
Run: `pytest tests/integration/test_sites_route_detail.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "test: add cross-org 404 isolation test for GET /sites/{id}"`

---

### Task 17: `PATCH /sites/{site_id}`

**Files:**
- Modify: `backend/app/api/routes_sites.py`
- Test: `backend/tests/integration/test_sites_route_update.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_sites_route_update.py
import uuid
import pytest
from httpx import ASGITransport, AsyncClient
from fakeredis.aioredis import FakeRedis
from sqlalchemy import select
from app.main import app
from app.auth import dependencies
from app.auth.session import SessionStore
from app.auth.cookies import sign_session_id, COOKIE_NAME
from app.db import AsyncSessionLocal
from app.seed import seed_all, DEMO_USER_EMAIL
from app.models.user import User
from app.models.membership import Membership


async def _admin_cookie(monkeypatch):
    async with AsyncSessionLocal() as session:
        await seed_all(session)
        await session.commit()
        admin = (await session.execute(select(User).where(User.email == DEMO_USER_EMAIL))).scalar_one()
        membership = (await session.execute(
            select(Membership).where(Membership.user_id == admin.id))).scalar_one()
    fake = FakeRedis()
    monkeypatch.setattr(dependencies, "get_redis", lambda: fake)
    store = SessionStore(fake)
    session_id = await store.create(
        {"user_id": str(admin.id), "organization_id": str(membership.organization_id)})
    return sign_session_id(session_id)


@pytest.mark.asyncio
async def test_patch_site_updates_status_to_inactive(monkeypatch):
    cookie = await _admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        created = await client.post(
            "/sites", json={"name": f"Patch Site {uuid.uuid4()}", "area_m2": 10},
            cookies={COOKIE_NAME: cookie})
        site_id = created.json()["id"]
        resp = await client.patch(f"/sites/{site_id}", json={"status": "inactive"},
                                   cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 200
    assert resp.json()["status"] == "inactive"


@pytest.mark.asyncio
async def test_patch_site_rejects_non_positive_area_with_422(monkeypatch):
    cookie = await _admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        created = await client.post(
            "/sites", json={"name": f"Patch Site 2 {uuid.uuid4()}", "area_m2": 10},
            cookies={COOKIE_NAME: cookie})
        site_id = created.json()["id"]
        resp = await client.patch(f"/sites/{site_id}", json={"area_m2": -1},
                                   cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 422
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_sites_route_update.py -q`
Expected: FAIL with `405 Method Not Allowed` (no PATCH route yet).

**Step 3: Write minimal implementation**
```python
# backend/app/api/routes_sites.py (append)
class SiteUpdateRequest(BaseModel):
    name: str | None = None
    region_id: uuid.UUID | None = None
    type: str | None = None
    address: str | None = None
    area_m2: float | None = None
    authorized_demand_kw: float | None = None
    status: str | None = None

    @field_validator("area_m2")
    @classmethod
    def area_must_be_positive(cls, v: float | None) -> float | None:
        if v is not None and v <= 0:
            raise ValueError("area_m2 must be > 0")
        return v

    @field_validator("authorized_demand_kw")
    @classmethod
    def demand_must_be_positive_when_present(cls, v: float | None) -> float | None:
        if v is not None and v <= 0:
            raise ValueError("authorized_demand_kw must be > 0 when informed")
        return v


@router.patch("/sites/{site_id}")
async def update_site(
    site_id: uuid.UUID,
    payload: SiteUpdateRequest,
    session: dict = Depends(require_permission("sites.write")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    site = (await db.execute(
        select(Site).where(Site.id == site_id, Site.organization_id == organization_id)
    )).scalar_one_or_none()
    if site is None:
        raise HTTPException(status_code=404, detail="site not found")
    for field_name, value in payload.model_dump(exclude_unset=True).items():
        setattr(site, field_name, value)
    await db.commit()
    return _site_to_dict(site)
```

**Step 4: Run test to verify it passes**
Run: `pytest tests/integration/test_sites_route_update.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add PATCH /sites/{site_id} route"`

---

### Task 18: Cross-org HTTP isolation test — `PATCH /sites/{id}` → 404

**Files:**
- Modify: `backend/tests/integration/test_sites_route_update.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_sites_route_update.py (append)
from app.models.organization import Organization
from app.models.role import Role
from app.models.permission import Permission
from app.models.role_permission import RolePermission


@pytest.mark.asyncio
async def test_org_b_gets_404_patching_org_as_site(monkeypatch):
    cookie_a = await _admin_cookie(monkeypatch)
    suffix = uuid.uuid4()

    async with AsyncSessionLocal() as session:
        org_b = Organization(name=f"Site Patch Iso B {suffix}")
        session.add(org_b)
        await session.flush()
        role_b = Role(organization_id=org_b.id, name="site_writer_b", is_system_role=False)
        session.add(role_b)
        await session.flush()
        sites_write = (await session.execute(
            select(Permission).where(Permission.code == "sites.write"))).scalar_one()
        session.add(RolePermission(role_id=role_b.id, permission_id=sites_write.id))
        user_b = User(email=f"site-patch-iso-b-{suffix}@test.local")
        session.add(user_b)
        await session.flush()
        session.add(Membership(organization_id=org_b.id, user_id=user_b.id, role_id=role_b.id,
                                status="active"))
        await session.commit()

    fake = FakeRedis()
    monkeypatch.setattr(dependencies, "get_redis", lambda: fake)
    store = SessionStore(fake)
    session_id_b = await store.create({"user_id": str(user_b.id), "organization_id": str(org_b.id)})
    cookie_b = sign_session_id(session_id_b)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        created = await client.post(
            "/sites", json={"name": f"Org A Patch Target {suffix}", "area_m2": 10},
            cookies={COOKIE_NAME: cookie_a})
        site_id = created.json()["id"]

        resp_b = await client.patch(f"/sites/{site_id}", json={"status": "inactive"},
                                     cookies={COOKIE_NAME: cookie_b})
    assert resp_b.status_code == 404
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_sites_route_update.py::test_org_b_gets_404_patching_org_as_site -q`
Expected: PASS already — run to confirm, then keep as the permanent write-side cross-org regression
test for `sites`.

**Step 3-5:** No new implementation.
Run: `pytest tests/integration/test_sites_route_update.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "test: add cross-org 404 isolation test for PATCH /sites/{id}"`

---

### Task 19: Frontend test runner (Vitest + RTL + jsdom)

**Files:**
- Modify: `frontend/package.json`
- Create: `frontend/vitest.config.ts`
- Create: `frontend/vitest.setup.ts`
- Test: `frontend/app/sanity.test.tsx`

**Step 1: Write the failing test**
```tsx
// frontend/app/sanity.test.tsx
import { describe, it, expect } from "vitest";
import { render, screen } from "@testing-library/react";
import Home from "./page";

describe("sanity", () => {
  it("renders the placeholder home page", () => {
    render(<Home />);
    expect(screen.getByText("VoltAI Enterprise")).toBeInTheDocument();
  });
});
```

**Step 2: Run test to verify it fails**
Run: `cd frontend && npm test`
Expected: FAIL — `vitest`/`test` script doesn't exist yet (`npm error Missing script: "test"`).

**Step 3: Write minimal implementation**
```json
// frontend/package.json
{
  "name": "voltai-web",
  "private": true,
  "scripts": {
    "dev": "next dev",
    "build": "next build",
    "start": "next start",
    "test": "vitest run"
  },
  "dependencies": { "next": "15.5.29", "react": "18.3.1", "react-dom": "18.3.1" },
  "devDependencies": {
    "typescript": "5.6.2",
    "@types/node": "20.16.5",
    "@types/react": "18.3.5",
    "vitest": "2.1.4",
    "@testing-library/react": "16.0.1",
    "@testing-library/jest-dom": "6.6.2",
    "jsdom": "25.0.1"
  }
}
```
```ts
// frontend/vitest.config.ts
import { defineConfig } from "vitest/config";

export default defineConfig({
  test: {
    environment: "jsdom",
    setupFiles: ["./vitest.setup.ts"],
    globals: true,
  },
});
```
```ts
// frontend/vitest.setup.ts
import "@testing-library/jest-dom/vitest";
```

**Step 4: Run test to verify it passes**
Run: `cd frontend && npm install && npm test`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add Vitest + React Testing Library frontend test runner"`

---

### Task 20: `frontend/lib/api.ts` fetch wrapper

**Files:**
- Create: `frontend/lib/api.ts`
- Test: `frontend/lib/api.test.ts`

**Step 1: Write the failing test**
```ts
// frontend/lib/api.test.ts
import { describe, it, expect, vi, afterEach } from "vitest";
import { apiFetch } from "./api";

afterEach(() => {
  vi.restoreAllMocks();
});

describe("apiFetch", () => {
  it("sends credentials and the given method/body to the API base URL", async () => {
    const mockFetch = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ ok: true }), { status: 200 })
    );
    vi.stubGlobal("fetch", mockFetch);

    const result = await apiFetch("/sites", { method: "POST", json: { name: "X" } });

    expect(mockFetch).toHaveBeenCalledWith(
      "http://localhost:8000/sites",
      expect.objectContaining({
        method: "POST",
        credentials: "include",
        body: JSON.stringify({ name: "X" }),
      })
    );
    expect(result).toEqual({ ok: true });
  });

  it("throws with the response status when the API returns an error", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(new Response(JSON.stringify({ detail: "nope" }), { status: 422 }))
    );
    await expect(apiFetch("/sites", { method: "POST", json: {} })).rejects.toThrow("422");
  });
});
```

**Step 2: Run test to verify it fails**
Run: `cd frontend && npm test -- lib/api.test.ts`
Expected: FAIL with `Cannot find module './api'`

**Step 3: Write minimal implementation**
```ts
// frontend/lib/api.ts
const API_BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";

export interface ApiFetchOptions {
  method?: string;
  json?: unknown;
  body?: BodyInit;
  headers?: Record<string, string>;
}

export async function apiFetch<T = unknown>(path: string, options: ApiFetchOptions = {}): Promise<T> {
  const { method = "GET", json, body, headers = {} } = options;
  const init: RequestInit = {
    method,
    credentials: "include",
    headers: json !== undefined ? { "Content-Type": "application/json", ...headers } : headers,
  };
  if (json !== undefined) {
    init.body = JSON.stringify(json);
  } else if (body !== undefined) {
    init.body = body;
  }

  const response = await fetch(`${API_BASE_URL}${path}`, init);
  if (!response.ok) {
    const text = await response.text();
    throw new Error(`API request to ${path} failed with ${response.status}: ${text}`);
  }
  if (response.status === 204) {
    return undefined as T;
  }
  return (await response.json()) as T;
}
```

**Step 4: Run test to verify it passes**
Run: `cd frontend && npm test -- lib/api.test.ts`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add apiFetch wrapper with credentials and JSON handling"`

---

### Task 21: `frontend/lib/sites.ts` API functions

**Files:**
- Create: `frontend/lib/sites.ts`
- Test: `frontend/lib/sites.test.ts`

**Step 1: Write the failing test**
```ts
// frontend/lib/sites.test.ts
import { describe, it, expect, vi, afterEach } from "vitest";
import * as api from "./api";
import { listSites, getSite, createSite, updateSite, listRegions, createRegion } from "./sites";

afterEach(() => vi.restoreAllMocks());

describe("sites API functions", () => {
  it("createSite posts to /sites", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ id: "1" });
    await createSite({ name: "A", area_m2: 10 });
    expect(spy).toHaveBeenCalledWith("/sites", { method: "POST", json: { name: "A", area_m2: 10 } });
  });

  it("listSites gets /sites with optional region filter", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue([]);
    await listSites("region-1");
    expect(spy).toHaveBeenCalledWith("/sites?region_id=region-1");
  });

  it("getSite gets /sites/{id}", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ id: "1" });
    await getSite("1");
    expect(spy).toHaveBeenCalledWith("/sites/1");
  });

  it("updateSite patches /sites/{id}", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ id: "1" });
    await updateSite("1", { status: "inactive" });
    expect(spy).toHaveBeenCalledWith("/sites/1", { method: "PATCH", json: { status: "inactive" } });
  });

  it("listRegions gets /regions", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue([]);
    await listRegions();
    expect(spy).toHaveBeenCalledWith("/regions");
  });

  it("createRegion posts to /regions", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ id: "r1" });
    await createRegion({ name: "North" });
    expect(spy).toHaveBeenCalledWith("/regions", { method: "POST", json: { name: "North" } });
  });
});
```

**Step 2: Run test to verify it fails**
Run: `cd frontend && npm test -- lib/sites.test.ts`
Expected: FAIL with `Cannot find module './sites'`

**Step 3: Write minimal implementation**
```ts
// frontend/lib/sites.ts
import { apiFetch } from "./api";

export interface Site {
  id: string;
  organization_id: string;
  region_id: string | null;
  name: string;
  type: string;
  address: string | null;
  area_m2: string;
  authorized_demand_kw: string | null;
  status: string;
}

export interface SiteWritePayload {
  name: string;
  area_m2: number;
  region_id?: string;
  type?: string;
  address?: string;
  authorized_demand_kw?: number;
  status?: string;
}

export interface Region {
  id: string;
  organization_id: string;
  name: string;
  parent_region_id: string | null;
}

export function listSites(regionId?: string): Promise<Site[]> {
  return apiFetch<Site[]>(regionId ? `/sites?region_id=${regionId}` : "/sites");
}

export function getSite(id: string): Promise<Site> {
  return apiFetch<Site>(`/sites/${id}`);
}

export function createSite(payload: SiteWritePayload): Promise<Site> {
  return apiFetch<Site>("/sites", { method: "POST", json: payload });
}

export function updateSite(id: string, payload: Partial<SiteWritePayload>): Promise<Site> {
  return apiFetch<Site>(`/sites/${id}`, { method: "PATCH", json: payload });
}

export function listRegions(): Promise<Region[]> {
  return apiFetch<Region[]>("/regions");
}

export function createRegion(payload: { name: string; parent_region_id?: string }): Promise<Region> {
  return apiFetch<Region>("/regions", { method: "POST", json: payload });
}
```

**Step 4: Run test to verify it passes**
Run: `cd frontend && npm test -- lib/sites.test.ts`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add sites/regions frontend API client functions"`

---

### Task 22: Tela 5 — `SiteForm` component

**Files:**
- Create: `frontend/components/SiteForm.tsx`
- Test: `frontend/components/SiteForm.test.tsx`

**Step 1: Write the failing test**
```tsx
// frontend/components/SiteForm.test.tsx
import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import * as sitesApi from "../lib/sites";
import { SiteForm } from "./SiteForm";

afterEach(() => vi.restoreAllMocks());

describe("SiteForm", () => {
  it("submits name and area_m2 to createSite and calls onCreated", async () => {
    const createSpy = vi.spyOn(sitesApi, "createSite").mockResolvedValue({
      id: "s1", organization_id: "o1", region_id: null, name: "Loja", type: "retail",
      address: null, area_m2: "100", authorized_demand_kw: null, status: "active",
    });
    vi.spyOn(sitesApi, "listRegions").mockResolvedValue([]);
    const onCreated = vi.fn();

    render(<SiteForm onCreated={onCreated} />);

    fireEvent.change(screen.getByLabelText("Nome"), { target: { value: "Loja" } });
    fireEvent.change(screen.getByLabelText("Área (m²)"), { target: { value: "100" } });
    fireEvent.click(screen.getByRole("button", { name: "Salvar unidade" }));

    await waitFor(() => expect(createSpy).toHaveBeenCalledWith(
      expect.objectContaining({ name: "Loja", area_m2: 100 })
    ));
    expect(onCreated).toHaveBeenCalledWith(expect.objectContaining({ id: "s1" }));
  });

  it("shows a validation message and does not call createSite when area_m2 is not positive", async () => {
    const createSpy = vi.spyOn(sitesApi, "createSite");
    vi.spyOn(sitesApi, "listRegions").mockResolvedValue([]);

    render(<SiteForm onCreated={vi.fn()} />);
    fireEvent.change(screen.getByLabelText("Nome"), { target: { value: "Loja" } });
    fireEvent.change(screen.getByLabelText("Área (m²)"), { target: { value: "0" } });
    fireEvent.click(screen.getByRole("button", { name: "Salvar unidade" }));

    expect(await screen.findByText("Área deve ser maior que zero")).toBeInTheDocument();
    expect(createSpy).not.toHaveBeenCalled();
  });
});
```

**Step 2: Run test to verify it fails**
Run: `cd frontend && npm test -- components/SiteForm.test.tsx`
Expected: FAIL with `Cannot find module './SiteForm'`

**Step 3: Write minimal implementation**
```tsx
// frontend/components/SiteForm.tsx
"use client";
import { useEffect, useState } from "react";
import { createSite, listRegions, Region, Site } from "../lib/sites";

export function SiteForm({ onCreated }: { onCreated: (site: Site) => void }) {
  const [name, setName] = useState("");
  const [areaM2, setAreaM2] = useState("");
  const [regionId, setRegionId] = useState("");
  const [regions, setRegions] = useState<Region[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    listRegions().then(setRegions);
  }, []);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    const area = Number(areaM2);
    if (!area || area <= 0) {
      setError("Área deve ser maior que zero");
      return;
    }
    setError(null);
    const site = await createSite({
      name,
      area_m2: area,
      ...(regionId ? { region_id: regionId } : {}),
    });
    onCreated(site);
  }

  return (
    <form onSubmit={handleSubmit}>
      <label htmlFor="site-name">Nome</label>
      <input id="site-name" aria-label="Nome" value={name} onChange={(e) => setName(e.target.value)} />

      <label htmlFor="site-area">Área (m²)</label>
      <input id="site-area" aria-label="Área (m²)" value={areaM2}
             onChange={(e) => setAreaM2(e.target.value)} />

      <label htmlFor="site-region">Região</label>
      <select id="site-region" aria-label="Região" value={regionId}
              onChange={(e) => setRegionId(e.target.value)}>
        <option value="">Sem região</option>
        {regions.map((r) => (
          <option key={r.id} value={r.id}>{r.name}</option>
        ))}
      </select>

      {error && <p role="alert">{error}</p>}
      <button type="submit">Salvar unidade</button>
    </form>
  );
}
```

**Step 4: Run test to verify it passes**
Run: `cd frontend && npm test -- components/SiteForm.test.tsx`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add SiteForm component (tela 5)"`

---

### Task 23: Tela 5 — `/sites/new` page

**Files:**
- Create: `frontend/app/sites/new/page.tsx`
- Test: `frontend/app/sites/new/page.test.tsx`

**Step 1: Write the failing test**
```tsx
// frontend/app/sites/new/page.test.tsx
import { describe, it, expect, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import * as sitesApi from "../../../lib/sites";
import NewSitePage from "./page";

describe("NewSitePage", () => {
  it("renders the SiteForm (tela 5)", () => {
    vi.spyOn(sitesApi, "listRegions").mockResolvedValue([]);
    render(<NewSitePage />);
    expect(screen.getByRole("button", { name: "Salvar unidade" })).toBeInTheDocument();
  });
});
```

**Step 2: Run test to verify it fails**
Run: `cd frontend && npm test -- app/sites/new/page.test.tsx`
Expected: FAIL with `Cannot find module './page'`

**Step 3: Write minimal implementation**
```tsx
// frontend/app/sites/new/page.tsx
"use client";
import { useRouter } from "next/navigation";
import { SiteForm } from "../../../components/SiteForm";

export default function NewSitePage() {
  const router = useRouter();
  return (
    <main>
      <h1>Nova unidade</h1>
      <SiteForm onCreated={(site) => router.push(`/sites/${site.id}`)} />
    </main>
  );
}
```

**Step 4: Run test to verify it passes**
Run: `cd frontend && npm test -- app/sites/new/page.test.tsx`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: wire tela 5 (nova unidade) page"`

---

### Task 24: Tela 6 — `SitesList` component

**Files:**
- Create: `frontend/components/SitesList.tsx`
- Test: `frontend/components/SitesList.test.tsx`

**Step 1: Write the failing test**
```tsx
// frontend/components/SitesList.test.tsx
import { describe, it, expect, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import * as sitesApi from "../lib/sites";
import { SitesList } from "./SitesList";

describe("SitesList", () => {
  it("lists sites from the API and links to tela 5", async () => {
    vi.spyOn(sitesApi, "listSites").mockResolvedValue([
      { id: "s1", organization_id: "o1", region_id: null, name: "Loja Centro", type: "retail",
        address: null, area_m2: "100", authorized_demand_kw: null, status: "active" },
    ]);
    vi.spyOn(sitesApi, "listRegions").mockResolvedValue([]);

    render(<SitesList />);

    await waitFor(() => expect(screen.getByText("Loja Centro")).toBeInTheDocument());
    expect(screen.getByRole("link", { name: "Nova unidade" })).toHaveAttribute("href", "/sites/new");
    expect(screen.getByRole("link", { name: "Loja Centro" })).toHaveAttribute("href", "/sites/s1");
  });
});
```

**Step 2: Run test to verify it fails**
Run: `cd frontend && npm test -- components/SitesList.test.tsx`
Expected: FAIL with `Cannot find module './SitesList'`

**Step 3: Write minimal implementation**
```tsx
// frontend/components/SitesList.tsx
"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { listSites, listRegions, Region, Site } from "../lib/sites";

export function SitesList() {
  const [sites, setSites] = useState<Site[]>([]);
  const [regions, setRegions] = useState<Region[]>([]);
  const [regionFilter, setRegionFilter] = useState("");

  useEffect(() => {
    listRegions().then(setRegions);
  }, []);

  useEffect(() => {
    listSites(regionFilter || undefined).then(setSites);
  }, [regionFilter]);

  return (
    <div>
      <Link href="/sites/new">Nova unidade</Link>
      <select aria-label="Filtrar por região" value={regionFilter}
              onChange={(e) => setRegionFilter(e.target.value)}>
        <option value="">Todas as regiões</option>
        {regions.map((r) => (
          <option key={r.id} value={r.id}>{r.name}</option>
        ))}
      </select>
      <table>
        <tbody>
          {sites.map((site) => (
            <tr key={site.id}>
              <td><Link href={`/sites/${site.id}`}>{site.name}</Link></td>
              <td>{site.type}</td>
              <td>{site.status}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
```

**Step 4: Run test to verify it passes**
Run: `cd frontend && npm test -- components/SitesList.test.tsx`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add SitesList component (tela 6 list)"`

---

### Task 25: Tela 6 — Region quick-create widget + `/sites` page

**Files:**
- Modify: `frontend/components/SitesList.tsx`
- Create: `frontend/app/sites/page.tsx`
- Modify: `frontend/components/SitesList.test.tsx`
- Test: `frontend/app/sites/page.test.tsx`

**Step 1: Write the failing test**
```tsx
// frontend/components/SitesList.test.tsx (append)
it("creates a region inline via the quick-create widget", async () => {
  vi.spyOn(sitesApi, "listSites").mockResolvedValue([]);
  vi.spyOn(sitesApi, "listRegions").mockResolvedValue([]);
  const createRegionSpy = vi.spyOn(sitesApi, "createRegion").mockResolvedValue(
    { id: "r1", organization_id: "o1", name: "Norte", parent_region_id: null }
  );

  const { fireEvent, waitFor } = await import("@testing-library/react");
  render(<SitesList />);
  fireEvent.change(screen.getByLabelText("Nova região"), { target: { value: "Norte" } });
  fireEvent.click(screen.getByRole("button", { name: "Criar região" }));

  await waitFor(() => expect(createRegionSpy).toHaveBeenCalledWith({ name: "Norte" }));
});
```
```tsx
// frontend/app/sites/page.test.tsx
import { describe, it, expect, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import * as sitesApi from "../../lib/sites";
import SitesPage from "./page";

describe("SitesPage", () => {
  it("renders the sites list (tela 6)", async () => {
    vi.spyOn(sitesApi, "listSites").mockResolvedValue([]);
    vi.spyOn(sitesApi, "listRegions").mockResolvedValue([]);
    render(<SitesPage />);
    await waitFor(() => expect(screen.getByRole("link", { name: "Nova unidade" })).toBeInTheDocument());
  });
});
```

**Step 2: Run test to verify it fails**
Run: `cd frontend && npm test -- components/SitesList.test.tsx app/sites/page.test.tsx`
Expected: FAIL — "Nova região" label doesn't exist; `app/sites/page.tsx` doesn't exist.

**Step 3: Write minimal implementation**
```tsx
// frontend/components/SitesList.tsx (add inside the component, above the <table>)
const [newRegionName, setNewRegionName] = useState("");

async function handleCreateRegion() {
  const region = await createRegion({ name: newRegionName });
  setRegions((prev) => [...prev, region]);
  setNewRegionName("");
}
```
```tsx
// frontend/components/SitesList.tsx (JSX addition, and update the import line)
import { listSites, listRegions, createRegion, Region, Site } from "../lib/sites";
// ... inside the returned JSX, before the <select> filter:
<div>
  <label htmlFor="new-region-name">Nova região</label>
  <input id="new-region-name" aria-label="Nova região" value={newRegionName}
         onChange={(e) => setNewRegionName(e.target.value)} />
  <button type="button" onClick={handleCreateRegion}>Criar região</button>
</div>
```
```tsx
// frontend/app/sites/page.tsx
import { SitesList } from "../../components/SitesList";

export default function SitesPage() {
  return (
    <main>
      <h1>Unidades</h1>
      <SitesList />
    </main>
  );
}
```

**Step 4: Run test to verify it passes**
Run: `cd frontend && npm test -- components/SitesList.test.tsx app/sites/page.test.tsx`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: wire tela 6 (lista de unidades) page with region quick-create"`

---

### Task 26: Tela 6 — `SiteDetail` component + `/sites/[id]` page

**Files:**
- Create: `frontend/components/SiteDetail.tsx`
- Create: `frontend/app/sites/[id]/page.tsx`
- Test: `frontend/components/SiteDetail.test.tsx`

**Step 1: Write the failing test**
```tsx
// frontend/components/SiteDetail.test.tsx
import { describe, it, expect, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import * as sitesApi from "../lib/sites";
import { SiteDetail } from "./SiteDetail";

describe("SiteDetail", () => {
  it("shows the site's fields and a link to create a meter pre-filled with this site", async () => {
    vi.spyOn(sitesApi, "getSite").mockResolvedValue({
      id: "s1", organization_id: "o1", region_id: null, name: "Loja Centro", type: "retail",
      address: null, area_m2: "100", authorized_demand_kw: null, status: "active",
    });

    render(<SiteDetail siteId="s1" />);

    await waitFor(() => expect(screen.getByText("Loja Centro")).toBeInTheDocument());
    expect(screen.getByRole("link", { name: "Novo medidor" })).toHaveAttribute(
      "href", "/meters/new?site_id=s1"
    );
  });
});
```

**Step 2: Run test to verify it fails**
Run: `cd frontend && npm test -- components/SiteDetail.test.tsx`
Expected: FAIL with `Cannot find module './SiteDetail'`

**Step 3: Write minimal implementation**
```tsx
// frontend/components/SiteDetail.tsx
"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { getSite, Site } from "../lib/sites";

export function SiteDetail({ siteId }: { siteId: string }) {
  const [site, setSite] = useState<Site | null>(null);

  useEffect(() => {
    getSite(siteId).then(setSite);
  }, [siteId]);

  if (!site) return <p>Carregando...</p>;

  return (
    <div>
      <h2>{site.name}</h2>
      <dl>
        <dt>Tipo</dt><dd>{site.type}</dd>
        <dt>Área (m²)</dt><dd>{site.area_m2}</dd>
        <dt>Status</dt><dd>{site.status}</dd>
      </dl>
      <Link href={`/meters/new?site_id=${site.id}`}>Novo medidor</Link>
    </div>
  );
}
```
```tsx
// frontend/app/sites/[id]/page.tsx
import { SiteDetail } from "../../../components/SiteDetail";

export default function SiteDetailPage({ params }: { params: { id: string } }) {
  return (
    <main>
      <SiteDetail siteId={params.id} />
    </main>
  );
}
```

**Step 4: Run test to verify it passes**
Run: `cd frontend && npm test -- components/SiteDetail.test.tsx`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add SiteDetail component and /sites/[id] page (tela 6 detail)"`

---

# Part B — M1-2: Utility accounts & Meters (tela 7)

### Task 27: `UtilityAccount` model

**Files:**
- Create: `backend/app/models/utility_account.py`
- Modify: `backend/app/models/__init__.py`
- Test: `backend/tests/test_models_utility_account.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_models_utility_account.py
def test_utility_accounts_table_has_expected_columns_and_check_constraint():
    from app.models.utility_account import UtilityAccount
    cols = {c.name for c in UtilityAccount.__table__.columns}
    assert {"id", "organization_id", "site_id", "utility_provider_name", "account_number",
            "commodity", "status", "created_at", "updated_at"} <= cols
    assert UtilityAccount.__table__.c.site_id.nullable is False
    constraint_names = {c.name for c in UtilityAccount.__table__.constraints}
    assert "ck_utility_accounts_commodity" in constraint_names
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/test_models_utility_account.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.models.utility_account'`

**Step 3: Write minimal implementation**
```python
# backend/app/models/utility_account.py
import uuid
from datetime import datetime
from sqlalchemy import CheckConstraint, DateTime, ForeignKey, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column
from app.models.base import Base


class UtilityAccount(Base):
    __tablename__ = "utility_accounts"
    __table_args__ = (
        CheckConstraint("commodity IN ('electricity','water','gas')",
                         name="ck_utility_accounts_commodity"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True,
                                           server_default=func.gen_random_uuid())
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False)
    site_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("sites.id"), nullable=False)
    utility_provider_name: Mapped[str] = mapped_column(nullable=False)
    account_number: Mapped[str] = mapped_column(nullable=False)
    commodity: Mapped[str] = mapped_column(nullable=False, server_default="electricity")
    status: Mapped[str] = mapped_column(nullable=False, server_default="active")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                  server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                  server_default=func.now(),
                                                  onupdate=func.now(), nullable=False)
```
```python
# backend/app/models/__init__.py (append)
from app.models.utility_account import UtilityAccount  # noqa: F401
```

**Step 4: Run test to verify it passes**
Run: `pytest tests/test_models_utility_account.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add UtilityAccount model"`

---

### Task 28: Migration `0016_create_utility_accounts`

**Files:**
- Create: `backend/migrations/versions/0016_create_utility_accounts.py`
- Test: `backend/tests/integration/test_migration_utility_accounts.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_migration_utility_accounts.py
import uuid
import pytest
from sqlalchemy import text
from app.db import engine


@pytest.mark.asyncio
async def test_utility_accounts_requires_site_id():
    async with engine.begin() as conn:
        org_id = (await conn.execute(text(
            f"INSERT INTO organizations (name) VALUES ('UA Migration Org {uuid.uuid4()}') "
            "RETURNING id"))).scalar()
        with pytest.raises(Exception):
            await conn.execute(text(
                "INSERT INTO utility_accounts (organization_id, utility_provider_name, "
                "account_number, commodity) VALUES (:o, 'Concessionaria X', '123', 'electricity')"),
                {"o": org_id})


@pytest.mark.asyncio
async def test_utility_accounts_rejects_unknown_commodity():
    async with engine.begin() as conn:
        org_id = (await conn.execute(text(
            f"INSERT INTO organizations (name) VALUES ('UA Migration Org 2 {uuid.uuid4()}') "
            "RETURNING id"))).scalar()
        site_id = (await conn.execute(text(
            "INSERT INTO sites (organization_id, name, area_m2) VALUES (:o, 'UA Site', 10) "
            "RETURNING id"), {"o": org_id})).scalar()
        with pytest.raises(Exception):
            await conn.execute(text(
                "INSERT INTO utility_accounts (organization_id, site_id, utility_provider_name, "
                "account_number, commodity) VALUES (:o, :s, 'Concessionaria X', '123', 'plasma')"),
                {"o": org_id, "s": site_id})
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_migration_utility_accounts.py -q`
Expected: FAIL with `UndefinedTable: relation "utility_accounts" does not exist`

**Step 3: Write minimal implementation**
```python
# backend/migrations/versions/0016_create_utility_accounts.py
"""create utility_accounts"""
from alembic import op
import sqlalchemy as sa

revision = "0016"
down_revision = "0015"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "utility_accounts",
        sa.Column("id", sa.dialects.postgresql.UUID(as_uuid=True), primary_key=True,
                   server_default=sa.text("gen_random_uuid()")),
        sa.Column("organization_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("site_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("sites.id"), nullable=False),
        sa.Column("utility_provider_name", sa.Text, nullable=False),
        sa.Column("account_number", sa.Text, nullable=False),
        sa.Column("commodity", sa.Text, nullable=False, server_default="electricity"),
        sa.Column("status", sa.Text, nullable=False, server_default="active"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                   server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False,
                   server_default=sa.text("now()")),
        sa.CheckConstraint("commodity IN ('electricity','water','gas')",
                            name="ck_utility_accounts_commodity"),
    )


def downgrade() -> None:
    op.drop_table("utility_accounts")
```

**Step 4: Run to verify it passes**
Run: `alembic upgrade head && pytest tests/integration/test_migration_utility_accounts.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add utility_accounts migration"`

---

### Task 29: Migration `0017_rls_utility_accounts`

**Files:**
- Create: `backend/migrations/versions/0017_rls_utility_accounts.py`
- Test: `backend/tests/integration/test_rls_utility_accounts.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_rls_utility_accounts.py
import uuid
import pytest
from sqlalchemy import text
from app.db import tenant_scoped_session


@pytest.mark.asyncio
async def test_org_a_cannot_read_org_b_utility_account():
    suffix = uuid.uuid4()
    async for session in tenant_scoped_session(None):
        rows = (await session.execute(text(
            "INSERT INTO organizations (name) VALUES "
            f"('UA Iso A {suffix}'), ('UA Iso B {suffix}') RETURNING id, name"
        ))).all()
        await session.commit()
    by_name = {name: str(oid) for oid, name in rows}
    org_a_id = by_name[f"UA Iso A {suffix}"]
    org_b_id = by_name[f"UA Iso B {suffix}"]

    async for session in tenant_scoped_session(org_a_id):
        site_id = (await session.execute(text(
            "INSERT INTO sites (organization_id, name, area_m2) VALUES (:o, 'UA Iso Site', 10) "
            "RETURNING id"), {"o": org_a_id})).scalar()
        ua_id = (await session.execute(text(
            "INSERT INTO utility_accounts (organization_id, site_id, utility_provider_name, "
            "account_number, commodity) VALUES (:o, :s, 'Provider', '1', 'electricity') "
            "RETURNING id"), {"o": org_a_id, "s": site_id})).scalar()
        await session.commit()

    async for session in tenant_scoped_session(org_b_id):
        result = await session.execute(
            text("SELECT id FROM utility_accounts WHERE id = :u"), {"u": ua_id})
        assert result.first() is None
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_rls_utility_accounts.py -q`
Expected: FAIL — visible cross-org without RLS.

**Step 3: Write minimal implementation**
```python
# backend/migrations/versions/0017_rls_utility_accounts.py
"""enable row-level security on utility_accounts"""
from alembic import op

revision = "0017"
down_revision = "0016"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE utility_accounts ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE utility_accounts FORCE ROW LEVEL SECURITY")
    op.execute("""
        CREATE POLICY utility_accounts_isolation ON utility_accounts
        USING (organization_id = NULLIF(current_setting('app.current_org', true), '')::uuid)
    """)


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS utility_accounts_isolation ON utility_accounts")
    op.execute("ALTER TABLE utility_accounts DISABLE ROW LEVEL SECURITY")
```

**Step 4: Run to verify it passes**
Run: `alembic upgrade head && pytest tests/integration/test_rls_utility_accounts.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: enable RLS isolation policy on utility_accounts"`

---

### Task 30: `POST /utility-accounts` and `GET /utility-accounts` routes

**Files:**
- Create: `backend/app/api/routes_utility_accounts.py`
- Modify: `backend/app/main.py`
- Test: `backend/tests/integration/test_utility_accounts_route.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_utility_accounts_route.py
import uuid
import pytest
from httpx import ASGITransport, AsyncClient
from fakeredis.aioredis import FakeRedis
from sqlalchemy import select
from app.main import app
from app.auth import dependencies
from app.auth.session import SessionStore
from app.auth.cookies import sign_session_id, COOKIE_NAME
from app.db import AsyncSessionLocal
from app.seed import seed_all, DEMO_USER_EMAIL
from app.models.user import User
from app.models.membership import Membership


async def _admin_cookie(monkeypatch):
    async with AsyncSessionLocal() as session:
        await seed_all(session)
        await session.commit()
        admin = (await session.execute(select(User).where(User.email == DEMO_USER_EMAIL))).scalar_one()
        membership = (await session.execute(
            select(Membership).where(Membership.user_id == admin.id))).scalar_one()
    fake = FakeRedis()
    monkeypatch.setattr(dependencies, "get_redis", lambda: fake)
    store = SessionStore(fake)
    session_id = await store.create(
        {"user_id": str(admin.id), "organization_id": str(membership.organization_id)})
    return sign_session_id(session_id)


@pytest.mark.asyncio
async def test_post_and_get_utility_accounts_scoped_by_site(monkeypatch):
    cookie = await _admin_cookie(monkeypatch)
    suffix = uuid.uuid4()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        site_resp = await client.post(
            "/sites", json={"name": f"UA Route Site {suffix}", "area_m2": 10},
            cookies={COOKIE_NAME: cookie})
        site_id = site_resp.json()["id"]

        created = await client.post(
            "/utility-accounts",
            json={"site_id": site_id, "utility_provider_name": "Light",
                  "account_number": "999", "commodity": "electricity"},
            cookies={COOKIE_NAME: cookie},
        )
        assert created.status_code == 201

        listed = await client.get(f"/utility-accounts?site_id={site_id}", cookies={COOKIE_NAME: cookie})
    assert listed.status_code == 200
    assert len(listed.json()) == 1
    assert listed.json()[0]["site_id"] == site_id
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_utility_accounts_route.py -q`
Expected: FAIL with `404 Not Found` (routes don't exist yet).

**Step 3: Write minimal implementation**
```python
# backend/app/api/routes_utility_accounts.py
import uuid
from fastapi import APIRouter, Depends, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.auth.dependencies import require_permission
from app.db import get_db_for_session
from app.models.utility_account import UtilityAccount

router = APIRouter(tags=["utility-accounts"])


class UtilityAccountWriteRequest(BaseModel):
    site_id: uuid.UUID
    utility_provider_name: str
    account_number: str
    commodity: str = "electricity"
    organization_id: uuid.UUID | None = None  # accepted but always ignored server-side


def _to_dict(ua: UtilityAccount) -> dict:
    return {
        "id": str(ua.id), "organization_id": str(ua.organization_id), "site_id": str(ua.site_id),
        "utility_provider_name": ua.utility_provider_name, "account_number": ua.account_number,
        "commodity": ua.commodity, "status": ua.status,
    }


@router.post("/utility-accounts", status_code=status.HTTP_201_CREATED)
async def create_utility_account(
    payload: UtilityAccountWriteRequest,
    session: dict = Depends(require_permission("sites.write")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    ua = UtilityAccount(organization_id=organization_id, site_id=payload.site_id,
                        utility_provider_name=payload.utility_provider_name,
                        account_number=payload.account_number, commodity=payload.commodity)
    db.add(ua)
    await db.commit()
    return _to_dict(ua)


@router.get("/utility-accounts")
async def list_utility_accounts(
    site_id: uuid.UUID | None = None,
    session: dict = Depends(require_permission("sites.read")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    query = select(UtilityAccount).where(UtilityAccount.organization_id == organization_id)
    if site_id is not None:
        query = query.where(UtilityAccount.site_id == site_id)
    rows = (await db.execute(query)).scalars().all()
    return [_to_dict(r) for r in rows]
```
```python
# backend/app/main.py
from app.api.routes_utility_accounts import router as utility_accounts_router
# ... application.include_router(utility_accounts_router)
```

**Step 4: Run test to verify it passes**
Run: `pytest tests/integration/test_utility_accounts_route.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add POST/GET /utility-accounts routes"`

---

### Task 31: `Meter` model

**Files:**
- Create: `backend/app/models/meter.py`
- Modify: `backend/app/models/__init__.py`
- Test: `backend/tests/test_models_meter.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_models_meter.py
def test_meters_table_has_expected_columns_and_check_constraints():
    from app.models.meter import Meter
    cols = {c.name for c in Meter.__table__.columns}
    assert {"id", "organization_id", "site_id", "utility_account_id", "integration_id",
            "serial_number", "meter_type", "unit", "status", "created_at", "updated_at"} <= cols
    assert Meter.__table__.c.site_id.nullable is False
    constraint_names = {c.name for c in Meter.__table__.constraints}
    assert "ck_meters_meter_type" in constraint_names
    assert "ck_meters_unit" in constraint_names
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/test_models_meter.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.models.meter'`

**Step 3: Write minimal implementation**
```python
# backend/app/models/meter.py
import uuid
from datetime import datetime
from sqlalchemy import CheckConstraint, DateTime, ForeignKey, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column
from app.models.base import Base


class Meter(Base):
    __tablename__ = "meters"
    __table_args__ = (
        CheckConstraint("meter_type IN ('utility_billing','submeter','equipment')",
                         name="ck_meters_meter_type"),
        CheckConstraint("unit IN ('kWh','kW','m3')", name="ck_meters_unit"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True,
                                           server_default=func.gen_random_uuid())
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False)
    site_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("sites.id"), nullable=False)
    utility_account_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("utility_accounts.id"), nullable=True)
    # No FK yet: the `integrations` table doesn't exist until Fase 10 (IoT & Integration Hub).
    # Adding `ForeignKey("integrations.id")` later is an additive migration, not a breaking one.
    integration_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    serial_number: Mapped[str] = mapped_column(nullable=False)
    meter_type: Mapped[str] = mapped_column(nullable=False, server_default="submeter")
    unit: Mapped[str] = mapped_column(nullable=False, server_default="kWh")
    status: Mapped[str] = mapped_column(nullable=False, server_default="active")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                  server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                  server_default=func.now(),
                                                  onupdate=func.now(), nullable=False)
```
```python
# backend/app/models/__init__.py (append)
from app.models.meter import Meter  # noqa: F401
```

**Step 4: Run test to verify it passes**
Run: `pytest tests/test_models_meter.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add Meter model (integration_id intentionally unconstrained for Fase 10)"`

---

### Task 32: Migration `0018_create_meters` — DB-level "no site, no meter"

**Files:**
- Create: `backend/migrations/versions/0018_create_meters.py`
- Test: `backend/tests/integration/test_migration_meters.py`

This is the literal DB-layer half of M1-2's acceptance criterion: "medidor sem site é rejeitado
na API, não só no formulário" — the DB `NOT NULL` on `site_id` is the last line of defense even if
an API-layer check were ever bypassed.

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_migration_meters.py
import uuid
import pytest
from sqlalchemy import text
from app.db import engine


@pytest.mark.asyncio
async def test_meters_table_rejects_missing_site_id():
    async with engine.begin() as conn:
        org_id = (await conn.execute(text(
            f"INSERT INTO organizations (name) VALUES ('Meter Migration Org {uuid.uuid4()}') "
            "RETURNING id"))).scalar()
        with pytest.raises(Exception):
            await conn.execute(text(
                "INSERT INTO meters (organization_id, serial_number, meter_type, unit) "
                "VALUES (:o, 'SN-1', 'submeter', 'kWh')"), {"o": org_id})


@pytest.mark.asyncio
async def test_meters_table_rejects_unknown_meter_type_and_unit():
    async with engine.begin() as conn:
        org_id = (await conn.execute(text(
            f"INSERT INTO organizations (name) VALUES ('Meter Migration Org 2 {uuid.uuid4()}') "
            "RETURNING id"))).scalar()
        site_id = (await conn.execute(text(
            "INSERT INTO sites (organization_id, name, area_m2) VALUES (:o, 'Meter Site', 10) "
            "RETURNING id"), {"o": org_id})).scalar()
        with pytest.raises(Exception):
            await conn.execute(text(
                "INSERT INTO meters (organization_id, site_id, serial_number, meter_type, unit) "
                "VALUES (:o, :s, 'SN-2', 'laser', 'kWh')"), {"o": org_id, "s": site_id})
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_migration_meters.py -q`
Expected: FAIL with `UndefinedTable: relation "meters" does not exist`

**Step 3: Write minimal implementation**
```python
# backend/migrations/versions/0018_create_meters.py
"""create meters"""
from alembic import op
import sqlalchemy as sa

revision = "0018"
down_revision = "0017"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "meters",
        sa.Column("id", sa.dialects.postgresql.UUID(as_uuid=True), primary_key=True,
                   server_default=sa.text("gen_random_uuid()")),
        sa.Column("organization_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("site_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("sites.id"), nullable=False),
        sa.Column("utility_account_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("utility_accounts.id"), nullable=True),
        sa.Column("integration_id", sa.dialects.postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("serial_number", sa.Text, nullable=False),
        sa.Column("meter_type", sa.Text, nullable=False, server_default="submeter"),
        sa.Column("unit", sa.Text, nullable=False, server_default="kWh"),
        sa.Column("status", sa.Text, nullable=False, server_default="active"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                   server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False,
                   server_default=sa.text("now()")),
        sa.CheckConstraint("meter_type IN ('utility_billing','submeter','equipment')",
                            name="ck_meters_meter_type"),
        sa.CheckConstraint("unit IN ('kWh','kW','m3')", name="ck_meters_unit"),
    )


def downgrade() -> None:
    op.drop_table("meters")
```

**Step 4: Run to verify it passes**
Run: `alembic upgrade head && pytest tests/integration/test_migration_meters.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add meters migration (site_id NOT NULL enforces no-site-no-meter at DB layer)"`

---

### Task 33: Migration `0019_rls_meters`

**Files:**
- Create: `backend/migrations/versions/0019_rls_meters.py`
- Test: `backend/tests/integration/test_rls_meters.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_rls_meters.py
import uuid
import pytest
from sqlalchemy import text
from app.db import tenant_scoped_session


@pytest.mark.asyncio
async def test_org_a_cannot_read_org_b_meter():
    suffix = uuid.uuid4()
    async for session in tenant_scoped_session(None):
        rows = (await session.execute(text(
            "INSERT INTO organizations (name) VALUES "
            f"('Meter Iso A {suffix}'), ('Meter Iso B {suffix}') RETURNING id, name"
        ))).all()
        await session.commit()
    by_name = {name: str(oid) for oid, name in rows}
    org_a_id = by_name[f"Meter Iso A {suffix}"]
    org_b_id = by_name[f"Meter Iso B {suffix}"]

    async for session in tenant_scoped_session(org_a_id):
        site_id = (await session.execute(text(
            "INSERT INTO sites (organization_id, name, area_m2) VALUES (:o, 'Meter Iso Site', 10) "
            "RETURNING id"), {"o": org_a_id})).scalar()
        meter_id = (await session.execute(text(
            "INSERT INTO meters (organization_id, site_id, serial_number, meter_type, unit) "
            "VALUES (:o, :s, 'SN-ISO-1', 'submeter', 'kWh') RETURNING id"),
            {"o": org_a_id, "s": site_id})).scalar()
        await session.commit()

    async for session in tenant_scoped_session(org_b_id):
        result = await session.execute(text("SELECT id FROM meters WHERE id = :m"), {"m": meter_id})
        assert result.first() is None
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_rls_meters.py -q`
Expected: FAIL — visible cross-org without RLS.

**Step 3: Write minimal implementation**
```python
# backend/migrations/versions/0019_rls_meters.py
"""enable row-level security on meters"""
from alembic import op

revision = "0019"
down_revision = "0018"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE meters ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE meters FORCE ROW LEVEL SECURITY")
    op.execute("""
        CREATE POLICY meters_isolation ON meters
        USING (organization_id = NULLIF(current_setting('app.current_org', true), '')::uuid)
    """)


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS meters_isolation ON meters")
    op.execute("ALTER TABLE meters DISABLE ROW LEVEL SECURITY")
```

**Step 4: Run to verify it passes**
Run: `alembic upgrade head && pytest tests/integration/test_rls_meters.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: enable RLS isolation policy on meters"`

---

### Task 34: `MeterWriteRequest` — API-level "no site, no meter"

**Files:**
- Create: `backend/app/api/routes_meters.py`
- Test: `backend/tests/test_routes_meters_validation.py`

This proves M1-2's acceptance criterion at the API layer: "medidor sem site é rejeitado na API,
não só no formulário" — a request with no `site_id` must fail Pydantic validation before any DB
call happens.

**Step 1: Write the failing test**
```python
# backend/tests/test_routes_meters_validation.py
import pytest
from pydantic import ValidationError


def test_site_id_is_required():
    from app.api.routes_meters import MeterWriteRequest
    with pytest.raises(ValidationError):
        MeterWriteRequest(serial_number="SN-1")


def test_site_id_present_is_valid():
    import uuid
    from app.api.routes_meters import MeterWriteRequest
    req = MeterWriteRequest(site_id=uuid.uuid4(), serial_number="SN-1")
    assert req.serial_number == "SN-1"
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/test_routes_meters_validation.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.api.routes_meters'`

**Step 3: Write minimal implementation**
```python
# backend/app/api/routes_meters.py
import uuid
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.auth.dependencies import require_permission
from app.db import get_db_for_session
from app.models.meter import Meter

router = APIRouter(tags=["meters"])


class MeterWriteRequest(BaseModel):
    site_id: uuid.UUID
    serial_number: str
    utility_account_id: uuid.UUID | None = None
    meter_type: str = "submeter"
    unit: str = "kWh"
    status: str = "active"
    organization_id: uuid.UUID | None = None  # accepted but always ignored server-side
```

**Step 4: Run test to verify it passes**
Run: `pytest tests/test_routes_meters_validation.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add MeterWriteRequest with mandatory site_id"`

---

### Task 35: `POST /meters` route

**Files:**
- Modify: `backend/app/api/routes_meters.py`
- Modify: `backend/app/main.py`
- Test: `backend/tests/integration/test_meters_route_create.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_meters_route_create.py
import uuid
import pytest
from httpx import ASGITransport, AsyncClient
from fakeredis.aioredis import FakeRedis
from sqlalchemy import select
from app.main import app
from app.auth import dependencies
from app.auth.session import SessionStore
from app.auth.cookies import sign_session_id, COOKIE_NAME
from app.db import AsyncSessionLocal
from app.seed import seed_all, DEMO_USER_EMAIL
from app.models.user import User
from app.models.membership import Membership


async def _admin_cookie(monkeypatch):
    async with AsyncSessionLocal() as session:
        await seed_all(session)
        await session.commit()
        admin = (await session.execute(select(User).where(User.email == DEMO_USER_EMAIL))).scalar_one()
        membership = (await session.execute(
            select(Membership).where(Membership.user_id == admin.id))).scalar_one()
    fake = FakeRedis()
    monkeypatch.setattr(dependencies, "get_redis", lambda: fake)
    store = SessionStore(fake)
    session_id = await store.create(
        {"user_id": str(admin.id), "organization_id": str(membership.organization_id)})
    return sign_session_id(session_id), str(membership.organization_id)


@pytest.mark.asyncio
async def test_post_meters_creates_meter_for_an_existing_site(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    suffix = uuid.uuid4()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        site_resp = await client.post(
            "/sites", json={"name": f"Meter Route Site {suffix}", "area_m2": 10},
            cookies={COOKIE_NAME: cookie})
        site_id = site_resp.json()["id"]

        resp = await client.post(
            "/meters", json={"site_id": site_id, "serial_number": f"SN-{suffix}"},
            cookies={COOKIE_NAME: cookie},
        )
    assert resp.status_code == 201
    assert resp.json()["organization_id"] == org_id
    assert resp.json()["site_id"] == site_id
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_meters_route_create.py -q`
Expected: FAIL with `404 Not Found` (route doesn't exist yet).

**Step 3: Write minimal implementation**
```python
# backend/app/api/routes_meters.py (append)
def _meter_to_dict(meter: Meter) -> dict:
    return {
        "id": str(meter.id), "organization_id": str(meter.organization_id),
        "site_id": str(meter.site_id),
        "utility_account_id": str(meter.utility_account_id) if meter.utility_account_id else None,
        "integration_id": str(meter.integration_id) if meter.integration_id else None,
        "serial_number": meter.serial_number, "meter_type": meter.meter_type,
        "unit": meter.unit, "status": meter.status,
    }


@router.post("/meters", status_code=status.HTTP_201_CREATED)
async def create_meter(
    payload: MeterWriteRequest,
    session: dict = Depends(require_permission("meters.write")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    meter = Meter(
        organization_id=organization_id, site_id=payload.site_id,
        utility_account_id=payload.utility_account_id, serial_number=payload.serial_number,
        meter_type=payload.meter_type, unit=payload.unit, status=payload.status,
    )
    db.add(meter)
    await db.commit()
    return _meter_to_dict(meter)
```
```python
# backend/app/main.py
from app.api.routes_meters import router as meters_router
# ... application.include_router(meters_router)
```

**Step 4: Run test to verify it passes**
Run: `pytest tests/integration/test_meters_route_create.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add POST /meters route"`

---

### Task 36: `POST /meters` rejects missing `site_id` at the API (422)

**Files:**
- Modify: `backend/tests/integration/test_meters_route_create.py`

This is the literal M1-2 acceptance test, executed through the real HTTP endpoint (not just the
Pydantic unit test from Task 34).

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_meters_route_create.py (append)
@pytest.mark.asyncio
async def test_post_meters_without_site_id_is_rejected_with_422(monkeypatch):
    cookie, _ = await _admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(
            "/meters", json={"serial_number": "SN-NO-SITE"}, cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 422
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_meters_route_create.py::test_post_meters_without_site_id_is_rejected_with_422 -q`
Expected: PASS already (Task 34's `MeterWriteRequest.site_id` is a required field with no
default) — run to confirm, then keep as the literal M1-2 acceptance regression test.

**Step 3-5:** No new implementation.
Run: `pytest tests/integration/test_meters_route_create.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "test: confirm POST /meters without site_id is rejected by the API with 422"`

---

### Task 37: `POST /meters` rejects a `site_id` from another organization (404)

**Files:**
- Modify: `backend/app/api/routes_meters.py`
- Modify: `backend/tests/integration/test_meters_route_create.py`

A client-supplied `site_id` that exists but belongs to a different org must not silently attach a
meter to it — the route must verify the site is visible under the caller's own RLS-scoped session.

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_meters_route_create.py (append)
from app.models.organization import Organization
from app.models.role import Role
from app.models.site import Site as SiteModel


@pytest.mark.asyncio
async def test_post_meters_with_site_from_another_org_is_rejected_with_404(monkeypatch):
    cookie, _ = await _admin_cookie(monkeypatch)
    suffix = uuid.uuid4()

    async with AsyncSessionLocal() as session:
        org_b = Organization(name=f"Meter Create Iso B {suffix}")
        session.add(org_b)
        await session.flush()
        site_b = SiteModel(organization_id=org_b.id, name=f"Org B Site {suffix}", area_m2=10)
        session.add(site_b)
        await session.commit()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(
            "/meters", json={"site_id": str(site_b.id), "serial_number": f"SN-{suffix}"},
            cookies={COOKIE_NAME: cookie},
        )
    assert resp.status_code == 404
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_meters_route_create.py::test_post_meters_with_site_from_another_org_is_rejected_with_404 -q`
Expected: FAIL — the current `create_meter` never checks the site exists in the caller's org, so
it returns `201` (RLS on `meters` doesn't help here since the bug is on the referenced `site_id`,
not on the meter row itself).

**Step 3: Write minimal implementation**
```python
# backend/app/api/routes_meters.py (modify create_meter)
from app.models.site import Site


@router.post("/meters", status_code=status.HTTP_201_CREATED)
async def create_meter(
    payload: MeterWriteRequest,
    session: dict = Depends(require_permission("meters.write")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    site = (await db.execute(
        select(Site).where(Site.id == payload.site_id, Site.organization_id == organization_id)
    )).scalar_one_or_none()
    if site is None:
        raise HTTPException(status_code=404, detail="site not found")
    meter = Meter(
        organization_id=organization_id, site_id=payload.site_id,
        utility_account_id=payload.utility_account_id, serial_number=payload.serial_number,
        meter_type=payload.meter_type, unit=payload.unit, status=payload.status,
    )
    db.add(meter)
    await db.commit()
    return _meter_to_dict(meter)
```

**Step 4: Run test to verify it passes**
Run: `pytest tests/integration/test_meters_route_create.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "fix: reject POST /meters whose site_id belongs to another organization"`

---

### Task 38: Cross-org HTTP isolation test — `POST /meters` ignores spoofed `organization_id`

**Files:**
- Modify: `backend/tests/integration/test_meters_route_create.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_meters_route_create.py (append)
@pytest.mark.asyncio
async def test_post_meters_ignores_client_supplied_organization_id(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    suffix = uuid.uuid4()
    spoofed = "99999999-9999-9999-9999-999999999999"
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        site_resp = await client.post(
            "/sites", json={"name": f"Spoof Meter Site {suffix}", "area_m2": 10},
            cookies={COOKIE_NAME: cookie})
        site_id = site_resp.json()["id"]
        resp = await client.post(
            "/meters",
            json={"site_id": site_id, "serial_number": f"SN-{suffix}", "organization_id": spoofed},
            cookies={COOKIE_NAME: cookie},
        )
    assert resp.status_code == 201
    assert resp.json()["organization_id"] == org_id
    assert resp.json()["organization_id"] != spoofed
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_meters_route_create.py::test_post_meters_ignores_client_supplied_organization_id -q`
Expected: PASS already (Task 35 already derives `organization_id` from the session, never the
payload) — run to confirm, then keep as the permanent regression guard.

**Step 3-5:** No new implementation.
Run: `pytest tests/integration/test_meters_route_create.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "test: confirm POST /meters ignores client-supplied organization_id"`

---

### Task 39: RLS-wiring regression test for `POST /meters`

**Files:**
- Create: `backend/tests/integration/test_meters_route_enforces_rls.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_meters_route_enforces_rls.py
import uuid
import pytest
from fastapi import Depends
from httpx import ASGITransport, AsyncClient
from fakeredis.aioredis import FakeRedis
from sqlalchemy import select, text
from app.main import app
from app.auth import dependencies
from app.auth.session import SessionStore
from app.auth.cookies import sign_session_id, COOKIE_NAME
from app.db import AsyncSessionLocal, get_db_for_session, tenant_scoped_session
from app.seed import seed_all, DEMO_USER_EMAIL
from app.models.user import User
from app.models.membership import Membership


@pytest.mark.asyncio
async def test_post_meters_route_is_wired_through_the_rls_enforced_voltai_app_session(monkeypatch):
    async with AsyncSessionLocal() as session:
        await seed_all(session)
        await session.commit()
        admin = (await session.execute(select(User).where(User.email == DEMO_USER_EMAIL))).scalar_one()
        membership = (await session.execute(
            select(Membership).where(Membership.user_id == admin.id))).scalar_one()

    fake = FakeRedis()
    monkeypatch.setattr(dependencies, "get_redis", lambda: fake)
    store = SessionStore(fake)
    session_id = await store.create(
        {"user_id": str(admin.id), "organization_id": str(membership.organization_id)})
    cookie = sign_session_id(session_id)

    observed_current_user = []

    async def spying_get_db_for_session(session: dict = Depends(dependencies.get_current_session)):
        async for db in tenant_scoped_session(session.get("organization_id")):
            row = await db.execute(text("SELECT current_user"))
            observed_current_user.append(row.scalar())
            yield db

    app.dependency_overrides[get_db_for_session] = spying_get_db_for_session
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            site_resp = await client.post(
                "/sites", json={"name": f"RLS Wiring Meter Site {uuid.uuid4()}", "area_m2": 10},
                cookies={COOKIE_NAME: cookie})
            site_id = site_resp.json()["id"]
            resp = await client.post(
                "/meters", json={"site_id": site_id, "serial_number": f"SN-{uuid.uuid4()}"},
                cookies={COOKIE_NAME: cookie},
            )
    finally:
        app.dependency_overrides.pop(get_db_for_session, None)

    assert resp.status_code == 201
    assert observed_current_user
    assert all(user == "voltai_app" for user in observed_current_user)
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_meters_route_enforces_rls.py -q`
Expected: PASS already — run to confirm, then keep as the permanent regression guard.

**Step 3-5:** No new implementation.
Run: `pytest tests/integration/test_meters_route_enforces_rls.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "test: guard POST /meters against the get_db/get_db_for_session regression"`

---

### Task 40: `GET /meters` (list, filter by `site_id`/`status`)

**Files:**
- Modify: `backend/app/api/routes_meters.py`
- Test: `backend/tests/integration/test_meters_route_list.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_meters_route_list.py
import uuid
import pytest
from httpx import ASGITransport, AsyncClient
from fakeredis.aioredis import FakeRedis
from sqlalchemy import select
from app.main import app
from app.auth import dependencies
from app.auth.session import SessionStore
from app.auth.cookies import sign_session_id, COOKIE_NAME
from app.db import AsyncSessionLocal
from app.seed import seed_all, DEMO_USER_EMAIL
from app.models.user import User
from app.models.membership import Membership


async def _admin_cookie(monkeypatch):
    async with AsyncSessionLocal() as session:
        await seed_all(session)
        await session.commit()
        admin = (await session.execute(select(User).where(User.email == DEMO_USER_EMAIL))).scalar_one()
        membership = (await session.execute(
            select(Membership).where(Membership.user_id == admin.id))).scalar_one()
    fake = FakeRedis()
    monkeypatch.setattr(dependencies, "get_redis", lambda: fake)
    store = SessionStore(fake)
    session_id = await store.create(
        {"user_id": str(admin.id), "organization_id": str(membership.organization_id)})
    return sign_session_id(session_id)


@pytest.mark.asyncio
async def test_get_meters_filters_by_site_id(monkeypatch):
    cookie = await _admin_cookie(monkeypatch)
    suffix = uuid.uuid4()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        site_1 = (await client.post("/sites", json={"name": f"Site 1 {suffix}", "area_m2": 10},
                                     cookies={COOKIE_NAME: cookie})).json()
        site_2 = (await client.post("/sites", json={"name": f"Site 2 {suffix}", "area_m2": 10},
                                     cookies={COOKIE_NAME: cookie})).json()
        await client.post("/meters", json={"site_id": site_1["id"], "serial_number": f"SN-1-{suffix}"},
                           cookies={COOKIE_NAME: cookie})
        await client.post("/meters", json={"site_id": site_2["id"], "serial_number": f"SN-2-{suffix}"},
                           cookies={COOKIE_NAME: cookie})

        resp = await client.get(f"/meters?site_id={site_1['id']}", cookies={COOKIE_NAME: cookie})
    serials = {m["serial_number"] for m in resp.json()}
    assert serials == {f"SN-1-{suffix}"}
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_meters_route_list.py -q`
Expected: FAIL with `404 Not Found` on `GET /meters`.

**Step 3: Write minimal implementation**
```python
# backend/app/api/routes_meters.py (append)
@router.get("/meters")
async def list_meters(
    site_id: uuid.UUID | None = None,
    status_filter: str | None = None,
    session: dict = Depends(require_permission("meters.read")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    query = select(Meter).where(Meter.organization_id == organization_id)
    if site_id is not None:
        query = query.where(Meter.site_id == site_id)
    if status_filter is not None:
        query = query.where(Meter.status == status_filter)
    rows = (await db.execute(query)).scalars().all()
    return [_meter_to_dict(m) for m in rows]
```

**Step 4: Run test to verify it passes**
Run: `pytest tests/integration/test_meters_route_list.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add GET /meters route with site_id/status filters"`

---

### Task 41: `GET /meters/{meter_id}`

**Files:**
- Modify: `backend/app/api/routes_meters.py`
- Test: `backend/tests/integration/test_meters_route_detail.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_meters_route_detail.py
import uuid
import pytest
from httpx import ASGITransport, AsyncClient
from fakeredis.aioredis import FakeRedis
from sqlalchemy import select
from app.main import app
from app.auth import dependencies
from app.auth.session import SessionStore
from app.auth.cookies import sign_session_id, COOKIE_NAME
from app.db import AsyncSessionLocal
from app.seed import seed_all, DEMO_USER_EMAIL
from app.models.user import User
from app.models.membership import Membership


async def _admin_cookie(monkeypatch):
    async with AsyncSessionLocal() as session:
        await seed_all(session)
        await session.commit()
        admin = (await session.execute(select(User).where(User.email == DEMO_USER_EMAIL))).scalar_one()
        membership = (await session.execute(
            select(Membership).where(Membership.user_id == admin.id))).scalar_one()
    fake = FakeRedis()
    monkeypatch.setattr(dependencies, "get_redis", lambda: fake)
    store = SessionStore(fake)
    session_id = await store.create(
        {"user_id": str(admin.id), "organization_id": str(membership.organization_id)})
    return sign_session_id(session_id)


@pytest.mark.asyncio
async def test_get_meter_by_id_returns_404_for_unknown_id(monkeypatch):
    cookie = await _admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get(f"/meters/{uuid.uuid4()}", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_get_meter_by_id_returns_the_meter(monkeypatch):
    cookie = await _admin_cookie(monkeypatch)
    suffix = uuid.uuid4()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        site = (await client.post("/sites", json={"name": f"Detail Meter Site {suffix}", "area_m2": 1},
                                   cookies={COOKIE_NAME: cookie})).json()
        created = await client.post(
            "/meters", json={"site_id": site["id"], "serial_number": f"SN-{suffix}"},
            cookies={COOKIE_NAME: cookie})
        meter_id = created.json()["id"]
        resp = await client.get(f"/meters/{meter_id}", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 200
    assert resp.json()["id"] == meter_id
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_meters_route_detail.py -q`
Expected: FAIL with `404` for the wrong reason on the "returns the meter" test (route doesn't exist).

**Step 3: Write minimal implementation**
```python
# backend/app/api/routes_meters.py (append)
@router.get("/meters/{meter_id}")
async def get_meter(
    meter_id: uuid.UUID,
    session: dict = Depends(require_permission("meters.read")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    meter = (await db.execute(
        select(Meter).where(Meter.id == meter_id, Meter.organization_id == organization_id)
    )).scalar_one_or_none()
    if meter is None:
        raise HTTPException(status_code=404, detail="meter not found")
    return _meter_to_dict(meter)
```

**Step 4: Run test to verify it passes**
Run: `pytest tests/integration/test_meters_route_detail.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add GET /meters/{meter_id} route"`

---

### Task 42: Cross-org HTTP isolation test — `GET /meters/{id}` → 404

**Files:**
- Modify: `backend/tests/integration/test_meters_route_detail.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_meters_route_detail.py (append)
from app.models.organization import Organization
from app.models.role import Role
from app.models.permission import Permission
from app.models.role_permission import RolePermission


@pytest.mark.asyncio
async def test_org_b_gets_404_reading_org_as_meter(monkeypatch):
    cookie_a = await _admin_cookie(monkeypatch)
    suffix = uuid.uuid4()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        site_a_resp = await client.post(
            "/sites", json={"name": f"Org A Meter Detail Site {suffix}", "area_m2": 10},
            cookies={COOKIE_NAME: cookie_a})
        site_a_id = site_a_resp.json()["id"]
        meter_a_resp = await client.post(
            "/meters", json={"site_id": site_a_id, "serial_number": f"SN-{suffix}"},
            cookies={COOKIE_NAME: cookie_a})
        meter_id = meter_a_resp.json()["id"]

    async with AsyncSessionLocal() as session:
        org_b = Organization(name=f"Meter Detail Iso B {suffix}")
        session.add(org_b)
        await session.flush()
        role_b = Role(organization_id=org_b.id, name="meter_reader_b", is_system_role=False)
        session.add(role_b)
        await session.flush()
        meters_read = (await session.execute(
            select(Permission).where(Permission.code == "meters.read"))).scalar_one()
        session.add(RolePermission(role_id=role_b.id, permission_id=meters_read.id))
        user_b = User(email=f"meter-detail-iso-b-{suffix}@test.local")
        session.add(user_b)
        await session.flush()
        session.add(Membership(organization_id=org_b.id, user_id=user_b.id, role_id=role_b.id,
                                status="active"))
        await session.commit()

    fake = FakeRedis()
    monkeypatch.setattr(dependencies, "get_redis", lambda: fake)
    store = SessionStore(fake)
    session_id_b = await store.create({"user_id": str(user_b.id), "organization_id": str(org_b.id)})
    cookie_b = sign_session_id(session_id_b)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp_b = await client.get(f"/meters/{meter_id}", cookies={COOKIE_NAME: cookie_b})
    assert resp_b.status_code == 404
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_meters_route_detail.py::test_org_b_gets_404_reading_org_as_meter -q`
Expected: PASS already (Task 33's RLS + Task 41's org-scoped query already enforce this) — run to
confirm green, then keep as the permanent HTTP-level cross-org regression test for `meters`,
satisfying the phase-advance criterion's literal "org-A/org-B meters" example.

**Step 3-5:** No new implementation.
Run: `pytest tests/integration/test_meters_route_detail.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "test: add cross-org 404 isolation test for GET /meters/{id}"`

---

### Task 43: `PATCH /meters/{meter_id}`

**Files:**
- Modify: `backend/app/api/routes_meters.py`
- Test: `backend/tests/integration/test_meters_route_update.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_meters_route_update.py
import uuid
import pytest
from httpx import ASGITransport, AsyncClient
from fakeredis.aioredis import FakeRedis
from sqlalchemy import select
from app.main import app
from app.auth import dependencies
from app.auth.session import SessionStore
from app.auth.cookies import sign_session_id, COOKIE_NAME
from app.db import AsyncSessionLocal
from app.seed import seed_all, DEMO_USER_EMAIL
from app.models.user import User
from app.models.membership import Membership


async def _admin_cookie(monkeypatch):
    async with AsyncSessionLocal() as session:
        await seed_all(session)
        await session.commit()
        admin = (await session.execute(select(User).where(User.email == DEMO_USER_EMAIL))).scalar_one()
        membership = (await session.execute(
            select(Membership).where(Membership.user_id == admin.id))).scalar_one()
    fake = FakeRedis()
    monkeypatch.setattr(dependencies, "get_redis", lambda: fake)
    store = SessionStore(fake)
    session_id = await store.create(
        {"user_id": str(admin.id), "organization_id": str(membership.organization_id)})
    return sign_session_id(session_id)


@pytest.mark.asyncio
async def test_patch_meter_updates_status_and_utility_account(monkeypatch):
    cookie = await _admin_cookie(monkeypatch)
    suffix = uuid.uuid4()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        site = (await client.post("/sites", json={"name": f"Patch Meter Site {suffix}", "area_m2": 1},
                                   cookies={COOKIE_NAME: cookie})).json()
        ua = (await client.post(
            "/utility-accounts",
            json={"site_id": site["id"], "utility_provider_name": "Light", "account_number": "1"},
            cookies={COOKIE_NAME: cookie})).json()
        created = await client.post(
            "/meters", json={"site_id": site["id"], "serial_number": f"SN-{suffix}"},
            cookies={COOKIE_NAME: cookie})
        meter_id = created.json()["id"]

        resp = await client.patch(
            f"/meters/{meter_id}",
            json={"status": "inactive", "utility_account_id": ua["id"]},
            cookies={COOKIE_NAME: cookie},
        )
    assert resp.status_code == 200
    assert resp.json()["status"] == "inactive"
    assert resp.json()["utility_account_id"] == ua["id"]
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_meters_route_update.py -q`
Expected: FAIL with `405 Method Not Allowed` (no PATCH route yet).

**Step 3: Write minimal implementation**
```python
# backend/app/api/routes_meters.py (append)
class MeterUpdateRequest(BaseModel):
    utility_account_id: uuid.UUID | None = None
    meter_type: str | None = None
    unit: str | None = None
    status: str | None = None


@router.patch("/meters/{meter_id}")
async def update_meter(
    meter_id: uuid.UUID,
    payload: MeterUpdateRequest,
    session: dict = Depends(require_permission("meters.write")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    meter = (await db.execute(
        select(Meter).where(Meter.id == meter_id, Meter.organization_id == organization_id)
    )).scalar_one_or_none()
    if meter is None:
        raise HTTPException(status_code=404, detail="meter not found")
    for field_name, value in payload.model_dump(exclude_unset=True).items():
        setattr(meter, field_name, value)
    await db.commit()
    return _meter_to_dict(meter)
```

**Step 4: Run test to verify it passes**
Run: `pytest tests/integration/test_meters_route_update.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add PATCH /meters/{meter_id} route"`

---

### Task 44: `frontend/lib/meters.ts` API functions

**Files:**
- Create: `frontend/lib/meters.ts`
- Test: `frontend/lib/meters.test.ts`

**Step 1: Write the failing test**
```ts
// frontend/lib/meters.test.ts
import { describe, it, expect, vi, afterEach } from "vitest";
import * as api from "./api";
import {
  listMeters, getMeter, createMeter, updateMeter, listUtilityAccounts, createUtilityAccount,
} from "./meters";

afterEach(() => vi.restoreAllMocks());

describe("meters API functions", () => {
  it("createMeter posts to /meters", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ id: "m1" });
    await createMeter({ site_id: "s1", serial_number: "SN-1" });
    expect(spy).toHaveBeenCalledWith(
      "/meters", { method: "POST", json: { site_id: "s1", serial_number: "SN-1" } }
    );
  });

  it("listMeters gets /meters with optional site filter", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue([]);
    await listMeters("s1");
    expect(spy).toHaveBeenCalledWith("/meters?site_id=s1");
  });

  it("getMeter gets /meters/{id}", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ id: "m1" });
    await getMeter("m1");
    expect(spy).toHaveBeenCalledWith("/meters/m1");
  });

  it("updateMeter patches /meters/{id}", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ id: "m1" });
    await updateMeter("m1", { status: "inactive" });
    expect(spy).toHaveBeenCalledWith("/meters/m1", { method: "PATCH", json: { status: "inactive" } });
  });

  it("listUtilityAccounts gets /utility-accounts filtered by site", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue([]);
    await listUtilityAccounts("s1");
    expect(spy).toHaveBeenCalledWith("/utility-accounts?site_id=s1");
  });

  it("createUtilityAccount posts to /utility-accounts", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ id: "ua1" });
    await createUtilityAccount({ site_id: "s1", utility_provider_name: "Light", account_number: "1" });
    expect(spy).toHaveBeenCalledWith("/utility-accounts", {
      method: "POST", json: { site_id: "s1", utility_provider_name: "Light", account_number: "1" },
    });
  });
});
```

**Step 2: Run test to verify it fails**
Run: `cd frontend && npm test -- lib/meters.test.ts`
Expected: FAIL with `Cannot find module './meters'`

**Step 3: Write minimal implementation**
```ts
// frontend/lib/meters.ts
import { apiFetch } from "./api";

export interface Meter {
  id: string;
  organization_id: string;
  site_id: string;
  utility_account_id: string | null;
  integration_id: string | null;
  serial_number: string;
  meter_type: string;
  unit: string;
  status: string;
}

export interface MeterWritePayload {
  site_id: string;
  serial_number: string;
  utility_account_id?: string;
  meter_type?: string;
  unit?: string;
  status?: string;
}

export interface UtilityAccount {
  id: string;
  organization_id: string;
  site_id: string;
  utility_provider_name: string;
  account_number: string;
  commodity: string;
  status: string;
}

export function listMeters(siteId?: string): Promise<Meter[]> {
  return apiFetch<Meter[]>(siteId ? `/meters?site_id=${siteId}` : "/meters");
}

export function getMeter(id: string): Promise<Meter> {
  return apiFetch<Meter>(`/meters/${id}`);
}

export function createMeter(payload: MeterWritePayload): Promise<Meter> {
  return apiFetch<Meter>("/meters", { method: "POST", json: payload });
}

export function updateMeter(id: string, payload: Partial<MeterWritePayload>): Promise<Meter> {
  return apiFetch<Meter>(`/meters/${id}`, { method: "PATCH", json: payload });
}

export function listUtilityAccounts(siteId?: string): Promise<UtilityAccount[]> {
  return apiFetch<UtilityAccount[]>(siteId ? `/utility-accounts?site_id=${siteId}` : "/utility-accounts");
}

export function createUtilityAccount(payload: {
  site_id: string; utility_provider_name: string; account_number: string; commodity?: string;
}): Promise<UtilityAccount> {
  return apiFetch<UtilityAccount>("/utility-accounts", { method: "POST", json: payload });
}
```

**Step 4: Run test to verify it passes**
Run: `cd frontend && npm test -- lib/meters.test.ts`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add meters/utility-accounts frontend API client functions"`

---

### Task 45: Tela 7 — `MeterForm` component

**Files:**
- Create: `frontend/components/MeterForm.tsx`
- Test: `frontend/components/MeterForm.test.tsx`

**Step 1: Write the failing test**
```tsx
// frontend/components/MeterForm.test.tsx
import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import * as metersApi from "../lib/meters";
import { MeterForm } from "./MeterForm";

afterEach(() => vi.restoreAllMocks());

describe("MeterForm", () => {
  it("submits site_id (pre-filled) and serial_number to createMeter", async () => {
    vi.spyOn(metersApi, "listUtilityAccounts").mockResolvedValue([]);
    const createSpy = vi.spyOn(metersApi, "createMeter").mockResolvedValue({
      id: "m1", organization_id: "o1", site_id: "s1", utility_account_id: null,
      integration_id: null, serial_number: "SN-1", meter_type: "submeter", unit: "kWh",
      status: "active",
    });
    const onCreated = vi.fn();

    render(<MeterForm siteId="s1" onCreated={onCreated} />);
    fireEvent.change(screen.getByLabelText("Número de série"), { target: { value: "SN-1" } });
    fireEvent.click(screen.getByRole("button", { name: "Salvar medidor" }));

    await waitFor(() => expect(createSpy).toHaveBeenCalledWith(
      expect.objectContaining({ site_id: "s1", serial_number: "SN-1" })
    ));
    expect(onCreated).toHaveBeenCalledWith(expect.objectContaining({ id: "m1" }));
  });
});
```

**Step 2: Run test to verify it fails**
Run: `cd frontend && npm test -- components/MeterForm.test.tsx`
Expected: FAIL with `Cannot find module './MeterForm'`

**Step 3: Write minimal implementation**
```tsx
// frontend/components/MeterForm.tsx
"use client";
import { useEffect, useState } from "react";
import { createMeter, listUtilityAccounts, Meter, UtilityAccount } from "../lib/meters";

export function MeterForm({ siteId, onCreated }: { siteId: string; onCreated: (meter: Meter) => void }) {
  const [serialNumber, setSerialNumber] = useState("");
  const [utilityAccountId, setUtilityAccountId] = useState("");
  const [meterType, setMeterType] = useState("submeter");
  const [unit, setUnit] = useState("kWh");
  const [utilityAccounts, setUtilityAccounts] = useState<UtilityAccount[]>([]);

  useEffect(() => {
    listUtilityAccounts(siteId).then(setUtilityAccounts);
  }, [siteId]);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    const meter = await createMeter({
      site_id: siteId,
      serial_number: serialNumber,
      meter_type: meterType,
      unit,
      ...(utilityAccountId ? { utility_account_id: utilityAccountId } : {}),
    });
    onCreated(meter);
  }

  return (
    <form onSubmit={handleSubmit}>
      <label htmlFor="meter-serial">Número de série</label>
      <input id="meter-serial" aria-label="Número de série" value={serialNumber}
             onChange={(e) => setSerialNumber(e.target.value)} />

      <label htmlFor="meter-type">Tipo de medidor</label>
      <select id="meter-type" aria-label="Tipo de medidor" value={meterType}
              onChange={(e) => setMeterType(e.target.value)}>
        <option value="utility_billing">Faturamento</option>
        <option value="submeter">Submedidor</option>
        <option value="equipment">Equipamento</option>
      </select>

      <label htmlFor="meter-unit">Unidade</label>
      <select id="meter-unit" aria-label="Unidade" value={unit} onChange={(e) => setUnit(e.target.value)}>
        <option value="kWh">kWh</option>
        <option value="kW">kW</option>
        <option value="m3">m³</option>
      </select>

      <label htmlFor="meter-utility-account">Conta de concessionária</label>
      <select id="meter-utility-account" aria-label="Conta de concessionária" value={utilityAccountId}
              onChange={(e) => setUtilityAccountId(e.target.value)}>
        <option value="">Nenhuma (submedidor)</option>
        {utilityAccounts.map((ua) => (
          <option key={ua.id} value={ua.id}>{ua.utility_provider_name} — {ua.account_number}</option>
        ))}
      </select>

      <button type="submit">Salvar medidor</button>
    </form>
  );
}
```

**Step 4: Run test to verify it passes**
Run: `cd frontend && npm test -- components/MeterForm.test.tsx`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add MeterForm component (tela 7)"`

---

### Task 46: Tela 7 — `/meters/new` page (reads `?site_id=`)

**Files:**
- Create: `frontend/app/meters/new/page.tsx`
- Test: `frontend/app/meters/new/page.test.tsx`

**Step 1: Write the failing test**
```tsx
// frontend/app/meters/new/page.test.tsx
import { describe, it, expect, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import * as metersApi from "../../../lib/meters";

vi.mock("next/navigation", () => ({
  useSearchParams: () => new URLSearchParams("site_id=s1"),
  useRouter: () => ({ push: vi.fn() }),
}));

import NewMeterPage from "./page";

describe("NewMeterPage", () => {
  it("renders the MeterForm pre-filled from the site_id query param (tela 7)", () => {
    vi.spyOn(metersApi, "listUtilityAccounts").mockResolvedValue([]);
    render(<NewMeterPage />);
    expect(screen.getByRole("button", { name: "Salvar medidor" })).toBeInTheDocument();
  });
});
```

**Step 2: Run test to verify it fails**
Run: `cd frontend && npm test -- app/meters/new/page.test.tsx`
Expected: FAIL with `Cannot find module './page'`

**Step 3: Write minimal implementation**
```tsx
// frontend/app/meters/new/page.tsx
"use client";
import { useRouter, useSearchParams } from "next/navigation";
import { MeterForm } from "../../../components/MeterForm";

export default function NewMeterPage() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const siteId = searchParams.get("site_id") ?? "";

  return (
    <main>
      <h1>Novo medidor</h1>
      <MeterForm siteId={siteId} onCreated={() => router.push("/meters")} />
    </main>
  );
}
```

**Step 4: Run test to verify it passes**
Run: `cd frontend && npm test -- app/meters/new/page.test.tsx`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: wire tela 7 (novo medidor) page"`

---

### Task 47: Tela 6 — Utility account quick-create on `SiteDetail`

**Files:**
- Modify: `frontend/components/SiteDetail.tsx`
- Modify: `frontend/components/SiteDetail.test.tsx`

**Step 1: Write the failing test**
```tsx
// frontend/components/SiteDetail.test.tsx (append)
it("creates a utility account inline via the quick-create widget", async () => {
  const { fireEvent, waitFor } = await import("@testing-library/react");
  const metersApi = await import("../lib/meters");
  vi.spyOn(metersApi, "listUtilityAccounts").mockResolvedValue([]);
  const createSpy = vi.spyOn(metersApi, "createUtilityAccount").mockResolvedValue({
    id: "ua1", organization_id: "o1", site_id: "s1", utility_provider_name: "Light",
    account_number: "1", commodity: "electricity", status: "active",
  });

  render(<SiteDetail siteId="s1" />);
  await waitFor(() => expect(screen.getByText("Loja Centro")).toBeInTheDocument());

  fireEvent.change(screen.getByLabelText("Concessionária"), { target: { value: "Light" } });
  fireEvent.change(screen.getByLabelText("Número da conta"), { target: { value: "1" } });
  fireEvent.click(screen.getByRole("button", { name: "Nova conta de concessionária" }));

  await waitFor(() => expect(createSpy).toHaveBeenCalledWith(
    expect.objectContaining({ site_id: "s1", utility_provider_name: "Light", account_number: "1" })
  ));
});
```

**Step 2: Run test to verify it fails**
Run: `cd frontend && npm test -- components/SiteDetail.test.tsx`
Expected: FAIL — "Concessionária"/"Número da conta" labels and the button don't exist yet.

**Step 3: Write minimal implementation**
```tsx
// frontend/components/SiteDetail.tsx (replace file contents)
"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { getSite, Site } from "../lib/sites";
import { createUtilityAccount, listUtilityAccounts, UtilityAccount } from "../lib/meters";

export function SiteDetail({ siteId }: { siteId: string }) {
  const [site, setSite] = useState<Site | null>(null);
  const [utilityAccounts, setUtilityAccounts] = useState<UtilityAccount[]>([]);
  const [providerName, setProviderName] = useState("");
  const [accountNumber, setAccountNumber] = useState("");

  useEffect(() => {
    getSite(siteId).then(setSite);
    listUtilityAccounts(siteId).then(setUtilityAccounts);
  }, [siteId]);

  async function handleCreateUtilityAccount() {
    const ua = await createUtilityAccount({
      site_id: siteId, utility_provider_name: providerName, account_number: accountNumber,
    });
    setUtilityAccounts((prev) => [...prev, ua]);
    setProviderName("");
    setAccountNumber("");
  }

  if (!site) return <p>Carregando...</p>;

  return (
    <div>
      <h2>{site.name}</h2>
      <dl>
        <dt>Tipo</dt><dd>{site.type}</dd>
        <dt>Área (m²)</dt><dd>{site.area_m2}</dd>
        <dt>Status</dt><dd>{site.status}</dd>
      </dl>

      <h3>Contas de concessionária</h3>
      <ul>
        {utilityAccounts.map((ua) => (
          <li key={ua.id}>{ua.utility_provider_name} — {ua.account_number}</li>
        ))}
      </ul>
      <div>
        <label htmlFor="ua-provider">Concessionária</label>
        <input id="ua-provider" aria-label="Concessionária" value={providerName}
               onChange={(e) => setProviderName(e.target.value)} />
        <label htmlFor="ua-account-number">Número da conta</label>
        <input id="ua-account-number" aria-label="Número da conta" value={accountNumber}
               onChange={(e) => setAccountNumber(e.target.value)} />
        <button type="button" onClick={handleCreateUtilityAccount}>
          Nova conta de concessionária
        </button>
      </div>

      <Link href={`/meters/new?site_id=${site.id}`}>Novo medidor</Link>
    </div>
  );
}
```

**Step 4: Run test to verify it passes**
Run: `cd frontend && npm test -- components/SiteDetail.test.tsx`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add utility account quick-create to tela 6 site detail"`

---

### Task 48: Tela 6 — meters section on `SiteDetail`

**Files:**
- Modify: `frontend/components/SiteDetail.tsx`
- Modify: `frontend/components/SiteDetail.test.tsx`

**Step 1: Write the failing test**
```tsx
// frontend/components/SiteDetail.test.tsx (append)
it("lists the site's meters", async () => {
  const { waitFor } = await import("@testing-library/react");
  const metersApi = await import("../lib/meters");
  vi.spyOn(metersApi, "listUtilityAccounts").mockResolvedValue([]);
  vi.spyOn(metersApi, "listMeters").mockResolvedValue([
    { id: "m1", organization_id: "o1", site_id: "s1", utility_account_id: null,
      integration_id: null, serial_number: "SN-42", meter_type: "submeter", unit: "kWh",
      status: "active" },
  ]);

  render(<SiteDetail siteId="s1" />);
  await waitFor(() => expect(screen.getByText("SN-42")).toBeInTheDocument());
});
```

**Step 2: Run test to verify it fails**
Run: `cd frontend && npm test -- components/SiteDetail.test.tsx`
Expected: FAIL — `SN-42` is never rendered (no meters section yet).

**Step 3: Write minimal implementation**
```tsx
// frontend/components/SiteDetail.tsx (modify)
import { createUtilityAccount, listUtilityAccounts, listMeters, Meter, UtilityAccount } from "../lib/meters";
// ... add state + effect:
const [meters, setMeters] = useState<Meter[]>([]);
useEffect(() => {
  listMeters(siteId).then(setMeters);
}, [siteId]);
// ... add JSX section before the closing </div>, after the utility accounts block:
<h3>Medidores</h3>
<ul>
  {meters.map((m) => (
    <li key={m.id}>{m.serial_number} ({m.unit}) — {m.status}</li>
  ))}
</ul>
```

**Step 4: Run test to verify it passes**
Run: `cd frontend && npm test -- components/SiteDetail.test.tsx`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add meters section to tela 6 site detail"`

---

# Part C — M1-3: Manual reading ingestion + tela 8 (minimal, non-IoT) + ADRs

### Task 49: `FileStorage` abstract interface

**Files:**
- Create: `backend/app/storage/__init__.py`
- Create: `backend/app/storage/base.py`
- Test: `backend/tests/test_storage_base.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_storage_base.py
import pytest


def test_file_storage_is_abstract_and_defines_save_and_load():
    from app.storage.base import FileStorage
    with pytest.raises(TypeError):
        FileStorage()  # cannot instantiate the abstract base directly
    assert hasattr(FileStorage, "save")
    assert hasattr(FileStorage, "load")
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/test_storage_base.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.storage'`

**Step 3: Write minimal implementation**
```python
# backend/app/storage/__init__.py
```
```python
# backend/app/storage/base.py
from abc import ABC, abstractmethod


class FileStorage(ABC):
    """Object storage interface (ADR-0006). Callers depend only on this contract;
    `LocalFileStorage` (dev-mode) and a future `S3FileStorage` are interchangeable behind it.
    """

    @abstractmethod
    def save(self, key: str, content: bytes) -> None:
        ...

    @abstractmethod
    def load(self, key: str) -> bytes:
        ...
```

**Step 4: Run test to verify it passes**
Run: `pytest tests/test_storage_base.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add FileStorage abstract interface"`

---

### Task 50: `LocalFileStorage` implementation

**Files:**
- Create: `backend/app/storage/local.py`
- Test: `backend/tests/test_storage_local.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_storage_local.py
import uuid


def test_local_file_storage_roundtrips_content(tmp_path):
    from app.storage.local import LocalFileStorage
    storage = LocalFileStorage(base_dir=str(tmp_path))
    key = f"org/{uuid.uuid4()}/readings.csv"
    storage.save(key, b"meter_serial_number,ts,value,unit,reading_type\n")
    assert storage.load(key) == b"meter_serial_number,ts,value,unit,reading_type\n"


def test_local_file_storage_creates_intermediate_directories(tmp_path):
    from app.storage.local import LocalFileStorage
    storage = LocalFileStorage(base_dir=str(tmp_path))
    storage.save("a/b/c/file.txt", b"hello")
    assert (tmp_path / "a" / "b" / "c" / "file.txt").read_bytes() == b"hello"
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/test_storage_local.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.storage.local'`

**Step 3: Write minimal implementation**
```python
# backend/app/storage/local.py
from pathlib import Path
from app.storage.base import FileStorage


class LocalFileStorage(FileStorage):
    """Dev-mode object storage backend: writes under a local directory on disk.
    See ADR-0006 — this is a deliberate, reversible stand-in for the S3-compatible
    (MinIO dev / S3-R2 prod) storage `architecture.md` already decided on, not a
    contradiction of it; swapping in an `S3FileStorage` later needs no caller changes.
    """

    def __init__(self, base_dir: str):
        self.base_dir = Path(base_dir)

    def _path_for(self, key: str) -> Path:
        path = self.base_dir / key
        path.parent.mkdir(parents=True, exist_ok=True)
        return path

    def save(self, key: str, content: bytes) -> None:
        self._path_for(key).write_bytes(content)

    def load(self, key: str) -> bytes:
        return self._path_for(key).read_bytes()
```

**Step 4: Run test to verify it passes**
Run: `pytest tests/test_storage_local.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add LocalFileStorage dev-mode implementation"`

---

### Task 51: `file_storage_dir` setting

**Files:**
- Modify: `backend/app/config.py`
- Test: `backend/tests/test_config.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_config.py (append)
def test_settings_have_a_file_storage_dir_default_and_override(monkeypatch):
    from app.config import Settings
    assert Settings().file_storage_dir == "./var/storage"
    monkeypatch.setenv("VOLTAI_FILE_STORAGE_DIR", "/tmp/voltai-storage-test")
    assert Settings().file_storage_dir == "/tmp/voltai-storage-test"
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/test_config.py -q`
Expected: FAIL with `AttributeError: 'Settings' object has no attribute 'file_storage_dir'`

**Step 3: Write minimal implementation**
```python
# backend/app/config.py (add field to Settings)
    file_storage_dir: str = "./var/storage"
```

**Step 4: Run test to verify it passes**
Run: `pytest tests/test_config.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add file_storage_dir setting"`

---

### Task 52: `get_file_storage()` lazy-singleton factory

**Files:**
- Modify: `backend/app/storage/__init__.py`
- Test: `backend/tests/test_storage_factory.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_storage_factory.py
def test_get_file_storage_returns_same_local_instance_on_repeat_calls():
    from app.storage import get_file_storage, _reset_file_storage_for_tests
    from app.storage.local import LocalFileStorage
    _reset_file_storage_for_tests()
    first = get_file_storage()
    second = get_file_storage()
    assert first is second
    assert isinstance(first, LocalFileStorage)
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/test_storage_factory.py -q`
Expected: FAIL with `ImportError: cannot import name 'get_file_storage'`

**Step 3: Write minimal implementation**
```python
# backend/app/storage/__init__.py
from app.config import settings
from app.storage.base import FileStorage
from app.storage.local import LocalFileStorage

_file_storage: FileStorage | None = None


def get_file_storage() -> FileStorage:
    global _file_storage
    if _file_storage is None:
        _file_storage = LocalFileStorage(base_dir=settings.file_storage_dir)
    return _file_storage


def _reset_file_storage_for_tests() -> None:
    global _file_storage
    _file_storage = None
```

**Step 4: Run test to verify it passes**
Run: `pytest tests/test_storage_factory.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add get_file_storage lazy-singleton factory"`

---

### Task 53: `File` model

**Files:**
- Create: `backend/app/models/file.py`
- Modify: `backend/app/models/__init__.py`
- Test: `backend/tests/test_models_file.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_models_file.py
def test_files_table_has_expected_columns_and_purpose_check():
    from app.models.file import File
    cols = {c.name for c in File.__table__.columns}
    assert {"id", "organization_id", "bucket_key", "original_filename", "mime_type",
            "size_bytes", "uploaded_by_user_id", "purpose", "created_at", "updated_at"} <= cols
    constraint_names = {c.name for c in File.__table__.constraints}
    assert "ck_files_purpose" in constraint_names
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/test_models_file.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.models.file'`

**Step 3: Write minimal implementation**
```python
# backend/app/models/file.py
import uuid
from datetime import datetime
from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column
from app.models.base import Base


class File(Base):
    __tablename__ = "files"
    __table_args__ = (
        CheckConstraint(
            "purpose IN ('bill_source','evidence','export','other','reading_source')",
            name="ck_files_purpose",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True,
                                           server_default=func.gen_random_uuid())
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False)
    bucket_key: Mapped[str] = mapped_column(nullable=False)
    original_filename: Mapped[str] = mapped_column(nullable=False)
    mime_type: Mapped[str] = mapped_column(nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    uploaded_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=True)
    purpose: Mapped[str] = mapped_column(nullable=False, server_default="other")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                  server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                  server_default=func.now(),
                                                  onupdate=func.now(), nullable=False)
```
```python
# backend/app/models/__init__.py (append)
from app.models.file import File  # noqa: F401
```

**Step 4: Run test to verify it passes**
Run: `pytest tests/test_models_file.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add File model"`

---

### Task 54: Migration `0020_create_files`

**Files:**
- Create: `backend/migrations/versions/0020_create_files.py`
- Test: `backend/tests/integration/test_migration_files.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_migration_files.py
import uuid
import pytest
from sqlalchemy import text
from app.db import engine


@pytest.mark.asyncio
async def test_files_table_rejects_unknown_purpose():
    async with engine.begin() as conn:
        org_id = (await conn.execute(text(
            f"INSERT INTO organizations (name) VALUES ('Files Migration Org {uuid.uuid4()}') "
            "RETURNING id"))).scalar()
        with pytest.raises(Exception):
            await conn.execute(text(
                "INSERT INTO files (organization_id, bucket_key, original_filename, mime_type, "
                "size_bytes, purpose) VALUES (:o, 'k', 'f.csv', 'text/csv', 10, 'nonsense')"),
                {"o": org_id})


@pytest.mark.asyncio
async def test_files_table_accepts_reading_source_purpose():
    async with engine.begin() as conn:
        org_id = (await conn.execute(text(
            f"INSERT INTO organizations (name) VALUES ('Files Migration Org 2 {uuid.uuid4()}') "
            "RETURNING id"))).scalar()
        file_id = (await conn.execute(text(
            "INSERT INTO files (organization_id, bucket_key, original_filename, mime_type, "
            "size_bytes, purpose) VALUES (:o, 'k', 'f.csv', 'text/csv', 10, 'reading_source') "
            "RETURNING id"), {"o": org_id})).scalar()
        assert file_id is not None
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_migration_files.py -q`
Expected: FAIL with `UndefinedTable: relation "files" does not exist`

**Step 3: Write minimal implementation**
```python
# backend/migrations/versions/0020_create_files.py
"""create files"""
from alembic import op
import sqlalchemy as sa

revision = "0020"
down_revision = "0019"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "files",
        sa.Column("id", sa.dialects.postgresql.UUID(as_uuid=True), primary_key=True,
                   server_default=sa.text("gen_random_uuid()")),
        sa.Column("organization_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("bucket_key", sa.Text, nullable=False),
        sa.Column("original_filename", sa.Text, nullable=False),
        sa.Column("mime_type", sa.Text, nullable=False),
        sa.Column("size_bytes", sa.BigInteger, nullable=False),
        sa.Column("uploaded_by_user_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("users.id"), nullable=True),
        sa.Column("purpose", sa.Text, nullable=False, server_default="other"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                   server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False,
                   server_default=sa.text("now()")),
        sa.CheckConstraint(
            "purpose IN ('bill_source','evidence','export','other','reading_source')",
            name="ck_files_purpose",
        ),
    )


def downgrade() -> None:
    op.drop_table("files")
```

**Step 4: Run to verify it passes**
Run: `alembic upgrade head && pytest tests/integration/test_migration_files.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add files migration"`

---

### Task 55: Migration `0021_rls_files`

**Files:**
- Create: `backend/migrations/versions/0021_rls_files.py`
- Test: `backend/tests/integration/test_rls_files.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_rls_files.py
import uuid
import pytest
from sqlalchemy import text
from app.db import tenant_scoped_session


@pytest.mark.asyncio
async def test_org_a_cannot_read_org_b_file():
    suffix = uuid.uuid4()
    async for session in tenant_scoped_session(None):
        rows = (await session.execute(text(
            "INSERT INTO organizations (name) VALUES "
            f"('Files Iso A {suffix}'), ('Files Iso B {suffix}') RETURNING id, name"
        ))).all()
        await session.commit()
    by_name = {name: str(oid) for oid, name in rows}
    org_a_id = by_name[f"Files Iso A {suffix}"]
    org_b_id = by_name[f"Files Iso B {suffix}"]

    async for session in tenant_scoped_session(org_a_id):
        file_id = (await session.execute(text(
            "INSERT INTO files (organization_id, bucket_key, original_filename, mime_type, "
            "size_bytes, purpose) VALUES (:o, 'k', 'f.csv', 'text/csv', 10, 'other') "
            "RETURNING id"), {"o": org_a_id})).scalar()
        await session.commit()

    async for session in tenant_scoped_session(org_b_id):
        result = await session.execute(text("SELECT id FROM files WHERE id = :f"), {"f": file_id})
        assert result.first() is None
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_rls_files.py -q`
Expected: FAIL — visible cross-org without RLS.

**Step 3: Write minimal implementation**
```python
# backend/migrations/versions/0021_rls_files.py
"""enable row-level security on files"""
from alembic import op

revision = "0021"
down_revision = "0020"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE files ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE files FORCE ROW LEVEL SECURITY")
    op.execute("""
        CREATE POLICY files_isolation ON files
        USING (organization_id = NULLIF(current_setting('app.current_org', true), '')::uuid)
    """)


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS files_isolation ON files")
    op.execute("ALTER TABLE files DISABLE ROW LEVEL SECURITY")
```

**Step 4: Run to verify it passes**
Run: `alembic upgrade head && pytest tests/integration/test_rls_files.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: enable RLS isolation policy on files"`

---

### Task 56: `DataSource` model

**Files:**
- Create: `backend/app/models/data_source.py`
- Modify: `backend/app/models/__init__.py`
- Test: `backend/tests/test_models_data_source.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_models_data_source.py
def test_data_sources_table_has_expected_columns_and_type_check():
    from app.models.data_source import DataSource
    cols = {c.name for c in DataSource.__table__.columns}
    assert {"id", "organization_id", "type", "name", "integration_id",
            "created_at", "updated_at"} <= cols
    constraint_names = {c.name for c in DataSource.__table__.constraints}
    assert "ck_data_sources_type" in constraint_names
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/test_models_data_source.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.models.data_source'`

**Step 3: Write minimal implementation**
```python
# backend/app/models/data_source.py
import uuid
from datetime import datetime
from sqlalchemy import CheckConstraint, DateTime, ForeignKey, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column
from app.models.base import Base


class DataSource(Base):
    __tablename__ = "data_sources"
    __table_args__ = (
        CheckConstraint("type IN ('manual_upload','spreadsheet','iot_connector','api')",
                         name="ck_data_sources_type"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True,
                                           server_default=func.gen_random_uuid())
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False)
    type: Mapped[str] = mapped_column(nullable=False, server_default="manual_upload")
    name: Mapped[str] = mapped_column(nullable=False)
    # No FK yet: the `integrations` table doesn't exist until Fase 10 (same reasoning as
    # `meters.integration_id`, see Task 31).
    integration_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                  server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                  server_default=func.now(),
                                                  onupdate=func.now(), nullable=False)
```
```python
# backend/app/models/__init__.py (append)
from app.models.data_source import DataSource  # noqa: F401
```

**Step 4: Run test to verify it passes**
Run: `pytest tests/test_models_data_source.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add DataSource model"`

---

### Task 57: Migration `0022_create_data_sources`

**Files:**
- Create: `backend/migrations/versions/0022_create_data_sources.py`
- Test: `backend/tests/integration/test_migration_data_sources.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_migration_data_sources.py
import uuid
import pytest
from sqlalchemy import text
from app.db import engine


@pytest.mark.asyncio
async def test_data_sources_table_rejects_unknown_type():
    async with engine.begin() as conn:
        org_id = (await conn.execute(text(
            f"INSERT INTO organizations (name) VALUES ('DS Migration Org {uuid.uuid4()}') "
            "RETURNING id"))).scalar()
        with pytest.raises(Exception):
            await conn.execute(text(
                "INSERT INTO data_sources (organization_id, type, name) VALUES (:o, 'carrier_pigeon', 'x')"),
                {"o": org_id})


@pytest.mark.asyncio
async def test_data_sources_table_accepts_spreadsheet_type():
    async with engine.begin() as conn:
        org_id = (await conn.execute(text(
            f"INSERT INTO organizations (name) VALUES ('DS Migration Org 2 {uuid.uuid4()}') "
            "RETURNING id"))).scalar()
        ds_id = (await conn.execute(text(
            "INSERT INTO data_sources (organization_id, type, name) VALUES (:o, 'spreadsheet', 'upload') "
            "RETURNING id"), {"o": org_id})).scalar()
        assert ds_id is not None
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_migration_data_sources.py -q`
Expected: FAIL with `UndefinedTable: relation "data_sources" does not exist`

**Step 3: Write minimal implementation**
```python
# backend/migrations/versions/0022_create_data_sources.py
"""create data_sources"""
from alembic import op
import sqlalchemy as sa

revision = "0022"
down_revision = "0021"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "data_sources",
        sa.Column("id", sa.dialects.postgresql.UUID(as_uuid=True), primary_key=True,
                   server_default=sa.text("gen_random_uuid()")),
        sa.Column("organization_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("type", sa.Text, nullable=False, server_default="manual_upload"),
        sa.Column("name", sa.Text, nullable=False),
        sa.Column("integration_id", sa.dialects.postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                   server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False,
                   server_default=sa.text("now()")),
        sa.CheckConstraint("type IN ('manual_upload','spreadsheet','iot_connector','api')",
                            name="ck_data_sources_type"),
    )


def downgrade() -> None:
    op.drop_table("data_sources")
```

**Step 4: Run to verify it passes**
Run: `alembic upgrade head && pytest tests/integration/test_migration_data_sources.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add data_sources migration"`

---

### Task 58: Migration `0023_rls_data_sources`

**Files:**
- Create: `backend/migrations/versions/0023_rls_data_sources.py`
- Test: `backend/tests/integration/test_rls_data_sources.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_rls_data_sources.py
import uuid
import pytest
from sqlalchemy import text
from app.db import tenant_scoped_session


@pytest.mark.asyncio
async def test_org_a_cannot_read_org_b_data_source():
    suffix = uuid.uuid4()
    async for session in tenant_scoped_session(None):
        rows = (await session.execute(text(
            "INSERT INTO organizations (name) VALUES "
            f"('DS Iso A {suffix}'), ('DS Iso B {suffix}') RETURNING id, name"
        ))).all()
        await session.commit()
    by_name = {name: str(oid) for oid, name in rows}
    org_a_id = by_name[f"DS Iso A {suffix}"]
    org_b_id = by_name[f"DS Iso B {suffix}"]

    async for session in tenant_scoped_session(org_a_id):
        ds_id = (await session.execute(text(
            "INSERT INTO data_sources (organization_id, type, name) VALUES (:o, 'spreadsheet', 'x') "
            "RETURNING id"), {"o": org_a_id})).scalar()
        await session.commit()

    async for session in tenant_scoped_session(org_b_id):
        result = await session.execute(text("SELECT id FROM data_sources WHERE id = :d"), {"d": ds_id})
        assert result.first() is None
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_rls_data_sources.py -q`
Expected: FAIL — visible cross-org without RLS.

**Step 3: Write minimal implementation**
```python
# backend/migrations/versions/0023_rls_data_sources.py
"""enable row-level security on data_sources"""
from alembic import op

revision = "0023"
down_revision = "0022"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE data_sources ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE data_sources FORCE ROW LEVEL SECURITY")
    op.execute("""
        CREATE POLICY data_sources_isolation ON data_sources
        USING (organization_id = NULLIF(current_setting('app.current_org', true), '')::uuid)
    """)


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS data_sources_isolation ON data_sources")
    op.execute("ALTER TABLE data_sources DISABLE ROW LEVEL SECURITY")
```

**Step 4: Run to verify it passes**
Run: `alembic upgrade head && pytest tests/integration/test_rls_data_sources.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: enable RLS isolation policy on data_sources"`

---

### Task 59: `IngestionBatch` model

**Files:**
- Create: `backend/app/models/ingestion_batch.py`
- Modify: `backend/app/models/__init__.py`
- Test: `backend/tests/test_models_ingestion_batch.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_models_ingestion_batch.py
def test_ingestion_batches_table_has_expected_columns_and_status_check():
    from app.models.ingestion_batch import IngestionBatch
    cols = {c.name for c in IngestionBatch.__table__.columns}
    assert {"id", "organization_id", "data_source_id", "status", "started_at", "finished_at",
            "error_summary", "row_count", "error_count", "created_at", "updated_at"} <= cols
    assert IngestionBatch.__table__.c.data_source_id.nullable is False
    constraint_names = {c.name for c in IngestionBatch.__table__.constraints}
    assert "ck_ingestion_batches_status" in constraint_names
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/test_models_ingestion_batch.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.models.ingestion_batch'`

**Step 3: Write minimal implementation**
```python
# backend/app/models/ingestion_batch.py
import uuid
from datetime import datetime
from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, Text, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column
from app.models.base import Base


class IngestionBatch(Base):
    __tablename__ = "ingestion_batches"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending','processing','succeeded','failed','partially_failed')",
            name="ck_ingestion_batches_status",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True,
                                           server_default=func.gen_random_uuid())
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False)
    data_source_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("data_sources.id"), nullable=False)
    status: Mapped[str] = mapped_column(nullable=False, server_default="pending")
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    error_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    row_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    error_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                  server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                  server_default=func.now(),
                                                  onupdate=func.now(), nullable=False)
```
```python
# backend/app/models/__init__.py (append)
from app.models.ingestion_batch import IngestionBatch  # noqa: F401
```

**Step 4: Run test to verify it passes**
Run: `pytest tests/test_models_ingestion_batch.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add IngestionBatch model"`

---

### Task 60: Migration `0024_create_ingestion_batches`

**Files:**
- Create: `backend/migrations/versions/0024_create_ingestion_batches.py`
- Test: `backend/tests/integration/test_migration_ingestion_batches.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_migration_ingestion_batches.py
import uuid
import pytest
from sqlalchemy import text
from app.db import engine


@pytest.mark.asyncio
async def test_ingestion_batches_requires_data_source_id():
    async with engine.begin() as conn:
        org_id = (await conn.execute(text(
            f"INSERT INTO organizations (name) VALUES ('IB Migration Org {uuid.uuid4()}') "
            "RETURNING id"))).scalar()
        with pytest.raises(Exception):
            await conn.execute(text(
                "INSERT INTO ingestion_batches (organization_id, status) VALUES (:o, 'pending')"),
                {"o": org_id})


@pytest.mark.asyncio
async def test_ingestion_batches_rejects_unknown_status():
    async with engine.begin() as conn:
        org_id = (await conn.execute(text(
            f"INSERT INTO organizations (name) VALUES ('IB Migration Org 2 {uuid.uuid4()}') "
            "RETURNING id"))).scalar()
        ds_id = (await conn.execute(text(
            "INSERT INTO data_sources (organization_id, type, name) VALUES (:o, 'spreadsheet', 'x') "
            "RETURNING id"), {"o": org_id})).scalar()
        with pytest.raises(Exception):
            await conn.execute(text(
                "INSERT INTO ingestion_batches (organization_id, data_source_id, status) "
                "VALUES (:o, :d, 'exploding')"), {"o": org_id, "d": ds_id})
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_migration_ingestion_batches.py -q`
Expected: FAIL with `UndefinedTable: relation "ingestion_batches" does not exist`

**Step 3: Write minimal implementation**
```python
# backend/migrations/versions/0024_create_ingestion_batches.py
"""create ingestion_batches"""
from alembic import op
import sqlalchemy as sa

revision = "0024"
down_revision = "0023"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "ingestion_batches",
        sa.Column("id", sa.dialects.postgresql.UUID(as_uuid=True), primary_key=True,
                   server_default=sa.text("gen_random_uuid()")),
        sa.Column("organization_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("data_source_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("data_sources.id"), nullable=False),
        sa.Column("status", sa.Text, nullable=False, server_default="pending"),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("error_summary", sa.Text, nullable=True),
        sa.Column("row_count", sa.Integer, nullable=True),
        sa.Column("error_count", sa.Integer, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                   server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False,
                   server_default=sa.text("now()")),
        sa.CheckConstraint(
            "status IN ('pending','processing','succeeded','failed','partially_failed')",
            name="ck_ingestion_batches_status",
        ),
    )


def downgrade() -> None:
    op.drop_table("ingestion_batches")
```

**Step 4: Run to verify it passes**
Run: `alembic upgrade head && pytest tests/integration/test_migration_ingestion_batches.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add ingestion_batches migration"`

---

### Task 61: Migration `0025_rls_ingestion_batches`

**Files:**
- Create: `backend/migrations/versions/0025_rls_ingestion_batches.py`
- Test: `backend/tests/integration/test_rls_ingestion_batches.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_rls_ingestion_batches.py
import uuid
import pytest
from sqlalchemy import text
from app.db import tenant_scoped_session


@pytest.mark.asyncio
async def test_org_a_cannot_read_org_b_ingestion_batch():
    suffix = uuid.uuid4()
    async for session in tenant_scoped_session(None):
        rows = (await session.execute(text(
            "INSERT INTO organizations (name) VALUES "
            f"('IB Iso A {suffix}'), ('IB Iso B {suffix}') RETURNING id, name"
        ))).all()
        await session.commit()
    by_name = {name: str(oid) for oid, name in rows}
    org_a_id = by_name[f"IB Iso A {suffix}"]
    org_b_id = by_name[f"IB Iso B {suffix}"]

    async for session in tenant_scoped_session(org_a_id):
        ds_id = (await session.execute(text(
            "INSERT INTO data_sources (organization_id, type, name) VALUES (:o, 'spreadsheet', 'x') "
            "RETURNING id"), {"o": org_a_id})).scalar()
        batch_id = (await session.execute(text(
            "INSERT INTO ingestion_batches (organization_id, data_source_id, status) "
            "VALUES (:o, :d, 'succeeded') RETURNING id"),
            {"o": org_a_id, "d": ds_id})).scalar()
        await session.commit()

    async for session in tenant_scoped_session(org_b_id):
        result = await session.execute(
            text("SELECT id FROM ingestion_batches WHERE id = :b"), {"b": batch_id})
        assert result.first() is None
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_rls_ingestion_batches.py -q`
Expected: FAIL — visible cross-org without RLS.

**Step 3: Write minimal implementation**
```python
# backend/migrations/versions/0025_rls_ingestion_batches.py
"""enable row-level security on ingestion_batches"""
from alembic import op

revision = "0025"
down_revision = "0024"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE ingestion_batches ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE ingestion_batches FORCE ROW LEVEL SECURITY")
    op.execute("""
        CREATE POLICY ingestion_batches_isolation ON ingestion_batches
        USING (organization_id = NULLIF(current_setting('app.current_org', true), '')::uuid)
    """)


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS ingestion_batches_isolation ON ingestion_batches")
    op.execute("ALTER TABLE ingestion_batches DISABLE ROW LEVEL SECURITY")
```

**Step 4: Run to verify it passes**
Run: `alembic upgrade head && pytest tests/integration/test_rls_ingestion_batches.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: enable RLS isolation policy on ingestion_batches"`

---

### Task 62: Migration `0026_add_files_ingestion_batch_id` + update `File` model

**Files:**
- Modify: `backend/app/models/file.py`
- Create: `backend/migrations/versions/0026_add_files_ingestion_batch_id.py`
- Test: `backend/tests/integration/test_migration_files_ingestion_batch_id.py`

Adds the `files.ingestion_batch_id` FK after both tables exist (Assumption 10), matching the
ERD's `INGESTION_BATCHES ||--o{ FILES : attaches` relationship.

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_migration_files_ingestion_batch_id.py
import uuid
import pytest
from sqlalchemy import text
from app.db import engine


@pytest.mark.asyncio
async def test_files_table_has_nullable_ingestion_batch_id_fk():
    async with engine.begin() as conn:
        org_id = (await conn.execute(text(
            f"INSERT INTO organizations (name) VALUES ('Files IB Org {uuid.uuid4()}') "
            "RETURNING id"))).scalar()
        ds_id = (await conn.execute(text(
            "INSERT INTO data_sources (organization_id, type, name) VALUES (:o, 'spreadsheet', 'x') "
            "RETURNING id"), {"o": org_id})).scalar()
        batch_id = (await conn.execute(text(
            "INSERT INTO ingestion_batches (organization_id, data_source_id, status) "
            "VALUES (:o, :d, 'succeeded') RETURNING id"), {"o": org_id, "d": ds_id})).scalar()
        file_id = (await conn.execute(text(
            "INSERT INTO files (organization_id, bucket_key, original_filename, mime_type, "
            "size_bytes, purpose, ingestion_batch_id) VALUES "
            "(:o, 'k', 'f.csv', 'text/csv', 10, 'reading_source', :b) RETURNING id"),
            {"o": org_id, "b": batch_id})).scalar()
        assert file_id is not None

        file_without_batch_id = (await conn.execute(text(
            "INSERT INTO files (organization_id, bucket_key, original_filename, mime_type, "
            "size_bytes, purpose) VALUES (:o, 'k2', 'f2.csv', 'text/csv', 10, 'other') "
            "RETURNING id"), {"o": org_id})).scalar()
        assert file_without_batch_id is not None
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_migration_files_ingestion_batch_id.py -q`
Expected: FAIL with `UndefinedColumn: column "ingestion_batch_id" of relation "files" does not exist`

**Step 3: Write minimal implementation**
```python
# backend/app/models/file.py (add field)
    ingestion_batch_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("ingestion_batches.id"), nullable=True)
```
```python
# backend/migrations/versions/0026_add_files_ingestion_batch_id.py
"""add files.ingestion_batch_id (ERD: ingestion_batches attaches files)"""
from alembic import op
import sqlalchemy as sa

revision = "0026"
down_revision = "0025"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "files",
        sa.Column("ingestion_batch_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("ingestion_batches.id"), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("files", "ingestion_batch_id")
```

**Step 4: Run to verify it passes**
Run: `alembic upgrade head && pytest tests/integration/test_migration_files_ingestion_batch_id.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add files.ingestion_batch_id FK column"`

---

### Task 63: `MeterReading` model (+ close out Task 2's regression test)

**Files:**
- Create: `backend/app/models/meter_reading.py`
- Modify: `backend/app/models/__init__.py`
- Test: `backend/tests/test_models_meter_reading.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_models_meter_reading.py
def test_meter_readings_table_has_expected_columns_checks_and_index():
    from app.models.meter_reading import MeterReading
    cols = {c.name for c in MeterReading.__table__.columns}
    assert {"id", "organization_id", "meter_id", "ts", "value", "unit", "reading_type",
            "quality", "data_source_id", "ingestion_batch_id", "created_at", "updated_at"} <= cols
    assert MeterReading.__table__.c.meter_id.nullable is False
    assert MeterReading.__table__.c.value.nullable is False
    constraint_names = {c.name for c in MeterReading.__table__.constraints}
    assert "ck_meter_readings_reading_type" in constraint_names
    assert "ck_meter_readings_quality" in constraint_names
    index_names = {ix.name for ix in MeterReading.__table__.indexes}
    assert "ix_meter_readings_meter_id_ts" in index_names
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/test_models_meter_reading.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.models.meter_reading'`

**Step 3: Write minimal implementation**
```python
# backend/app/models/meter_reading.py
import uuid
from datetime import datetime
from decimal import Decimal
from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Numeric, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column
from app.models.base import Base


class MeterReading(Base):
    __tablename__ = "meter_readings"
    __table_args__ = (
        CheckConstraint("reading_type IN ('interval','cumulative','demand')",
                         name="ck_meter_readings_reading_type"),
        CheckConstraint("quality IN ('good','suspect','estimated')",
                         name="ck_meter_readings_quality"),
        Index("ix_meter_readings_meter_id_ts", "meter_id", "ts"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True,
                                           server_default=func.gen_random_uuid())
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False)
    meter_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("meters.id"), nullable=False)
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    value: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    unit: Mapped[str] = mapped_column(nullable=False, server_default="kWh")
    reading_type: Mapped[str] = mapped_column(nullable=False, server_default="interval")
    quality: Mapped[str] = mapped_column(nullable=False, server_default="good")
    data_source_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("data_sources.id"), nullable=True)
    ingestion_batch_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("ingestion_batches.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                  server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                  server_default=func.now(),
                                                  onupdate=func.now(), nullable=False)
```
```python
# backend/app/models/__init__.py (append)
from app.models.meter_reading import MeterReading  # noqa: F401
```

**Step 4: Run test to verify it passes**
Run: `pytest tests/test_models_meter_reading.py -q`
Expected: PASS
Also re-run Task 2's regression test now that every model exists:
Run: `pytest tests/test_audit_exclude_coverage.py -q`
Expected: PASS (every model in this plan has a single `id` primary key; no new
`AUDITED_EXCLUDE` entries needed).

**Step 5: Commit**
`git commit -m "feat: add MeterReading model with (meter_id, ts) index; close out audit-exclude check"`

---

### Task 64: Migration `0027_create_meter_readings`

**Files:**
- Create: `backend/migrations/versions/0027_create_meter_readings.py`
- Test: `backend/tests/integration/test_migration_meter_readings.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_migration_meter_readings.py
import uuid
import pytest
from sqlalchemy import text
from app.db import engine


@pytest.mark.asyncio
async def test_meter_readings_table_requires_meter_id_and_has_index():
    async with engine.begin() as conn:
        org_id = (await conn.execute(text(
            f"INSERT INTO organizations (name) VALUES ('MR Migration Org {uuid.uuid4()}') "
            "RETURNING id"))).scalar()
        with pytest.raises(Exception):
            await conn.execute(text(
                "INSERT INTO meter_readings (organization_id, ts, value, unit, reading_type) "
                "VALUES (:o, now(), 10, 'kWh', 'interval')"), {"o": org_id})

        index_exists = (await conn.execute(text(
            "SELECT indexname FROM pg_indexes WHERE tablename = 'meter_readings' "
            "AND indexname = 'ix_meter_readings_meter_id_ts'"
        ))).first()
        assert index_exists is not None
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_migration_meter_readings.py -q`
Expected: FAIL with `UndefinedTable: relation "meter_readings" does not exist`

**Step 3: Write minimal implementation**
```python
# backend/migrations/versions/0027_create_meter_readings.py
"""create meter_readings"""
from alembic import op
import sqlalchemy as sa

revision = "0027"
down_revision = "0026"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "meter_readings",
        sa.Column("id", sa.dialects.postgresql.UUID(as_uuid=True), primary_key=True,
                   server_default=sa.text("gen_random_uuid()")),
        sa.Column("organization_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("meter_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("meters.id"), nullable=False),
        sa.Column("ts", sa.DateTime(timezone=True), nullable=False),
        sa.Column("value", sa.Numeric(14, 3), nullable=False),
        sa.Column("unit", sa.Text, nullable=False, server_default="kWh"),
        sa.Column("reading_type", sa.Text, nullable=False, server_default="interval"),
        sa.Column("quality", sa.Text, nullable=False, server_default="good"),
        sa.Column("data_source_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("data_sources.id"), nullable=True),
        sa.Column("ingestion_batch_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("ingestion_batches.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                   server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False,
                   server_default=sa.text("now()")),
        sa.CheckConstraint("reading_type IN ('interval','cumulative','demand')",
                            name="ck_meter_readings_reading_type"),
        sa.CheckConstraint("quality IN ('good','suspect','estimated')",
                            name="ck_meter_readings_quality"),
    )
    op.create_index("ix_meter_readings_meter_id_ts", "meter_readings", ["meter_id", "ts"])


def downgrade() -> None:
    op.drop_index("ix_meter_readings_meter_id_ts", table_name="meter_readings")
    op.drop_table("meter_readings")
```

**Step 4: Run to verify it passes**
Run: `alembic upgrade head && pytest tests/integration/test_migration_meter_readings.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add meter_readings migration with (meter_id, ts) index"`

---

### Task 65: Migration `0028_rls_meter_readings`

**Files:**
- Create: `backend/migrations/versions/0028_rls_meter_readings.py`
- Test: `backend/tests/integration/test_rls_meter_readings.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_rls_meter_readings.py
import uuid
import pytest
from sqlalchemy import text
from app.db import tenant_scoped_session


@pytest.mark.asyncio
async def test_org_a_cannot_read_org_b_meter_reading():
    suffix = uuid.uuid4()
    async for session in tenant_scoped_session(None):
        rows = (await session.execute(text(
            "INSERT INTO organizations (name) VALUES "
            f"('MR Iso A {suffix}'), ('MR Iso B {suffix}') RETURNING id, name"
        ))).all()
        await session.commit()
    by_name = {name: str(oid) for oid, name in rows}
    org_a_id = by_name[f"MR Iso A {suffix}"]
    org_b_id = by_name[f"MR Iso B {suffix}"]

    async for session in tenant_scoped_session(org_a_id):
        site_id = (await session.execute(text(
            "INSERT INTO sites (organization_id, name, area_m2) VALUES (:o, 'MR Iso Site', 10) "
            "RETURNING id"), {"o": org_a_id})).scalar()
        meter_id = (await session.execute(text(
            "INSERT INTO meters (organization_id, site_id, serial_number, meter_type, unit) "
            "VALUES (:o, :s, 'SN-MR-ISO', 'submeter', 'kWh') RETURNING id"),
            {"o": org_a_id, "s": site_id})).scalar()
        reading_id = (await session.execute(text(
            "INSERT INTO meter_readings (organization_id, meter_id, ts, value, unit, reading_type) "
            "VALUES (:o, :m, now(), 12.5, 'kWh', 'interval') RETURNING id"),
            {"o": org_a_id, "m": meter_id})).scalar()
        await session.commit()

    async for session in tenant_scoped_session(org_b_id):
        result = await session.execute(
            text("SELECT id FROM meter_readings WHERE id = :r"), {"r": reading_id})
        assert result.first() is None
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_rls_meter_readings.py -q`
Expected: FAIL — visible cross-org without RLS.

**Step 3: Write minimal implementation**
```python
# backend/migrations/versions/0028_rls_meter_readings.py
"""enable row-level security on meter_readings"""
from alembic import op

revision = "0028"
down_revision = "0027"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE meter_readings ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE meter_readings FORCE ROW LEVEL SECURITY")
    op.execute("""
        CREATE POLICY meter_readings_isolation ON meter_readings
        USING (organization_id = NULLIF(current_setting('app.current_org', true), '')::uuid)
    """)


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS meter_readings_isolation ON meter_readings")
    op.execute("ALTER TABLE meter_readings DISABLE ROW LEVEL SECURITY")
```

**Step 4: Run to verify it passes**
Run: `alembic upgrade head && pytest tests/integration/test_rls_meter_readings.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: enable RLS isolation policy on meter_readings"`

---

### Task 66: `parse_meter_readings_csv` — valid rows

**Files:**
- Create: `backend/app/ingestion/__init__.py`
- Create: `backend/app/ingestion/csv_parser.py`
- Test: `backend/tests/test_csv_parser.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_csv_parser.py
import uuid
from decimal import Decimal


def test_parses_valid_rows_into_readings():
    from app.ingestion.csv_parser import parse_meter_readings_csv
    meter_id = uuid.uuid4()
    csv_bytes = (
        "meter_serial_number,ts,value,unit,reading_type\n"
        f"SN-1,2026-01-01T00:00:00,123.456,kWh,interval\n"
    ).encode("utf-8")
    result = parse_meter_readings_csv(csv_bytes, {"SN-1": meter_id})
    assert len(result.readings) == 1
    assert result.errors == []
    reading = result.readings[0]
    assert reading.meter_id == meter_id
    assert reading.value == Decimal("123.456")
    assert reading.unit == "kWh"
    assert reading.reading_type == "interval"
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/test_csv_parser.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.ingestion'`

**Step 3: Write minimal implementation**
```python
# backend/app/ingestion/__init__.py
```
```python
# backend/app/ingestion/csv_parser.py
import csv
import io
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal, InvalidOperation


@dataclass
class ParsedReading:
    meter_id: uuid.UUID
    ts: datetime
    value: Decimal
    unit: str
    reading_type: str


@dataclass
class RowError:
    row_number: int
    reason: str


@dataclass
class ParsedBatch:
    readings: list[ParsedReading] = field(default_factory=list)
    errors: list[RowError] = field(default_factory=list)


def parse_meter_readings_csv(content: bytes, meter_id_by_serial: dict[str, uuid.UUID]) -> ParsedBatch:
    batch = ParsedBatch()
    reader = csv.DictReader(io.StringIO(content.decode("utf-8")))
    for row_number, row in enumerate(reader, start=2):  # header is row 1
        serial = (row.get("meter_serial_number") or "").strip()
        meter_id = meter_id_by_serial.get(serial)
        if meter_id is None:
            batch.errors.append(RowError(row_number, f"unknown meter_serial_number: {serial!r}"))
            continue
        try:
            value = Decimal(row["value"])
        except (InvalidOperation, KeyError, TypeError):
            batch.errors.append(RowError(row_number, f"invalid value: {row.get('value')!r}"))
            continue
        try:
            ts = datetime.fromisoformat(row["ts"])
        except (KeyError, ValueError):
            batch.errors.append(RowError(row_number, f"invalid ts: {row.get('ts')!r}"))
            continue
        unit = (row.get("unit") or "kWh").strip() or "kWh"
        reading_type = (row.get("reading_type") or "interval").strip() or "interval"
        batch.readings.append(ParsedReading(
            meter_id=meter_id, ts=ts, value=value, unit=unit, reading_type=reading_type,
        ))
    return batch
```

**Step 4: Run test to verify it passes**
Run: `pytest tests/test_csv_parser.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add parse_meter_readings_csv for valid rows"`

---

### Task 67: `parse_meter_readings_csv` — unknown meter serial is a captured error, not a crash

**Files:**
- Modify: `backend/tests/test_csv_parser.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_csv_parser.py (append)
def test_unknown_meter_serial_is_a_row_error_not_a_crash():
    from app.ingestion.csv_parser import parse_meter_readings_csv
    import uuid
    known_meter_id = uuid.uuid4()
    csv_bytes = (
        "meter_serial_number,ts,value,unit,reading_type\n"
        "SN-UNKNOWN,2026-01-01T00:00:00,10,kWh,interval\n"
        "SN-KNOWN,2026-01-01T01:00:00,20,kWh,interval\n"
    ).encode("utf-8")
    result = parse_meter_readings_csv(csv_bytes, {"SN-KNOWN": known_meter_id})
    assert len(result.readings) == 1
    assert result.readings[0].meter_id == known_meter_id
    assert len(result.errors) == 1
    assert result.errors[0].row_number == 2
    assert "SN-UNKNOWN" in result.errors[0].reason
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/test_csv_parser.py::test_unknown_meter_serial_is_a_row_error_not_a_crash -q`
Expected: PASS already (Task 66's implementation already handles this) — run to confirm, then
keep as a permanent regression test for the "never raises on a bad row" requirement.

**Step 3-5:** No new implementation.
Run: `pytest tests/test_csv_parser.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "test: confirm unknown meter serial in CSV is captured as a row error"`

---

### Task 68: `parse_meter_readings_csv` — non-numeric value is a captured error

**Files:**
- Modify: `backend/tests/test_csv_parser.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_csv_parser.py (append)
def test_non_numeric_value_is_a_row_error():
    from app.ingestion.csv_parser import parse_meter_readings_csv
    import uuid
    meter_id = uuid.uuid4()
    csv_bytes = (
        "meter_serial_number,ts,value,unit,reading_type\n"
        "SN-1,2026-01-01T00:00:00,not-a-number,kWh,interval\n"
    ).encode("utf-8")
    result = parse_meter_readings_csv(csv_bytes, {"SN-1": meter_id})
    assert result.readings == []
    assert len(result.errors) == 1
    assert "invalid value" in result.errors[0].reason
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/test_csv_parser.py::test_non_numeric_value_is_a_row_error -q`
Expected: PASS already — run to confirm, then keep as a permanent regression test.

**Step 3-5:** No new implementation.
Run: `pytest tests/test_csv_parser.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "test: confirm non-numeric value in CSV is captured as a row error"`

---

### Task 69: `parse_meter_readings_csv` — unparsable timestamp is a captured error

**Files:**
- Modify: `backend/tests/test_csv_parser.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_csv_parser.py (append)
def test_unparsable_timestamp_is_a_row_error():
    from app.ingestion.csv_parser import parse_meter_readings_csv
    import uuid
    meter_id = uuid.uuid4()
    csv_bytes = (
        "meter_serial_number,ts,value,unit,reading_type\n"
        "SN-1,not-a-date,10,kWh,interval\n"
    ).encode("utf-8")
    result = parse_meter_readings_csv(csv_bytes, {"SN-1": meter_id})
    assert result.readings == []
    assert len(result.errors) == 1
    assert "invalid ts" in result.errors[0].reason
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/test_csv_parser.py::test_unparsable_timestamp_is_a_row_error -q`
Expected: PASS already — run to confirm, then keep as a permanent regression test.

**Step 3-5:** No new implementation.
Run: `pytest tests/test_csv_parser.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "test: confirm unparsable timestamp in CSV is captured as a row error"`

---

### Task 70: `POST /meters/import-readings` — route skeleton (batch + file + data source)

**Files:**
- Create: `backend/app/api/routes_ingestion.py`
- Modify: `backend/app/main.py`
- Test: `backend/tests/integration/test_import_readings_route_skeleton.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_import_readings_route_skeleton.py
import uuid
import pytest
from httpx import ASGITransport, AsyncClient
from fakeredis.aioredis import FakeRedis
from sqlalchemy import select
from app.main import app
from app.auth import dependencies
from app.auth.session import SessionStore
from app.auth.cookies import sign_session_id, COOKIE_NAME
from app.db import AsyncSessionLocal, tenant_scoped_session
from app.seed import seed_all, DEMO_USER_EMAIL
from app.models.user import User
from app.models.membership import Membership
from app.models.file import File
from app.models.data_source import DataSource
from app.models.ingestion_batch import IngestionBatch
from app.storage import get_file_storage


async def _admin_cookie(monkeypatch):
    async with AsyncSessionLocal() as session:
        await seed_all(session)
        await session.commit()
        admin = (await session.execute(select(User).where(User.email == DEMO_USER_EMAIL))).scalar_one()
        membership = (await session.execute(
            select(Membership).where(Membership.user_id == admin.id))).scalar_one()
    fake = FakeRedis()
    monkeypatch.setattr(dependencies, "get_redis", lambda: fake)
    store = SessionStore(fake)
    session_id = await store.create(
        {"user_id": str(admin.id), "organization_id": str(membership.organization_id)})
    return sign_session_id(session_id), str(membership.organization_id)


@pytest.mark.asyncio
async def test_import_readings_creates_data_source_file_and_batch(monkeypatch, tmp_path):
    from app import storage as storage_module
    storage_module._reset_file_storage_for_tests()
    monkeypatch.setattr(dependencies, "get_redis", lambda: FakeRedis())
    cookie, org_id = await _admin_cookie(monkeypatch)
    csv_content = b"meter_serial_number,ts,value,unit,reading_type\n"

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(
            "/meters/import-readings",
            files={"file": ("readings.csv", csv_content, "text/csv")},
            cookies={COOKIE_NAME: cookie},
        )
    assert resp.status_code == 201
    body = resp.json()

    async for session in tenant_scoped_session(org_id):
        batch = (await session.execute(
            select(IngestionBatch).where(IngestionBatch.id == uuid.UUID(body["id"]))
        )).scalar_one()
        data_source = (await session.execute(
            select(DataSource).where(DataSource.id == batch.data_source_id)
        )).scalar_one()
        file_row = (await session.execute(
            select(File).where(File.ingestion_batch_id == batch.id)
        )).scalar_one()
    assert data_source.type == "spreadsheet"
    assert file_row.original_filename == "readings.csv"
    assert file_row.purpose == "reading_source"
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_import_readings_route_skeleton.py -q`
Expected: FAIL with `404 Not Found` (route doesn't exist yet).

**Step 3: Write minimal implementation**
```python
# backend/app/api/routes_ingestion.py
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
```
```python
# backend/app/main.py
from app.api.routes_ingestion import router as ingestion_router
# ... application.include_router(ingestion_router)
```

**Step 4: Run test to verify it passes**
Run: `pytest tests/integration/test_import_readings_route_skeleton.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add POST /meters/import-readings route skeleton (batch/file/data source)"`

---

### Task 71: `POST /meters/import-readings` — persist parsed readings with provenance

**Files:**
- Modify: `backend/app/api/routes_ingestion.py`
- Test: `backend/tests/integration/test_import_readings_route_persists_readings.py`

This is the literal M1-3 acceptance test: "leituras importadas aparecem em `meter_readings` com
`data_source_id` apontando para o batch" — asserted as both `ingestion_batch_id == batch.id` and
`data_source_id == batch.data_source_id` (the batch's own data source), covering the backlog
text's intent precisely.

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_import_readings_route_persists_readings.py
import uuid
import pytest
from httpx import ASGITransport, AsyncClient
from fakeredis.aioredis import FakeRedis
from sqlalchemy import select
from app.main import app
from app.auth import dependencies
from app.auth.session import SessionStore
from app.auth.cookies import sign_session_id, COOKIE_NAME
from app.db import AsyncSessionLocal, tenant_scoped_session
from app.seed import seed_all, DEMO_USER_EMAIL
from app.models.user import User
from app.models.membership import Membership
from app.models.meter_reading import MeterReading
from app.models.ingestion_batch import IngestionBatch


async def _admin_cookie(monkeypatch):
    async with AsyncSessionLocal() as session:
        await seed_all(session)
        await session.commit()
        admin = (await session.execute(select(User).where(User.email == DEMO_USER_EMAIL))).scalar_one()
        membership = (await session.execute(
            select(Membership).where(Membership.user_id == admin.id))).scalar_one()
    fake = FakeRedis()
    monkeypatch.setattr(dependencies, "get_redis", lambda: fake)
    store = SessionStore(fake)
    session_id = await store.create(
        {"user_id": str(admin.id), "organization_id": str(membership.organization_id)})
    return sign_session_id(session_id), str(membership.organization_id)


@pytest.mark.asyncio
async def test_import_readings_persists_meter_readings_with_provenance(monkeypatch):
    from app import storage as storage_module
    storage_module._reset_file_storage_for_tests()
    cookie, org_id = await _admin_cookie(monkeypatch)
    suffix = uuid.uuid4()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        site = (await client.post("/sites", json={"name": f"Import Site {suffix}", "area_m2": 1},
                                   cookies={COOKIE_NAME: cookie})).json()
        meter = (await client.post(
            "/meters", json={"site_id": site["id"], "serial_number": f"SN-{suffix}"},
            cookies={COOKIE_NAME: cookie})).json()

        csv_content = (
            "meter_serial_number,ts,value,unit,reading_type\n"
            f"SN-{suffix},2026-01-01T00:00:00,100.5,kWh,interval\n"
        ).encode("utf-8")
        resp = await client.post(
            "/meters/import-readings",
            files={"file": ("readings.csv", csv_content, "text/csv")},
            cookies={COOKIE_NAME: cookie},
        )
    assert resp.status_code == 201
    body = resp.json()
    assert body["row_count"] == 1
    assert body["error_count"] == 0
    assert body["status"] == "succeeded"

    async for session in tenant_scoped_session(org_id):
        batch = (await session.execute(
            select(IngestionBatch).where(IngestionBatch.id == uuid.UUID(body["id"]))
        )).scalar_one()
        readings = (await session.execute(
            select(MeterReading).where(MeterReading.meter_id == uuid.UUID(meter["id"]))
        )).scalars().all()
    assert len(readings) == 1
    assert readings[0].ingestion_batch_id == batch.id
    assert readings[0].data_source_id == batch.data_source_id
    assert str(readings[0].value) == "100.500"
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_import_readings_route_persists_readings.py -q`
Expected: FAIL — Task 70's skeleton never parses the CSV, so `row_count` stays `0` and no
`MeterReading` rows exist.

**Step 3: Write minimal implementation**
```python
# backend/app/api/routes_ingestion.py (modify import_meter_readings)
from sqlalchemy import select
from app.ingestion.csv_parser import parse_meter_readings_csv
from app.models.meter import Meter
from app.models.meter_reading import MeterReading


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
    batch.status = "succeeded"
    await db.commit()
    return {
        "id": str(batch.id), "status": batch.status, "row_count": batch.row_count,
        "error_count": batch.error_count, "data_source_id": str(data_source.id),
    }
```

**Step 4: Run test to verify it passes**
Run: `pytest tests/integration/test_import_readings_route_persists_readings.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: parse and persist meter_readings with data_source_id/ingestion_batch_id provenance"`

---

### Task 72: `POST /meters/import-readings` — partial/total failure handling

**Files:**
- Modify: `backend/app/api/routes_ingestion.py`
- Test: `backend/tests/integration/test_import_readings_route_partial_failure.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_import_readings_route_partial_failure.py
import uuid
import pytest
from httpx import ASGITransport, AsyncClient
from fakeredis.aioredis import FakeRedis
from sqlalchemy import select
from app.main import app
from app.auth import dependencies
from app.auth.session import SessionStore
from app.auth.cookies import sign_session_id, COOKIE_NAME
from app.db import AsyncSessionLocal
from app.seed import seed_all, DEMO_USER_EMAIL
from app.models.user import User
from app.models.membership import Membership


async def _admin_cookie(monkeypatch):
    async with AsyncSessionLocal() as session:
        await seed_all(session)
        await session.commit()
        admin = (await session.execute(select(User).where(User.email == DEMO_USER_EMAIL))).scalar_one()
        membership = (await session.execute(
            select(Membership).where(Membership.user_id == admin.id))).scalar_one()
    fake = FakeRedis()
    monkeypatch.setattr(dependencies, "get_redis", lambda: fake)
    store = SessionStore(fake)
    session_id = await store.create(
        {"user_id": str(admin.id), "organization_id": str(membership.organization_id)})
    return sign_session_id(session_id)


@pytest.mark.asyncio
async def test_import_readings_marks_batch_partially_failed_with_mixed_rows(monkeypatch):
    from app import storage as storage_module
    storage_module._reset_file_storage_for_tests()
    cookie = await _admin_cookie(monkeypatch)
    suffix = uuid.uuid4()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        site = (await client.post("/sites", json={"name": f"Partial Site {suffix}", "area_m2": 1},
                                   cookies={COOKIE_NAME: cookie})).json()
        meter = (await client.post(
            "/meters", json={"site_id": site["id"], "serial_number": f"SN-{suffix}"},
            cookies={COOKIE_NAME: cookie})).json()

        csv_content = (
            "meter_serial_number,ts,value,unit,reading_type\n"
            f"SN-{suffix},2026-01-01T00:00:00,100,kWh,interval\n"
            "SN-DOES-NOT-EXIST,2026-01-01T01:00:00,50,kWh,interval\n"
        ).encode("utf-8")
        resp = await client.post(
            "/meters/import-readings",
            files={"file": ("readings.csv", csv_content, "text/csv")},
            cookies={COOKIE_NAME: cookie},
        )
    body = resp.json()
    assert body["status"] == "partially_failed"
    assert body["row_count"] == 1
    assert body["error_count"] == 1


@pytest.mark.asyncio
async def test_import_readings_marks_batch_failed_when_every_row_errors(monkeypatch):
    from app import storage as storage_module
    storage_module._reset_file_storage_for_tests()
    cookie = await _admin_cookie(monkeypatch)

    csv_content = (
        "meter_serial_number,ts,value,unit,reading_type\n"
        "SN-DOES-NOT-EXIST,2026-01-01T01:00:00,50,kWh,interval\n"
    ).encode("utf-8")
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(
            "/meters/import-readings",
            files={"file": ("readings.csv", csv_content, "text/csv")},
            cookies={COOKIE_NAME: cookie},
        )
    body = resp.json()
    assert body["status"] == "failed"
    assert body["row_count"] == 0
    assert body["error_count"] == 1
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_import_readings_route_partial_failure.py -q`
Expected: FAIL — Task 71 hard-codes `batch.status = "succeeded"` regardless of errors.

**Step 3: Write minimal implementation**
```python
# backend/app/api/routes_ingestion.py (replace the status-setting block at the end of
# import_meter_readings)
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
```

**Step 4: Run test to verify it passes**
Run: `pytest tests/integration/test_import_readings_route_partial_failure.py -q`
Expected: PASS
Also re-run Task 71's test to confirm no regression:
Run: `pytest tests/integration/test_import_readings_route_persists_readings.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: mark ingestion batch partially_failed/failed based on per-row CSV errors"`

---

### Task 73: `POST /meters/import-readings` does not leak another org's meters into the serial lookup

**Files:**
- Modify: `backend/tests/integration/test_import_readings_route_partial_failure.py`

Confirms the serial-number lookup used by Task 71 is itself org-scoped (via
`Meter.organization_id == organization_id`, already RLS-backed) — an org-B meter's serial number
must NOT resolve for an org-A upload, so it is reported as an unknown-meter row error, never
silently written against org B's meter.

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_import_readings_route_partial_failure.py (append)
from app.models.organization import Organization
from app.models.site import Site as SiteModel
from app.models.meter import Meter as MeterModel
from app.db import AsyncSessionLocal as _AsyncSessionLocal


@pytest.mark.asyncio
async def test_import_readings_does_not_resolve_another_orgs_meter_serial(monkeypatch):
    from app import storage as storage_module
    storage_module._reset_file_storage_for_tests()
    cookie = await _admin_cookie(monkeypatch)
    suffix = uuid.uuid4()

    async with _AsyncSessionLocal() as session:
        org_b = Organization(name=f"Import Iso B {suffix}")
        session.add(org_b)
        await session.flush()
        site_b = SiteModel(organization_id=org_b.id, name=f"Org B Site {suffix}", area_m2=1)
        session.add(site_b)
        await session.flush()
        meter_b = MeterModel(organization_id=org_b.id, site_id=site_b.id,
                              serial_number=f"SHARED-SN-{suffix}")
        session.add(meter_b)
        await session.commit()

    csv_content = (
        "meter_serial_number,ts,value,unit,reading_type\n"
        f"SHARED-SN-{suffix},2026-01-01T00:00:00,50,kWh,interval\n"
    ).encode("utf-8")
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(
            "/meters/import-readings",
            files={"file": ("readings.csv", csv_content, "text/csv")},
            cookies={COOKIE_NAME: cookie},
        )
    body = resp.json()
    assert body["status"] == "failed"
    assert body["error_count"] == 1
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_import_readings_route_partial_failure.py::test_import_readings_does_not_resolve_another_orgs_meter_serial -q`
Expected: PASS already (Task 71's `Meter.organization_id == organization_id` filter already
excludes org B's meter from `meter_id_by_serial`) — run to confirm, then keep as the permanent
cross-org regression guard for the import pipeline.

**Step 3-5:** No new implementation.
Run: `pytest tests/integration/test_import_readings_route_partial_failure.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "test: confirm meter-reading import never resolves another org's meter serial number"`

---

### Task 74: RLS-wiring regression test for `POST /meters/import-readings`

**Files:**
- Create: `backend/tests/integration/test_import_readings_route_enforces_rls.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_import_readings_route_enforces_rls.py
import pytest
from fastapi import Depends
from httpx import ASGITransport, AsyncClient
from fakeredis.aioredis import FakeRedis
from sqlalchemy import select, text
from app.main import app
from app.auth import dependencies
from app.auth.session import SessionStore
from app.auth.cookies import sign_session_id, COOKIE_NAME
from app.db import AsyncSessionLocal, get_db_for_session, tenant_scoped_session
from app.seed import seed_all, DEMO_USER_EMAIL
from app.models.user import User
from app.models.membership import Membership


@pytest.mark.asyncio
async def test_import_readings_route_is_wired_through_the_rls_enforced_voltai_app_session(monkeypatch):
    from app import storage as storage_module
    storage_module._reset_file_storage_for_tests()

    async with AsyncSessionLocal() as session:
        await seed_all(session)
        await session.commit()
        admin = (await session.execute(select(User).where(User.email == DEMO_USER_EMAIL))).scalar_one()
        membership = (await session.execute(
            select(Membership).where(Membership.user_id == admin.id))).scalar_one()

    fake = FakeRedis()
    monkeypatch.setattr(dependencies, "get_redis", lambda: fake)
    store = SessionStore(fake)
    session_id = await store.create(
        {"user_id": str(admin.id), "organization_id": str(membership.organization_id)})
    cookie = sign_session_id(session_id)

    observed_current_user = []

    async def spying_get_db_for_session(session: dict = Depends(dependencies.get_current_session)):
        async for db in tenant_scoped_session(session.get("organization_id")):
            row = await db.execute(text("SELECT current_user"))
            observed_current_user.append(row.scalar())
            yield db

    app.dependency_overrides[get_db_for_session] = spying_get_db_for_session
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.post(
                "/meters/import-readings",
                files={"file": ("readings.csv", b"meter_serial_number,ts,value,unit,reading_type\n",
                                 "text/csv")},
                cookies={COOKIE_NAME: cookie},
            )
    finally:
        app.dependency_overrides.pop(get_db_for_session, None)

    assert resp.status_code == 201
    assert observed_current_user
    assert all(user == "voltai_app" for user in observed_current_user)
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_import_readings_route_enforces_rls.py -q`
Expected: PASS already — run to confirm, then keep as the permanent regression guard.

**Step 3-5:** No new implementation.
Run: `pytest tests/integration/test_import_readings_route_enforces_rls.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "test: guard POST /meters/import-readings against the get_db/get_db_for_session regression"`

---

### Task 75: `GET /ingestion-batches/{batch_id}`

**Files:**
- Modify: `backend/app/api/routes_ingestion.py`
- Test: `backend/tests/integration/test_ingestion_batches_route_detail.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_ingestion_batches_route_detail.py
import uuid
import pytest
from httpx import ASGITransport, AsyncClient
from fakeredis.aioredis import FakeRedis
from sqlalchemy import select
from app.main import app
from app.auth import dependencies
from app.auth.session import SessionStore
from app.auth.cookies import sign_session_id, COOKIE_NAME
from app.db import AsyncSessionLocal
from app.seed import seed_all, DEMO_USER_EMAIL
from app.models.user import User
from app.models.membership import Membership


async def _admin_cookie(monkeypatch):
    async with AsyncSessionLocal() as session:
        await seed_all(session)
        await session.commit()
        admin = (await session.execute(select(User).where(User.email == DEMO_USER_EMAIL))).scalar_one()
        membership = (await session.execute(
            select(Membership).where(Membership.user_id == admin.id))).scalar_one()
    fake = FakeRedis()
    monkeypatch.setattr(dependencies, "get_redis", lambda: fake)
    store = SessionStore(fake)
    session_id = await store.create(
        {"user_id": str(admin.id), "organization_id": str(membership.organization_id)})
    return sign_session_id(session_id)


@pytest.mark.asyncio
async def test_get_ingestion_batch_returns_404_for_unknown_id(monkeypatch):
    cookie = await _admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get(f"/ingestion-batches/{uuid.uuid4()}", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_get_ingestion_batch_returns_the_batch_summary(monkeypatch):
    from app import storage as storage_module
    storage_module._reset_file_storage_for_tests()
    cookie = await _admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        created = await client.post(
            "/meters/import-readings",
            files={"file": ("r.csv", b"meter_serial_number,ts,value,unit,reading_type\n", "text/csv")},
            cookies={COOKIE_NAME: cookie},
        )
        batch_id = created.json()["id"]
        resp = await client.get(f"/ingestion-batches/{batch_id}", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 200
    assert resp.json()["id"] == batch_id
    assert resp.json()["status"] == "succeeded"
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_ingestion_batches_route_detail.py -q`
Expected: FAIL with `404` for the wrong reason on the second test (route doesn't exist).

**Step 3: Write minimal implementation**
```python
# backend/app/api/routes_ingestion.py (append)
from fastapi import HTTPException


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
```

**Step 4: Run test to verify it passes**
Run: `pytest tests/integration/test_ingestion_batches_route_detail.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add GET /ingestion-batches/{batch_id} route"`

---

### Task 76: `GET /meters/{meter_id}/readings`

**Files:**
- Modify: `backend/app/api/routes_meters.py`
- Test: `backend/tests/integration/test_meters_route_readings.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_meters_route_readings.py
import uuid
import pytest
from httpx import ASGITransport, AsyncClient
from fakeredis.aioredis import FakeRedis
from sqlalchemy import select
from app.main import app
from app.auth import dependencies
from app.auth.session import SessionStore
from app.auth.cookies import sign_session_id, COOKIE_NAME
from app.db import AsyncSessionLocal
from app.seed import seed_all, DEMO_USER_EMAIL
from app.models.user import User
from app.models.membership import Membership


async def _admin_cookie(monkeypatch):
    async with AsyncSessionLocal() as session:
        await seed_all(session)
        await session.commit()
        admin = (await session.execute(select(User).where(User.email == DEMO_USER_EMAIL))).scalar_one()
        membership = (await session.execute(
            select(Membership).where(Membership.user_id == admin.id))).scalar_one()
    fake = FakeRedis()
    monkeypatch.setattr(dependencies, "get_redis", lambda: fake)
    store = SessionStore(fake)
    session_id = await store.create(
        {"user_id": str(admin.id), "organization_id": str(membership.organization_id)})
    return sign_session_id(session_id)


@pytest.mark.asyncio
async def test_get_meter_readings_returns_404_for_unknown_meter(monkeypatch):
    cookie = await _admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get(f"/meters/{uuid.uuid4()}/readings", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_get_meter_readings_lists_imported_readings_most_recent_first(monkeypatch):
    from app import storage as storage_module
    storage_module._reset_file_storage_for_tests()
    cookie = await _admin_cookie(monkeypatch)
    suffix = uuid.uuid4()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        site = (await client.post("/sites", json={"name": f"Readings Site {suffix}", "area_m2": 1},
                                   cookies={COOKIE_NAME: cookie})).json()
        meter = (await client.post(
            "/meters", json={"site_id": site["id"], "serial_number": f"SN-{suffix}"},
            cookies={COOKIE_NAME: cookie})).json()
        csv_content = (
            "meter_serial_number,ts,value,unit,reading_type\n"
            f"SN-{suffix},2026-01-01T00:00:00,10,kWh,interval\n"
            f"SN-{suffix},2026-01-02T00:00:00,20,kWh,interval\n"
        ).encode("utf-8")
        await client.post(
            "/meters/import-readings", files={"file": ("r.csv", csv_content, "text/csv")},
            cookies={COOKIE_NAME: cookie})

        resp = await client.get(f"/meters/{meter['id']}/readings", cookies={COOKIE_NAME: cookie})
    readings = resp.json()
    assert len(readings) == 2
    assert readings[0]["ts"] > readings[1]["ts"]  # most recent first
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_meters_route_readings.py -q`
Expected: FAIL with `404 Not Found` (route doesn't exist yet).

**Step 3: Write minimal implementation**
```python
# backend/app/api/routes_meters.py (append)
from app.models.meter_reading import MeterReading


@router.get("/meters/{meter_id}/readings")
async def list_meter_readings(
    meter_id: uuid.UUID,
    session: dict = Depends(require_permission("readings.read")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    meter = (await db.execute(
        select(Meter).where(Meter.id == meter_id, Meter.organization_id == organization_id)
    )).scalar_one_or_none()
    if meter is None:
        raise HTTPException(status_code=404, detail="meter not found")
    rows = (await db.execute(
        select(MeterReading).where(MeterReading.meter_id == meter_id)
        .order_by(MeterReading.ts.desc()).limit(500)
    )).scalars().all()
    return [
        {"id": str(r.id), "ts": r.ts.isoformat(), "value": str(r.value), "unit": r.unit,
         "quality": r.quality}
        for r in rows
    ]
```

**Step 4: Run test to verify it passes**
Run: `pytest tests/integration/test_meters_route_readings.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add GET /meters/{meter_id}/readings route"`

---

### Task 77: Cross-org HTTP isolation test — `GET /meters/{id}/readings` → 404

**Files:**
- Modify: `backend/tests/integration/test_meters_route_readings.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_meters_route_readings.py (append)
from app.models.organization import Organization
from app.models.role import Role
from app.models.permission import Permission
from app.models.role_permission import RolePermission


@pytest.mark.asyncio
async def test_org_b_gets_404_reading_org_as_meter_readings(monkeypatch):
    cookie_a = await _admin_cookie(monkeypatch)
    suffix = uuid.uuid4()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        site_a = (await client.post(
            "/sites", json={"name": f"Org A Readings Site {suffix}", "area_m2": 1},
            cookies={COOKIE_NAME: cookie_a})).json()
        meter_a = (await client.post(
            "/meters", json={"site_id": site_a["id"], "serial_number": f"SN-{suffix}"},
            cookies={COOKIE_NAME: cookie_a})).json()
        meter_id = meter_a["id"]

    async with AsyncSessionLocal() as session:
        org_b = Organization(name=f"Readings Iso B {suffix}")
        session.add(org_b)
        await session.flush()
        role_b = Role(organization_id=org_b.id, name="readings_reader_b", is_system_role=False)
        session.add(role_b)
        await session.flush()
        readings_read = (await session.execute(
            select(Permission).where(Permission.code == "readings.read"))).scalar_one()
        session.add(RolePermission(role_id=role_b.id, permission_id=readings_read.id))
        user_b = User(email=f"readings-iso-b-{suffix}@test.local")
        session.add(user_b)
        await session.flush()
        session.add(Membership(organization_id=org_b.id, user_id=user_b.id, role_id=role_b.id,
                                status="active"))
        await session.commit()

    fake = FakeRedis()
    monkeypatch.setattr(dependencies, "get_redis", lambda: fake)
    store = SessionStore(fake)
    session_id_b = await store.create({"user_id": str(user_b.id), "organization_id": str(org_b.id)})
    cookie_b = sign_session_id(session_id_b)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp_b = await client.get(f"/meters/{meter_id}/readings", cookies={COOKIE_NAME: cookie_b})
    assert resp_b.status_code == 404
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_meters_route_readings.py::test_org_b_gets_404_reading_org_as_meter_readings -q`
Expected: PASS already — run to confirm, then keep as the permanent HTTP-level cross-org
regression test for `meter_readings`, satisfying the phase-advance criterion's literal example.

**Step 3-5:** No new implementation.
Run: `pytest tests/integration/test_meters_route_readings.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "test: add cross-org 404 isolation test for GET /meters/{id}/readings"`

---

### Task 78: `frontend/lib/readings.ts` API functions

**Files:**
- Create: `frontend/lib/readings.ts`
- Test: `frontend/lib/readings.test.ts`

**Step 1: Write the failing test**
```ts
// frontend/lib/readings.test.ts
import { describe, it, expect, vi, afterEach } from "vitest";
import * as api from "./api";
import { listReadings, importReadings, getBatch } from "./readings";

afterEach(() => vi.restoreAllMocks());

describe("readings API functions", () => {
  it("listReadings gets /meters/{id}/readings", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue([]);
    await listReadings("m1");
    expect(spy).toHaveBeenCalledWith("/meters/m1/readings");
  });

  it("getBatch gets /ingestion-batches/{id}", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ id: "b1" });
    await getBatch("b1");
    expect(spy).toHaveBeenCalledWith("/ingestion-batches/b1");
  });

  it("importReadings posts multipart form data to /meters/import-readings", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ id: "b1", status: "succeeded" });
    const file = new File(["a,b\n"], "r.csv", { type: "text/csv" });
    await importReadings(file);
    expect(spy).toHaveBeenCalledWith(
      "/meters/import-readings",
      expect.objectContaining({ method: "POST", body: expect.any(FormData) })
    );
  });
});
```

**Step 2: Run test to verify it fails**
Run: `cd frontend && npm test -- lib/readings.test.ts`
Expected: FAIL with `Cannot find module './readings'`

**Step 3: Write minimal implementation**
```ts
// frontend/lib/readings.ts
import { apiFetch } from "./api";

export interface Reading {
  id: string;
  ts: string;
  value: string;
  unit: string;
  quality: string;
}

export interface IngestionBatchResult {
  id: string;
  status: string;
  row_count?: number;
  error_count?: number;
  error_summary?: string | null;
  data_source_id?: string;
}

export function listReadings(meterId: string): Promise<Reading[]> {
  return apiFetch<Reading[]>(`/meters/${meterId}/readings`);
}

export function getBatch(batchId: string): Promise<IngestionBatchResult> {
  return apiFetch<IngestionBatchResult>(`/ingestion-batches/${batchId}`);
}

export function importReadings(file: File): Promise<IngestionBatchResult> {
  const formData = new FormData();
  formData.append("file", file);
  return apiFetch<IngestionBatchResult>("/meters/import-readings", {
    method: "POST",
    body: formData,
  });
}
```

**Step 4: Run test to verify it passes**
Run: `cd frontend && npm test -- lib/readings.test.ts`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add readings/ingestion frontend API client functions"`

---

### Task 79: Tela 8 (minimal) — `MetersStatusList` component

**Files:**
- Create: `frontend/components/MetersStatusList.tsx`
- Test: `frontend/components/MetersStatusList.test.tsx`

**Step 1: Write the failing test**
```tsx
// frontend/components/MetersStatusList.test.tsx
import { describe, it, expect, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import * as metersApi from "../lib/meters";
import * as readingsApi from "../lib/readings";
import { MetersStatusList } from "./MetersStatusList";

describe("MetersStatusList", () => {
  it("shows each meter's last known reading, never a live heartbeat", async () => {
    vi.spyOn(metersApi, "listMeters").mockResolvedValue([
      { id: "m1", organization_id: "o1", site_id: "s1", utility_account_id: null,
        integration_id: null, serial_number: "SN-1", meter_type: "submeter", unit: "kWh",
        status: "active" },
    ]);
    vi.spyOn(readingsApi, "listReadings").mockResolvedValue([
      { id: "r1", ts: "2026-01-02T00:00:00", value: "42.000", unit: "kWh", quality: "good" },
    ]);

    render(<MetersStatusList />);

    await waitFor(() => expect(screen.getByText("SN-1")).toBeInTheDocument());
    expect(screen.getByText(/42.000/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Importar leituras" })).toHaveAttribute(
      "href", "/readings/import"
    );
  });

  it("shows a placeholder when a meter has no readings yet", async () => {
    vi.spyOn(metersApi, "listMeters").mockResolvedValue([
      { id: "m2", organization_id: "o1", site_id: "s1", utility_account_id: null,
        integration_id: null, serial_number: "SN-2", meter_type: "submeter", unit: "kWh",
        status: "active" },
    ]);
    vi.spyOn(readingsApi, "listReadings").mockResolvedValue([]);

    render(<MetersStatusList />);

    await waitFor(() => expect(screen.getByText("SN-2")).toBeInTheDocument());
    expect(screen.getByText("sem leituras")).toBeInTheDocument();
  });
});
```

**Step 2: Run test to verify it fails**
Run: `cd frontend && npm test -- components/MetersStatusList.test.tsx`
Expected: FAIL with `Cannot find module './MetersStatusList'`

**Step 3: Write minimal implementation**
```tsx
// frontend/components/MetersStatusList.tsx
"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { listMeters, Meter } from "../lib/meters";
import { listReadings, Reading } from "../lib/readings";

interface MeterRow {
  meter: Meter;
  lastReading: Reading | null;
}

export function MetersStatusList() {
  const [rows, setRows] = useState<MeterRow[]>([]);

  useEffect(() => {
    listMeters().then(async (meters) => {
      const built = await Promise.all(meters.map(async (meter) => {
        const readings = await listReadings(meter.id);
        return { meter, lastReading: readings[0] ?? null };
      }));
      setRows(built);
    });
  }, []);

  return (
    <div>
      <Link href="/readings/import">Importar leituras</Link>
      <table>
        <thead>
          <tr>
            <th>Número de série</th><th>Tipo</th><th>Unidade</th><th>Status</th>
            <th>Última leitura</th>
          </tr>
        </thead>
        <tbody>
          {rows.map(({ meter, lastReading }) => (
            <tr key={meter.id}>
              <td>{meter.serial_number}</td>
              <td>{meter.meter_type}</td>
              <td>{meter.unit}</td>
              <td>{meter.status}</td>
              <td>
                {lastReading
                  ? `${lastReading.value} ${lastReading.unit} em ${lastReading.ts}`
                  : "sem leituras"}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
```

**Step 4: Run test to verify it passes**
Run: `cd frontend && npm test -- components/MetersStatusList.test.tsx`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add MetersStatusList component (tela 8, minimal, non-IoT)"`

---

### Task 80: Tela 8 — `/meters` page

**Files:**
- Create: `frontend/app/meters/page.tsx`
- Test: `frontend/app/meters/page.test.tsx`

**Step 1: Write the failing test**
```tsx
// frontend/app/meters/page.test.tsx
import { describe, it, expect, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import * as metersApi from "../../lib/meters";
import MetersPage from "./page";

describe("MetersPage", () => {
  it("renders the meters status list (tela 8)", async () => {
    vi.spyOn(metersApi, "listMeters").mockResolvedValue([]);
    render(<MetersPage />);
    await waitFor(() => expect(
      screen.getByRole("link", { name: "Importar leituras" })
    ).toBeInTheDocument());
  });
});
```

**Step 2: Run test to verify it fails**
Run: `cd frontend && npm test -- app/meters/page.test.tsx`
Expected: FAIL with `Cannot find module './page'`

**Step 3: Write minimal implementation**
```tsx
// frontend/app/meters/page.tsx
import { MetersStatusList } from "../../components/MetersStatusList";

export default function MetersPage() {
  return (
    <main>
      <h1>Medidores</h1>
      <MetersStatusList />
    </main>
  );
}
```

**Step 4: Run test to verify it passes**
Run: `cd frontend && npm test -- app/meters/page.test.tsx`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: wire tela 8 (medidores, minimal non-IoT) page"`

---

### Task 81: `ImportReadingsForm` component + `/readings/import` page

**Files:**
- Create: `frontend/components/ImportReadingsForm.tsx`
- Create: `frontend/app/readings/import/page.tsx`
- Test: `frontend/components/ImportReadingsForm.test.tsx`

**Step 1: Write the failing test**
```tsx
// frontend/components/ImportReadingsForm.test.tsx
import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import * as readingsApi from "../lib/readings";
import { ImportReadingsForm } from "./ImportReadingsForm";

afterEach(() => vi.restoreAllMocks());

describe("ImportReadingsForm", () => {
  it("submits the chosen file to importReadings and shows the batch summary", async () => {
    const importSpy = vi.spyOn(readingsApi, "importReadings").mockResolvedValue({
      id: "b1", status: "partially_failed", row_count: 1, error_count: 1,
    });

    render(<ImportReadingsForm />);
    const file = new File(["meter_serial_number,ts,value,unit,reading_type\n"], "r.csv",
                           { type: "text/csv" });
    const input = screen.getByLabelText("Arquivo de leituras") as HTMLInputElement;
    fireEvent.change(input, { target: { files: [file] } });
    fireEvent.click(screen.getByRole("button", { name: "Importar" }));

    await waitFor(() => expect(importSpy).toHaveBeenCalledWith(file));
    expect(await screen.findByText(/1 linha\(s\) importada\(s\)/)).toBeInTheDocument();
    expect(screen.getByText(/1 erro\(s\)/)).toBeInTheDocument();
  });
});
```

**Step 2: Run test to verify it fails**
Run: `cd frontend && npm test -- components/ImportReadingsForm.test.tsx`
Expected: FAIL with `Cannot find module './ImportReadingsForm'`

**Step 3: Write minimal implementation**
```tsx
// frontend/components/ImportReadingsForm.tsx
"use client";
import { useState } from "react";
import { importReadings, IngestionBatchResult } from "../lib/readings";

export function ImportReadingsForm() {
  const [file, setFile] = useState<File | null>(null);
  const [result, setResult] = useState<IngestionBatchResult | null>(null);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!file) return;
    const batch = await importReadings(file);
    setResult(batch);
  }

  return (
    <form onSubmit={handleSubmit}>
      <label htmlFor="readings-file">Arquivo de leituras</label>
      <input id="readings-file" aria-label="Arquivo de leituras" type="file" accept=".csv"
             onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
      <button type="submit">Importar</button>
      {result && (
        <p>
          {result.status === "succeeded" && "Importação concluída. "}
          {result.status === "partially_failed" && "Importação concluída com erros. "}
          {result.status === "failed" && "Importação falhou. "}
          {result.row_count ?? 0} linha(s) importada(s), {result.error_count ?? 0} erro(s).
        </p>
      )}
    </form>
  );
}
```
```tsx
// frontend/app/readings/import/page.tsx
import { ImportReadingsForm } from "../../../components/ImportReadingsForm";

export default function ImportReadingsPage() {
  return (
    <main>
      <h1>Importar leituras</h1>
      <ImportReadingsForm />
    </main>
  );
}
```

**Step 4: Run test to verify it passes**
Run: `cd frontend && npm test -- components/ImportReadingsForm.test.tsx`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add manual reading import screen (M1-3)"`

---

### Task 82: Frontend CI job

**Files:**
- Modify: `.github/workflows/ci.yml`
- Test: manual verification (no new automated test — this task wires CI itself)

**Step 1: Write the failing test**
There is no unit test for a CI YAML file. The "test" here is: run the exact commands the new job
will run, locally, before editing the workflow.
Run: `cd frontend && npm ci && npm test`
Expected: FAIL only if any prior frontend task's test is broken — if all of Tasks 19-81 are green,
this already passes locally; the goal of this task is making CI run it automatically on every
push, which nothing currently does.

**Step 2:** N/A (same command as Step 1; there is nothing to "fail" at the CI-config level itself
before the job exists — the absence of CI coverage is the gap being closed).

**Step 3: Write minimal implementation**
```yaml
# .github/workflows/ci.yml (add a second job, same file)
  frontend-test:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-node@v4
        with:
          node-version: "20"
      - name: Install dependencies
        working-directory: frontend
        run: npm ci
      - name: Run frontend tests
        working-directory: frontend
        run: npm test
```

**Step 4: Run test to verify it passes**
Run: `cd frontend && npm ci && npm test` locally once more to confirm the exact commands CI will
run are green, then push and confirm the new `frontend-test` job is green in the Actions tab.
Expected: PASS

**Step 5: Commit**
`git commit -m "ci: add frontend-test job running Vitest on every push"`

---

### Task 83: ADR-0006 — Local filesystem object storage (dev-mode stub)

**Files:**
- Create: `docs/decisions/ADR-0006-local-file-storage.md`

**Step 1-4:** N/A (documentation task, no test).

**Step 5: Write the ADR**
```markdown
# ADR-0006: Local filesystem object storage behind a `FileStorage` interface (dev-mode)

**Status:** Accepted
**Context:** `architecture.md` §3 already decided object storage should be S3-compatible
(MinIO in dev, S3/R2 in production), but neither Fase 1 nor Fase 2 actually scaffolded any
object storage service — `docker-compose.yml` has no MinIO/S3 container, and no `files`-handling
code exists. M1-3 (manual spreadsheet ingestion) is the first feature in the codebase that needs
to durably store an uploaded file ("arquivo original preservado em `files`, nunca descartado" —
`backlog.md`, M2-1, the same principle applies here one phase early for the reading-import CSV).
**Decision:** Introduce a `FileStorage` abstract interface (`backend/app/storage/base.py`) with
exactly one implementation for now, `LocalFileStorage` (`backend/app/storage/local.py`), which
writes under a configurable local directory (`settings.file_storage_dir`, default
`./var/storage`, overridable via `VOLTAI_FILE_STORAGE_DIR`). `get_file_storage()` is the single
factory function all callers use; no caller ever imports `LocalFileStorage` directly.
**Why not stand up MinIO now:** Fase 3's only object-storage consumer is a single upload
endpoint for small CSV files. Adding a new Docker Compose service, a client SDK dependency, and
bucket/credential provisioning for that is disproportionate to this phase's scope, and would be
thrown away in favor of the real `S3FileStorage` implementation anyway once Fase 4's
heavier bill-PDF storage needs land. This does not reopen or contradict `architecture.md`'s
decision — it is a sequencing choice about *when* to wire the already-decided backend, scoped
explicitly as a dev-mode default.
**Consequences:** `files.bucket_key` values are local filesystem paths, not real S3 keys, until
an `S3FileStorage` is written; nothing that depends on `files.bucket_key`'s *format* (nothing
does yet) needs to change when that happens, only `get_file_storage()`'s internals. Production
deployment **must not** ship with `LocalFileStorage` (no durability, no multi-instance sharing) —
this is flagged here explicitly so it isn't missed before go-live (Fase 12's security review
should check this).
**Revisit when:** Fase 4 (bill PDF storage) or Fase 12 (commercial deployment review) — whichever
comes first forces writing `S3FileStorage` and switching `get_file_storage()`'s default.
```

**Step 6: Commit**
`git commit -m "docs: add ADR-0006 for local filesystem object storage (dev-mode stub)"`

---

### Task 84: Extend the tenancy isolation checklist for Fase 3's tables

**Files:**
- Modify: `backend/tests/TENANCY_ISOLATION_CHECKLIST.md`

**Step 1-4:** N/A (documentation task).

**Step 5: Write the update**
```markdown
# backend/tests/TENANCY_ISOLATION_CHECKLIST.md (append)

## Fase 3 (Módulo 1) coverage

Every table added in Fase 3 has its own two-org isolation test, added alongside the migration
that enables its RLS policy (not retrofitted later):
- `regions` — `tests/integration/test_rls_regions.py`
- `sites` — `tests/integration/test_rls_sites.py` (+ HTTP-level 404 tests in
  `test_sites_route_detail.py` / `test_sites_route_update.py`)
- `utility_accounts` — `tests/integration/test_rls_utility_accounts.py`
- `meters` — `tests/integration/test_rls_meters.py` (+ HTTP-level 404 test in
  `test_meters_route_detail.py`)
- `data_sources` — `tests/integration/test_rls_data_sources.py`
- `files` — `tests/integration/test_rls_files.py`
- `ingestion_batches` — `tests/integration/test_rls_ingestion_batches.py`
- `meter_readings` — `tests/integration/test_rls_meter_readings.py` (+ HTTP-level 404 test in
  `test_meters_route_readings.py`)

Fase 4 (Módulo 2: `energy_bills`, `bill_line_items`, `tariffs`) must follow the exact same
pattern: one two-org `tenant_scoped_session` isolation test per new table, added in the same
task as that table's RLS-enabling migration, plus at least one HTTP-level 403/404 test for its
primary read/write routes.
```

**Step 6: Commit**
`git commit -m "docs: extend tenancy isolation checklist with Fase 3 table coverage"`

---

### Task 85: Final phase-advance verification pass

**Files:** None (verification only — confirms the four numbered rules in
`docs/implementation-plan.md`'s "Critério de avanço entre fases" for this phase).

**Step 1: Run the full backend suite against a fresh database**
```bash
cd backend
PGPASSWORD=voltai psql -h localhost -U voltai -d voltai -c "CREATE EXTENSION IF NOT EXISTS pgcrypto;"
VOLTAI_DATABASE_URL=postgresql+asyncpg://voltai:voltai@localhost:5432/voltai alembic upgrade head
VOLTAI_DATABASE_URL=postgresql+asyncpg://voltai:voltai@localhost:5432/voltai python scripts/seed.py
PYTHONPATH=. pytest -q --ignore=tests/integration/test_login_keycloak_live.py
```
Expected: all tests pass, including every `test_rls_*`/`test_*_route_enforces_rls.py`/
cross-org-404 test added in this plan (criterion #1: every acceptance criterion backed by an
automated test in CI; criterion #2: no multi-tenant isolation test fails, and 8 new tables each
got one).

**Step 2: Run the full frontend suite**
```bash
cd frontend && npm ci && npm test
```
Expected: all tests pass, including every component test that simulates a button click and
asserts the corresponding API call fired (criterion #3: no screen has a non-functional button —
verified by Tasks 22-26, 45-48, 79-81's component tests, since telas 5-8 have no button in this
plan that isn't wired to a real `createX`/`updateX`/`importReadings` call).

**Step 3: Confirm ADR coverage**
Run: `ls docs/decisions/` — expect `ADR-0001` through `ADR-0006` present, with `ADR-0006` (Task 83)
covering this phase's one new technical decision (local object storage backend); no other
undocumented deviation from `architecture.md`/`data-model.md` was introduced (Assumptions 2-13
above record every judgment call made without needing a full ADR, since none of them change a
relation, `organization_id` obligation, or a money/quantity type per `data-model.md` §1's
"não deve mudar sem nova aprovação" rule).

**Step 4: Confirm migration chain integrity**
Run: `cd backend && VOLTAI_DATABASE_URL=postgresql+asyncpg://voltai:voltai@localhost:5432/voltai alembic history`
Expected: an unbroken chain from `<base>` through `0028` with no branch points, ending with this
plan's last migration (`0028_rls_meter_readings`, Task 65).

**Step 5:** No commit (verification-only task). If any check above fails, fix the specific task
that introduced the regression and re-run this task before declaring Fase 3 done.
