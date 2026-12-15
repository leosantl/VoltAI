# Fase 6 — Detecção de Anomalias (M3-1 a M3-4; telas 13–14) Implementation Plan

**Goal:** Ship a deterministic anomaly-detection engine (spike, night consumption, drift,
cross-site deviation) over existing `meter_readings` data, each finding classified with a
tariff-derived (never fixed) financial-impact estimate and severity, explained by a
template-only sentence, and exposed through a new `anomalies` table plus two screens: Central de
anomalias (tela 13, filterable by severity/site/status) and Detalhamento (tela 14, expected-vs-
actual, explanation, assumptions, data sources, confidence, "marcar como investigando" and
"resolver" — the latter blocked without a cause note).

**Architecture:** Same two-layer split as every prior phase's "motor": (1) pure, DB-free
functions in a new `app/analytics/` module family (`anomaly_detection.py`'s four detectors,
`anomaly_severity.py`, `anomaly_impact.py`, `anomaly_explanation.py`, and a capstone
`anomaly_pipeline.py::finalize_anomaly_candidate` that wires them together) — each independently
unit-tested with plain Python values, no Postgres; (2) a DB-touching orchestration function,
`app/jobs/anomaly_detection.py::run_anomaly_detection_for_organization`, that loads real
`sites`/`meters`/`meter_readings`/`tariffs` rows through `tenant_scoped_session` (RLS-enforced,
mirroring every other job/route in this codebase) and persists the pipeline's output as
`anomalies` rows — with a thin `scripts/run_anomaly_detection.py` CLI wrapper, exactly mirroring
the existing `scripts/seed.py` → `app/seed.py` split. A new `app/api/routes_anomalies.py` exposes
four read/write routes (`GET /anomalies`, `GET /anomalies/{id}`,
`POST /anomalies/{id}/investigate`, `POST /anomalies/{id}/resolve`) gated by two new permissions
(`anomalies.read`, `anomalies.resolve` — both literally named in `data-model.md`'s own permission
catalog example). Two new frontend screens (`/anomalies`, `/anomalies/[id]`) consume these routes,
following the `ExecutiveDashboard`/`BillReviewForm` component precedents exactly.

**Tech Stack:** Same as Fases 2–5 (Python 3.12, FastAPI, SQLAlchemy 2.0 async/asyncpg,
PostgreSQL 16, pytest + pytest-asyncio + httpx + fakeredis, Next.js 15, Vitest +
`@testing-library/react` + jsdom). No new runtime dependency — the detection engine is plain
Python (no scikit-learn/statistics-library dependency; see Assumption 4 on why ML is deferred).

## Conventions note (read this before writing any test in this plan)

Fase 5 left a documented, confirmed-empirically test-fixture gap in
`backend/tests/TENANCY_ISOLATION_CHECKLIST.md` ("Known issue: shared-demo-org test pollution"):
tests that insert fixtures directly into the single shared `"VoltAI Demo Org"` row and then assert
an **exact count** or **"organization has no X yet"** fail intermittently once other tests in the
same pytest session have already committed their own rows into that same org. This plan is
written to never repeat that mistake:

- Every test in this plan that asserts `"is_empty": true`, an exact anomaly count, or "zero
  anomalies for this org" creates its **own freshly-created, uniquely-named organization** first
  (the same one-line pattern `test_dashboard_route_cross_org_isolation.py` already uses:
  `Organization(name=f"... {uuid.uuid4()}")`), never the shared demo org, for that specific
  assertion.
- Every other test (happy-path, filters, detail, mutations) is free to use the shared demo org via
  `seed_all`/`_admin_cookie` as every prior phase's tests do, **as long as its assertion is scoped
  to a specific row it just created/returned by id** (e.g. "the anomaly I just created has
  `status == 'resolved'`"), never to an org-wide count or "the list has exactly N items."
- Tasks 23 and 28 below are this phase's direct instances of the first rule (an empty-state test
  and a cross-org isolation test, respectively) — both use a fresh org, not the demo org.

## Assumptions

Every judgment call below is a deliberate, reversible default — flag any of these to the client/
architect if it turns out wrong; none of them are load-bearing for later phases to work around.

1. **Repo state (verified live, not assumed):** `git log -1` shows `HEAD` at `45857ba` ("docs:
   document known shared-demo-org test-pollution gap, not a tenancy leak"), `git status --short`
   is empty (clean tree), `backend/migrations/versions/` tops out at `0034_rls_bill_line_items.py`,
   and `docs/decisions/` tops out at `ADR-0008-kpi-formulas.md`. This plan adds migrations `0035`
   and `0036`, and ADRs `0009`–`0011`.
2. **`anomalies` schema is exactly `data-model.md`'s own spec, unchanged.** `id, organization_id,
   site_id, meter_id (nullable), detected_at, period_start, period_end, anomaly_type, severity,
   estimated_impact_amount, confidence, methodology_version, assumptions jsonb, data_source_ids
   uuid[], status, explanation_text` — no new column is added anywhere in this plan. Two fields
   that need more structure than "jsonb"/"array" literally allow (the expected-vs-actual chart
   data for tela 14, and the mandatory cause note for "resolver") are deliberately packed **inside
   the existing `assumptions` jsonb**, not as new columns: `assumptions = {"notes": [...],
   "expected_value": ..., "actual_value": ..., "deviation_pct": ..., "chart_points": [...]}` at
   detection time, and `assumptions["resolution_note"/"resolved_by_user_id"/"resolved_at"]` added
   on resolve (Task 26). This keeps the already-approved schema untouched while still satisfying
   both UI needs — `assumptions` is explicitly jsonb for exactly this kind of additive, schema-free
   payload.
3. **`anomalies` has a single `id` primary key, so it needs no `AUDITED_EXCLUDE` entry** — every
   `INSERT`/`UPDATE` on it (including "investigar"/"resolver") is automatically captured in
   `audit_logs` by the existing interceptor with no new code, which is exactly how M3-3/Jornada 3's
   "nenhuma anomalia pode ser resolvida sem nota de causa registrada (auditável)" is satisfied:
   the cause note lives in `assumptions`, and the interceptor's before/after capture on the
   `UPDATE` makes it auditable for free (Task 2 is this phase's instance of the Fase-4-established
   regression check for this).
4. **Detection engine is deterministic statistical rules, not ML, in this phase.**
   `architecture.md` §7 lists "isolation forest" as a V1 option for the Anomaly Detection motor,
   but every number this codebase has produced so far (Fases 2–5) is a plain, auditable formula —
   introducing a scikit-learn model now would add a new runtime dependency and a non-trivial
   "why did the model flag this" explainability problem for zero proven benefit over a documented
   threshold rule, for the volume of synthetic/early-customer data this phase can actually test
   against. All four detectors (Tasks 7–10) are trailing-baseline-mean-and-threshold rules,
   each with its own `methodology_version` string so a future ML-based `v2` can coexist with
   historical `v1` results without silently reinterpreting them (`architecture.md` §7's own rule).
   Documented in **ADR-0009** (Task 12), including a synthetic precision/recall result (Task 11)
   — `isolation forest`/ML is an explicit "revisit when" item in that ADR, not abandoned.
5. **Detection operates over `meter_readings` only, not `energy_bills`, in this phase.** The
   backlog (M3-1) says "sobre dados existentes em `meter_readings`/`energy_bills`" — bill-level
   inconsistency detection (tariff mismatch, demand exceeded) already exists from Fase 4's
   `compare_bill`/M2-3, so this phase's four *new* anomaly types (spike, night consumption, drift,
   cross-site deviation) are all naturally per-reading/per-day signals that `meter_readings`
   answers directly; `energy_bills` is still the source `anomaly_impact.py` reads indirectly
   through each site's `tariffs` row (never bypassed). A site with zero `meter_readings` (bill-only
   sites, per M8-4's "V1 nunca assume que IoT existe") simply produces zero candidates for these
   four detectors — not an error, not a guess (same "no opinion without enough real data" discipline
   `kpi.py`/`period_series.py` already established).
6. **Execution model: a synchronous script/job function, not an HTTP route, not an RQ worker —
   mirroring ADR-0007's exact reasoning.** There is no tela for "rodar detecção agora" among the 28
   screens (telas 13–14 only *display* already-detected anomalies), and this repo still has no RQ
   worker wired to anything (`rq` sits unused in `requirements.txt` since Fase 1, per ADR-0007).
   `app/jobs/anomaly_detection.py::run_anomaly_detection_for_organization` (Task 19) is a plain
   async function, invoked by a thin CLI wrapper `scripts/run_anomaly_detection.py` (Task 20)
   exactly mirroring the existing `scripts/seed.py` → `app/seed.py` split — not a new permission,
   not a new route. This is additive: a future phase can wrap the exact same job function in an
   RQ task or a cron-triggered route without rewriting its logic.
7. **Two new permissions, matching `data-model.md`'s own literal example.** `anomalies.read`
   (granted to all four system roles, following the established `*.read`-goes-to-everyone
   precedent from Fase 5's Assumption 7) and `anomalies.resolve` (granted only to `org_admin` and
   `facility_manager` — Jornada 3's protagonist is explicitly "Gestor de Unidade," and `auditor`'s
   existing differentiated permission, `bills.audit`, is about bill confirmation, not anomaly
   triage, so it is not extended here). No `anomalies.write` permission is introduced: the only
   process that creates `anomalies` rows is the job function (Assumption 6), which runs with the
   database's own RLS-scoped session, not through a permission-gated HTTP route.
8. **"Criar recomendação" is a disabled stub button, not a route.** `user-journeys.md` Jornada 3
   step 4 mentions linking an anomaly to a new or existing Recommendation, but `recommendations`
   (Módulo 5, Fase 8) does not exist yet. Per this plan's explicit scope boundary: Task 35 renders
   a permanently-`disabled` "Criar recomendação (disponível na Fase 8)" button with no backend
   route behind it at all — not a route that "records intent," which would invent half of a
   `recommendations`-adjacent contract now that Fase 8 would then have to either honor or discard.
   A disabled button is the smallest honest placeholder; **no task in this plan creates, queries,
   or references a `recommendations` table.**
9. **M3-4's LLM fluency layer is unimplemented, not merely disabled.** `architecture.md` §7 allows
   an optional, feature-flagged LLM layer that only rewrites phrasing, never numbers. This
   codebase has no feature-flag infrastructure at all yet (that is Módulo 10/M10-4, Fase 11) — ADR-
   0011 (Task 17) documents this explicitly as the honest reason no `anomaly_llm_explanation`
   setting/toggle is added in this phase: there is nothing to toggle, so M3-4's "desligar a flag
   não altera nenhum número" is satisfied vacuously (every anomaly's `explanation_text` is always
   the Task 16 deterministic template, with no code path anywhere that calls an LLM). Explicitly a
   "revisit when" item in ADR-0011 once Módulo 10's flag infrastructure exists.
10. **Decimal-via-string-parsing in every new integration test.** Every numeric field this phase's
    routes return (`confidence`, `estimated_impact_amount`, values inside `assumptions`) is
    serialized as a string (`str(Decimal(...))`), exactly like every prior phase's money/kWh
    fields; every new integration test parses the response field back into `Decimal(...)` before
    comparing, never asserting an exact string/trailing-zero rendering.
11. **This is the first use of a Postgres array column (`data_source_ids uuid[]`) anywhere in this
    codebase.** Task 4/5 add a dedicated round-trip test (insert a row with a non-empty array,
    read it back as a Python list of `uuid.UUID`) specifically because there is no existing
    precedent in this repo to lean on for `ARRAY(UUID(...))` behaving as expected through
    SQLAlchemy's async engine.
12. **Migration/ADR numbering:** two new migrations, `0035_create_anomalies` and
    `0036_rls_anomalies`; three new ADRs, `ADR-0009` (detection methodology + execution model),
    `ADR-0010` (severity + financial impact formula), `ADR-0011` (deterministic-only explanation,
    LLM layer unimplemented).
13. Numbering in this document restarts at Task 1 (new plan file).

---

# Part A — Permission + `anomalies` table (migrations + RLS)

### Task 1: Extend permission catalog + role grants for Módulo 3

**Files:**
- Modify: `backend/app/seed.py`
- Test: `backend/tests/integration/test_seed_anomalies_permissions.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_seed_anomalies_permissions.py
import pytest
from sqlalchemy import select
from app.db import AsyncSessionLocal
from app.models.permission import Permission
from app.models.role import Role
from app.models.role_permission import RolePermission
from app.seed import seed_permissions_and_system_roles


async def _granted_codes(session, role_name: str) -> list[str]:
    role = (await session.execute(
        select(Role).where(Role.name == role_name, Role.organization_id.is_(None))
    )).scalar_one()
    return (await session.execute(
        select(Permission.code)
        .join(RolePermission, RolePermission.permission_id == Permission.id)
        .where(RolePermission.role_id == role.id)
    )).scalars().all()


@pytest.mark.asyncio
async def test_anomalies_read_is_granted_to_every_system_role():
    async with AsyncSessionLocal() as session:
        await seed_permissions_and_system_roles(session)
        await session.commit()

        permission = (await session.execute(
            select(Permission).where(Permission.code == "anomalies.read")
        )).scalar_one_or_none()
        assert permission is not None

        for role_name in ("org_admin", "facility_manager", "auditor", "executive_viewer"):
            codes = await _granted_codes(session, role_name)
            assert "anomalies.read" in codes, f"{role_name} must have anomalies.read"


@pytest.mark.asyncio
async def test_anomalies_resolve_is_granted_only_to_org_admin_and_facility_manager():
    async with AsyncSessionLocal() as session:
        await seed_permissions_and_system_roles(session)
        await session.commit()

        permission = (await session.execute(
            select(Permission).where(Permission.code == "anomalies.resolve")
        )).scalar_one_or_none()
        assert permission is not None

        for role_name in ("org_admin", "facility_manager"):
            codes = await _granted_codes(session, role_name)
            assert "anomalies.resolve" in codes, f"{role_name} must have anomalies.resolve"
        for role_name in ("auditor", "executive_viewer"):
            codes = await _granted_codes(session, role_name)
            assert "anomalies.resolve" not in codes, f"{role_name} must NOT have anomalies.resolve"
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_seed_anomalies_permissions.py -q`
Expected: FAIL — `anomalies.read`/`anomalies.resolve` don't exist in `PERMISSION_CATALOG` yet.

**Step 3: Write minimal implementation**
```python
# backend/app/seed.py (modify)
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
    ("bills.write", "Upload and correct energy bills and their line items"),
    ("bills.read", "View energy bills, their line items and comparison/audit history"),
    ("bills.audit", "Confirm an energy bill into audited status"),
    ("tariffs.write", "Create/update tariffs"),
    ("tariffs.read", "View tariffs"),
    ("dashboard.read", "View consumption dashboards, portfolio drill-down and executive KPIs"),
    ("anomalies.read", "View detected anomalies (central de anomalias + detalhamento)"),
    ("anomalies.resolve", "Mark an anomaly as investigating or resolved (with a cause note)"),
]

SYSTEM_ROLES = {
    "org_admin": ["users.manage", "users.view", "memberships.manage",
                  "sites.write", "sites.read", "meters.write", "meters.read",
                  "readings.write", "readings.read",
                  "bills.write", "bills.read", "bills.audit", "tariffs.write", "tariffs.read",
                  "dashboard.read", "anomalies.read", "anomalies.resolve"],
    "facility_manager": ["users.view", "sites.write", "sites.read",
                          "meters.write", "meters.read",
                          "readings.write", "readings.read",
                          "bills.write", "bills.read", "tariffs.read",
                          "dashboard.read", "anomalies.read", "anomalies.resolve"],
    "auditor": ["users.view", "sites.read", "meters.read", "readings.read",
                "bills.write", "bills.read", "bills.audit", "tariffs.read",
                "dashboard.read", "anomalies.read"],
    "executive_viewer": ["sites.read", "meters.read", "readings.read",
                          "bills.read", "tariffs.read",
                          "dashboard.read", "anomalies.read"],
}
```

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/integration/test_seed_anomalies_permissions.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add anomalies.read/anomalies.resolve permissions and role grants"`

---

### Task 2: Confirm `Anomaly` will not need an `AUDITED_EXCLUDE` entry

**Files:**
- Modify: `backend/tests/test_audit_exclude_coverage_m2.py` → copy pattern into new file
- Test: `backend/tests/test_audit_exclude_coverage_m3.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_audit_exclude_coverage_m3.py
def test_anomaly_model_has_a_single_id_primary_key_and_is_not_excluded_from_audit():
    # Imported lazily: this module doesn't exist until Task 3 lands.
    from app.models.anomaly import Anomaly
    from app.audit.interceptor import AUDITED_EXCLUDE

    pk_cols = list(Anomaly.__table__.primary_key.columns)
    assert len(pk_cols) == 1 and pk_cols[0].name == "id", (
        "Anomaly has a non-single-id primary key and must be added to AUDITED_EXCLUDE "
        "(see RolePermission's entry for why)"
    )
    assert Anomaly not in AUDITED_EXCLUDE
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/test_audit_exclude_coverage_m3.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.models.anomaly'`

**Step 3: No implementation yet** — this task only adds the regression test; Task 3's model
creation is what makes it pass (same split Fase 4's Task 2 used for `Tariff`/`EnergyBill`/
`BillLineItem`, condensed here to a single adjacent task since this phase adds only one model).

**Step 4: Run test to verify it still fails for the documented reason**
Run: `cd backend && pytest tests/test_audit_exclude_coverage_m3.py -q`
Expected: FAIL with the same `ModuleNotFoundError` — confirms the test is wired correctly before
Task 3 makes it pass.

**Step 5: Commit**
`git commit -m "test: add audit-exclude coverage regression test for the Anomaly model"`

---

### Task 3: `Anomaly` model

**Files:**
- Create: `backend/app/models/anomaly.py`
- Modify: `backend/app/models/__init__.py`
- Test: `backend/tests/test_models_anomaly.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_models_anomaly.py
def test_anomalies_table_has_expected_columns_and_constraints():
    from app.models.anomaly import Anomaly
    cols = {c.name for c in Anomaly.__table__.columns}
    assert {"id", "organization_id", "site_id", "meter_id", "detected_at", "period_start",
            "period_end", "anomaly_type", "severity", "estimated_impact_amount", "confidence",
            "methodology_version", "assumptions", "data_source_ids", "status",
            "explanation_text", "created_at", "updated_at"} <= cols
    assert Anomaly.__table__.c.organization_id.nullable is False
    assert Anomaly.__table__.c.site_id.nullable is False
    assert Anomaly.__table__.c.meter_id.nullable is True
    assert Anomaly.__table__.c.estimated_impact_amount.nullable is True
    constraint_names = {c.name for c in Anomaly.__table__.constraints}
    assert "ck_anomalies_anomaly_type" in constraint_names
    assert "ck_anomalies_severity" in constraint_names
    assert "ck_anomalies_status" in constraint_names
    assert "ck_anomalies_period_range" in constraint_names
    assert "ck_anomalies_confidence_range" in constraint_names
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/test_models_anomaly.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.models.anomaly'`

**Step 3: Write minimal implementation**
```python
# backend/app/models/anomaly.py
import uuid
from datetime import date, datetime
from decimal import Decimal
from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, Numeric, Text, func, text
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column
from app.models.base import Base


class Anomaly(Base):
    __tablename__ = "anomalies"
    __table_args__ = (
        CheckConstraint("anomaly_type IN ('spike','night_consumption','drift',"
                         "'cross_site_deviation')", name="ck_anomalies_anomaly_type"),
        CheckConstraint("severity IN ('low','medium','high','critical')",
                         name="ck_anomalies_severity"),
        CheckConstraint("status IN ('open','investigating','resolved','dismissed')",
                         name="ck_anomalies_status"),
        CheckConstraint("period_end >= period_start", name="ck_anomalies_period_range"),
        CheckConstraint("confidence >= 0 AND confidence <= 1",
                         name="ck_anomalies_confidence_range"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True,
                                           server_default=func.gen_random_uuid())
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False)
    site_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("sites.id"), nullable=False)
    meter_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("meters.id"), nullable=True)
    detected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False,
                                                   server_default=func.now())
    period_start: Mapped[date] = mapped_column(Date, nullable=False)
    period_end: Mapped[date] = mapped_column(Date, nullable=False)
    anomaly_type: Mapped[str] = mapped_column(nullable=False)
    severity: Mapped[str] = mapped_column(nullable=False)
    estimated_impact_amount: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    confidence: Mapped[Decimal] = mapped_column(Numeric(5, 4), nullable=False)
    methodology_version: Mapped[str] = mapped_column(nullable=False)
    assumptions: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default="{}")
    data_source_ids: Mapped[list[uuid.UUID]] = mapped_column(
        ARRAY(UUID(as_uuid=True)), nullable=False, server_default=text("'{}'::uuid[]"))
    status: Mapped[str] = mapped_column(nullable=False, server_default="open")
    explanation_text: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                  server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                  server_default=func.now(),
                                                  onupdate=func.now(), nullable=False)
```
```python
# backend/app/models/__init__.py (append)
from app.models.anomaly import Anomaly  # noqa: F401
```

**Step 4: Run tests to verify they pass**
Run: `cd backend && pytest tests/test_models_anomaly.py tests/test_audit_exclude_coverage_m3.py -q`
Expected: PASS for both (this closes out Task 2's regression test too).

**Step 5: Commit**
`git commit -m "feat: add Anomaly model"`

---

### Task 4: Migration `0035_create_anomalies`

**Files:**
- Create: `backend/migrations/versions/0035_create_anomalies.py`
- Test: `backend/tests/integration/test_migration_anomalies.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_migration_anomalies.py
import uuid
import pytest
from sqlalchemy import text
from app.db import engine


async def _org_and_site(conn) -> tuple:
    org_id = (await conn.execute(text(
        f"INSERT INTO organizations (name) VALUES ('Anomaly Migration Org {uuid.uuid4()}') "
        "RETURNING id"))).scalar()
    site_id = (await conn.execute(text(
        "INSERT INTO sites (organization_id, name, area_m2) VALUES (:o, 'Anomaly Site', 100) "
        "RETURNING id"), {"o": org_id})).scalar()
    return org_id, site_id


@pytest.mark.asyncio
async def test_anomalies_table_rejects_period_end_before_period_start():
    async with engine.begin() as conn:
        org_id, site_id = await _org_and_site(conn)
        with pytest.raises(Exception):
            await conn.execute(text(
                "INSERT INTO anomalies (organization_id, site_id, period_start, period_end, "
                "anomaly_type, severity, confidence, methodology_version, explanation_text) "
                "VALUES (:o, :s, '2026-02-01', '2026-01-01', 'spike', 'high', 0.8, 'spike.v1', "
                "'teste')"), {"o": org_id, "s": site_id})


@pytest.mark.asyncio
async def test_anomalies_table_rejects_confidence_above_one():
    async with engine.begin() as conn:
        org_id, site_id = await _org_and_site(conn)
        with pytest.raises(Exception):
            await conn.execute(text(
                "INSERT INTO anomalies (organization_id, site_id, period_start, period_end, "
                "anomaly_type, severity, confidence, methodology_version, explanation_text) "
                "VALUES (:o, :s, '2026-01-01', '2026-01-01', 'spike', 'high', 1.5, 'spike.v1', "
                "'teste')"), {"o": org_id, "s": site_id})


@pytest.mark.asyncio
async def test_anomalies_table_accepts_a_valid_row_with_array_and_jsonb_round_trip():
    async with engine.begin() as conn:
        org_id, site_id = await _org_and_site(conn)
        reading_id = str(uuid.uuid4())
        row = (await conn.execute(text(
            "INSERT INTO anomalies (organization_id, site_id, period_start, period_end, "
            "anomaly_type, severity, confidence, methodology_version, explanation_text, "
            "assumptions, data_source_ids) VALUES (:o, :s, '2026-01-01', '2026-01-01', 'spike', "
            "'high', 0.8, 'spike.v1', 'teste', :a, :d) RETURNING id, assumptions, data_source_ids"),
            {"o": org_id, "s": site_id, "a": '{"notes": ["x"]}', "d": [reading_id]})).one()
        assert row.assumptions == {"notes": ["x"]}
        assert [str(x) for x in row.data_source_ids] == [reading_id]
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_migration_anomalies.py -q`
Expected: FAIL with `UndefinedTable: relation "anomalies" does not exist`

**Step 3: Write minimal implementation**
```python
# backend/migrations/versions/0035_create_anomalies.py
"""create anomalies"""
from alembic import op
import sqlalchemy as sa

revision = "0035"
down_revision = "0034"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "anomalies",
        sa.Column("id", sa.dialects.postgresql.UUID(as_uuid=True), primary_key=True,
                   server_default=sa.text("gen_random_uuid()")),
        sa.Column("organization_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("site_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("sites.id"), nullable=False),
        sa.Column("meter_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("meters.id"), nullable=True),
        sa.Column("detected_at", sa.DateTime(timezone=True), nullable=False,
                   server_default=sa.text("now()")),
        sa.Column("period_start", sa.Date, nullable=False),
        sa.Column("period_end", sa.Date, nullable=False),
        sa.Column("anomaly_type", sa.Text, nullable=False),
        sa.Column("severity", sa.Text, nullable=False),
        sa.Column("estimated_impact_amount", sa.Numeric(14, 2), nullable=True),
        sa.Column("confidence", sa.Numeric(5, 4), nullable=False),
        sa.Column("methodology_version", sa.Text, nullable=False),
        sa.Column("assumptions", sa.dialects.postgresql.JSONB, nullable=False,
                   server_default="{}"),
        sa.Column("data_source_ids",
                   sa.dialects.postgresql.ARRAY(sa.dialects.postgresql.UUID(as_uuid=True)),
                   nullable=False, server_default=sa.text("'{}'::uuid[]")),
        sa.Column("status", sa.Text, nullable=False, server_default="open"),
        sa.Column("explanation_text", sa.Text, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                   server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False,
                   server_default=sa.text("now()")),
        sa.CheckConstraint("anomaly_type IN ('spike','night_consumption','drift',"
                            "'cross_site_deviation')", name="ck_anomalies_anomaly_type"),
        sa.CheckConstraint("severity IN ('low','medium','high','critical')",
                            name="ck_anomalies_severity"),
        sa.CheckConstraint("status IN ('open','investigating','resolved','dismissed')",
                            name="ck_anomalies_status"),
        sa.CheckConstraint("period_end >= period_start", name="ck_anomalies_period_range"),
        sa.CheckConstraint("confidence >= 0 AND confidence <= 1",
                            name="ck_anomalies_confidence_range"),
    )


def downgrade() -> None:
    op.drop_table("anomalies")
```

**Step 4: Run to verify it passes**
Run:
```bash
cd backend
VOLTAI_DATABASE_URL=postgresql+asyncpg://voltai:voltai@localhost:5432/voltai alembic upgrade head
pytest tests/integration/test_migration_anomalies.py -q
```
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add anomalies migration with type/severity/status/period/confidence CHECK constraints"`

---

### Task 5: Migration `0036_rls_anomalies`

**Files:**
- Create: `backend/migrations/versions/0036_rls_anomalies.py`
- Test: `backend/tests/integration/test_rls_anomalies.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_rls_anomalies.py
import uuid
import pytest
from sqlalchemy import text
from app.db import tenant_scoped_session


@pytest.mark.asyncio
async def test_org_a_cannot_read_org_b_anomaly():
    suffix = uuid.uuid4()
    async for session in tenant_scoped_session(None):
        rows = (await session.execute(text(
            "INSERT INTO organizations (name) VALUES "
            f"('Anomaly Iso A {suffix}'), ('Anomaly Iso B {suffix}') RETURNING id, name"
        ))).all()
        await session.commit()
    by_name = {name: str(oid) for oid, name in rows}
    org_a_id = by_name[f"Anomaly Iso A {suffix}"]
    org_b_id = by_name[f"Anomaly Iso B {suffix}"]

    async for session in tenant_scoped_session(org_a_id):
        site_id = (await session.execute(text(
            "INSERT INTO sites (organization_id, name, area_m2) VALUES (:o, 'Iso Site', 100) "
            "RETURNING id"), {"o": org_a_id})).scalar()
        anomaly_id = (await session.execute(text(
            "INSERT INTO anomalies (organization_id, site_id, period_start, period_end, "
            "anomaly_type, severity, confidence, methodology_version, explanation_text) "
            "VALUES (:o, :s, '2026-01-01', '2026-01-01', 'spike', 'high', 0.8, 'spike.v1', "
            "'teste') RETURNING id"), {"o": org_a_id, "s": site_id})).scalar()
        await session.commit()

    async for session in tenant_scoped_session(org_b_id):
        result = await session.execute(text("SELECT id FROM anomalies WHERE id = :a"),
                                         {"a": anomaly_id})
        assert result.first() is None
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_rls_anomalies.py -q`
Expected: FAIL — row is visible cross-org without RLS.

**Step 3: Write minimal implementation**
```python
# backend/migrations/versions/0036_rls_anomalies.py
"""enable row-level security on anomalies"""
from alembic import op

revision = "0036"
down_revision = "0035"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE anomalies ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE anomalies FORCE ROW LEVEL SECURITY")
    op.execute("""
        CREATE POLICY anomalies_isolation ON anomalies
        USING (organization_id = NULLIF(current_setting('app.current_org', true), '')::uuid)
    """)


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS anomalies_isolation ON anomalies")
    op.execute("ALTER TABLE anomalies DISABLE ROW LEVEL SECURITY")
```

**Step 4: Run to verify it passes**
Run:
```bash
cd backend
VOLTAI_DATABASE_URL=postgresql+asyncpg://voltai:voltai@localhost:5432/voltai alembic upgrade head
pytest tests/integration/test_rls_anomalies.py -q
```
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: enable RLS isolation policy on anomalies"`

---

# Part B — Pure detection, severity, impact and explanation functions (DB-free, unit tested)

### Task 6: Shared dataclasses + daily-aggregation helpers

**Files:**
- Create: `backend/app/analytics/anomaly_detection.py`
- Test: `backend/tests/test_analytics_anomaly_detection.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_analytics_anomaly_detection.py
from datetime import date, datetime, timezone
from decimal import Decimal
from app.analytics.anomaly_detection import ReadingPoint, _daily_totals, _ids_by_day


def _pt(id_, day, hour, value):
    return ReadingPoint(id=id_, ts=datetime(day.year, day.month, day.day, hour,
                                             tzinfo=timezone.utc), value=Decimal(value))


def test_daily_totals_sums_same_day_readings_and_keeps_days_separate():
    readings = [
        _pt("r1", date(2026, 1, 1), 0, "10"),
        _pt("r2", date(2026, 1, 1), 12, "15"),
        _pt("r3", date(2026, 1, 2), 0, "20"),
    ]
    totals = _daily_totals(readings)
    assert totals == {date(2026, 1, 1): Decimal("25"), date(2026, 1, 2): Decimal("20")}


def test_ids_by_day_groups_reading_ids_per_calendar_day():
    readings = [
        _pt("r1", date(2026, 1, 1), 0, "10"),
        _pt("r2", date(2026, 1, 1), 12, "15"),
        _pt("r3", date(2026, 1, 2), 0, "20"),
    ]
    ids = _ids_by_day(readings)
    assert ids == {date(2026, 1, 1): ["r1", "r2"], date(2026, 1, 2): ["r3"]}
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/test_analytics_anomaly_detection.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.analytics.anomaly_detection'`

**Step 3: Write minimal implementation**
```python
# backend/app/analytics/anomaly_detection.py
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, ROUND_HALF_UP

# Formulas and thresholds documented in docs/decisions/ADR-0009-anomaly-detection-engine.md
# (M3-1's literal acceptance criterion: "saida sempre com confidence, assumptions,
# data_source_ids; testado contra casos sinteticos conhecidos").


@dataclass
class ReadingPoint:
    id: str  # meter_readings.id, as str — this IS the data_source_ids ingredient
    ts: "datetime"
    value: Decimal


@dataclass
class AnomalyCandidate:
    anomaly_type: str
    site_id: str
    meter_id: str | None
    period_start: date
    period_end: date
    expected_value: Decimal
    actual_value: Decimal
    deviation_pct: Decimal
    deviation_kwh: Decimal | None  # None for intensity-metric types (cross_site_deviation)
    confidence: Decimal
    notes: list[str]
    data_source_ids: list[str]
    chart_points: list[dict]
    methodology_version: str


def _daily_totals(readings: list[ReadingPoint]) -> dict[date, Decimal]:
    totals: dict[date, Decimal] = {}
    for r in readings:
        day = r.ts.date()
        totals[day] = totals.get(day, Decimal("0")) + r.value
    return totals


def _ids_by_day(readings: list[ReadingPoint]) -> dict[date, list[str]]:
    ids: dict[date, list[str]] = {}
    for r in readings:
        ids.setdefault(r.ts.date(), []).append(r.id)
    return ids


def _percent_deviation(expected: Decimal, actual: Decimal) -> Decimal:
    """Signed percentage deviation of `actual` from `expected`. Never divides by a zero
    `expected` (returns 0, the only case where "no deviation" and "cannot compute" coincide
    harmlessly, since every caller already guards `expected == 0` before calling this)."""
    if expected == 0:
        return Decimal("0")
    return ((actual - expected) / expected * 100).quantize(Decimal("0.01"),
                                                            rounding=ROUND_HALF_UP)


def _scaled_confidence(deviation_pct: Decimal, threshold_pct: Decimal) -> Decimal:
    """Confidence scales linearly from 0.50 right at the minimum flagging threshold up to a
    capped 0.99 at 2x the threshold or beyond. A simple, monotonic, deterministic mapping —
    documented in ADR-0009 as a heuristic, not a calibrated statistical probability."""
    magnitude = abs(deviation_pct)
    raw = (magnitude / threshold_pct) * Decimal("0.5")
    return min(Decimal("0.99"), raw).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
```
Also add, near the top of the file, the real import the forward-reference needs:
```python
# backend/app/analytics/anomaly_detection.py (fix the `datetime` forward reference)
from datetime import date, datetime
```
(replace `from datetime import date` with the line above, and change `ts: "datetime"` to
`ts: datetime` in `ReadingPoint`).

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/test_analytics_anomaly_detection.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add AnomalyCandidate/ReadingPoint dataclasses and daily-aggregation helpers"`

---

### Task 7: `detect_spikes`

**Files:**
- Modify: `backend/app/analytics/anomaly_detection.py`
- Test: `backend/tests/test_analytics_anomaly_detection.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_analytics_anomaly_detection.py (append)
from datetime import timedelta
from app.analytics.anomaly_detection import detect_spikes


def _series(start: date, n_days: int, value_fn):
    readings = []
    for i in range(n_days):
        day = start + timedelta(days=i)
        readings.append(_pt(f"r{i}", day, 12, str(value_fn(i, day))))
    return readings


def test_detect_spikes_flags_a_day_well_above_the_trailing_baseline():
    readings = _series(date(2026, 1, 1), 10, lambda i, d: 250 if i == 9 else 100)
    candidates = detect_spikes("site-1", "meter-1", readings)
    assert len(candidates) == 1
    c = candidates[0]
    assert c.anomaly_type == "spike"
    assert c.period_start == c.period_end == date(2026, 1, 10)
    assert c.actual_value == Decimal("250")
    assert c.expected_value == Decimal("100.000")
    assert c.deviation_pct == Decimal("150.00")
    assert c.confidence > 0
    assert set(c.data_source_ids) == {f"r{i}" for i in range(10)}


def test_detect_spikes_does_not_flag_normal_variation():
    readings = _series(date(2026, 1, 1), 10, lambda i, d: 100 + (i % 2))
    assert detect_spikes("site-1", "meter-1", readings) == []


def test_detect_spikes_never_flags_without_a_full_baseline_window():
    # Only 5 days of history (< 7-day baseline window) — never guesses, even with a huge jump.
    readings = _series(date(2026, 1, 1), 5, lambda i, d: 500 if i == 4 else 100)
    assert detect_spikes("site-1", "meter-1", readings) == []
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/test_analytics_anomaly_detection.py -q`
Expected: FAIL with `ImportError: cannot import name 'detect_spikes'`

**Step 3: Write minimal implementation**
```python
# backend/app/analytics/anomaly_detection.py (append)
_BASELINE_WINDOW_DAYS = 7
_SPIKE_THRESHOLD_PCT = Decimal("30")
SPIKE_METHODOLOGY_VERSION = "spike.v1"


def detect_spikes(site_id: str, meter_id: str, readings: list[ReadingPoint]) -> list[AnomalyCandidate]:
    """M3-1 'picos de consumo': flags a calendar day whose total consumption exceeds the trailing
    `_BASELINE_WINDOW_DAYS`-day mean by at least `_SPIKE_THRESHOLD_PCT`. Never flags — and never
    invents a baseline for — a day with fewer than `_BASELINE_WINDOW_DAYS` days of prior history;
    insufficient data means no opinion, not a guess (same discipline as
    `period_series.py::build_period_series`)."""
    daily = _daily_totals(readings)
    ids_by_day = _ids_by_day(readings)
    days = sorted(daily)
    candidates: list[AnomalyCandidate] = []
    for i, day in enumerate(days):
        window = days[max(0, i - _BASELINE_WINDOW_DAYS):i]
        if len(window) < _BASELINE_WINDOW_DAYS:
            continue
        baseline_mean = sum((daily[d] for d in window), Decimal("0")) / len(window)
        if baseline_mean == 0:
            continue
        actual = daily[day]
        deviation_pct = _percent_deviation(baseline_mean, actual)
        if deviation_pct < _SPIKE_THRESHOLD_PCT:
            continue
        expected = baseline_mean.quantize(Decimal("0.001"))
        data_source_ids = [rid for d in window for rid in ids_by_day[d]] + ids_by_day[day]
        candidates.append(AnomalyCandidate(
            anomaly_type="spike", site_id=site_id, meter_id=meter_id,
            period_start=day, period_end=day,
            expected_value=expected, actual_value=actual, deviation_pct=deviation_pct,
            deviation_kwh=(actual - baseline_mean).quantize(Decimal("0.001")),
            confidence=_scaled_confidence(deviation_pct, _SPIKE_THRESHOLD_PCT),
            notes=[f"baseline = media dos {_BASELINE_WINDOW_DAYS} dias anteriores "
                   f"({window[0].isoformat()} a {window[-1].isoformat()})"],
            data_source_ids=data_source_ids,
            chart_points=[
                {"period": f"baseline ({window[0].isoformat()} a {window[-1].isoformat()})",
                 "expected": str(expected), "actual": str(expected)},
                {"period": day.isoformat(), "expected": str(expected), "actual": str(actual)},
            ],
            methodology_version=SPIKE_METHODOLOGY_VERSION,
        ))
    return candidates
```

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/test_analytics_anomaly_detection.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add detect_spikes anomaly detector"`

---

### Task 8: `detect_night_consumption`

**Files:**
- Modify: `backend/app/analytics/anomaly_detection.py`
- Test: `backend/tests/test_analytics_anomaly_detection.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_analytics_anomaly_detection.py (append)
from app.analytics.anomaly_detection import detect_night_consumption, night_hours_from_operating_hours


def _night_series(start: date, n_days: int, night_value_fn):
    readings = []
    for i in range(n_days):
        day = start + timedelta(days=i)
        readings.append(_pt(f"day{i}-noon", day, 12, "50"))  # daytime noise, never "night"
        readings.append(_pt(f"day{i}-night", day, 2, str(night_value_fn(i))))
    return readings


def test_night_hours_from_operating_hours_defaults_to_0_4_when_absent():
    assert night_hours_from_operating_hours(None) == frozenset({0, 1, 2, 3, 4})


def test_night_hours_from_operating_hours_uses_opens_closes_when_present():
    hours = night_hours_from_operating_hours({"opens_at": 8, "closes_at": 20})
    assert hours == frozenset(set(range(24)) - set(range(8, 20)))


def test_detect_night_consumption_flags_abnormal_night_usage():
    readings = _night_series(date(2026, 1, 1), 10, lambda i: 80 if i == 9 else 20)
    candidates = detect_night_consumption("site-1", "meter-1", readings)
    assert len(candidates) == 1
    assert candidates[0].anomaly_type == "night_consumption"
    assert candidates[0].period_start == date(2026, 1, 10)


def test_detect_night_consumption_ignores_daytime_readings_entirely():
    # Daytime spikes to 500 every day — never counted as "night consumption".
    readings = [_pt(f"d{i}", date(2026, 1, 1) + timedelta(days=i), 12, "500") for i in range(10)]
    assert detect_night_consumption("site-1", "meter-1", readings) == []
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/test_analytics_anomaly_detection.py -q`
Expected: FAIL with `ImportError: cannot import name 'detect_night_consumption'`

**Step 3: Write minimal implementation**
```python
# backend/app/analytics/anomaly_detection.py (append)
_NIGHT_THRESHOLD_PCT = Decimal("30")
NIGHT_CONSUMPTION_METHODOLOGY_VERSION = "night_consumption.v1"
_DEFAULT_NIGHT_HOURS = frozenset({0, 1, 2, 3, 4})


def night_hours_from_operating_hours(operating_hours: dict | None) -> frozenset:
    """"Noite" = fora do horario de operacao do site, quando `sites.operating_hours` informa
    `opens_at`/`closes_at` (horas inteiras, 0-23); cai explicitamente para 00h-04h quando o site
    nao tem horario de operacao cadastrado ainda — o mesmo tipo de fallback explicito (nunca um
    valor adivinhado silenciosamente) que `kpi.py::occupant_count_from_profile` ja usa para
    `occupancy_profile` ausente."""
    if not operating_hours:
        return _DEFAULT_NIGHT_HOURS
    opens_at = operating_hours.get("opens_at")
    closes_at = operating_hours.get("closes_at")
    if not isinstance(opens_at, int) or not isinstance(closes_at, int):
        return _DEFAULT_NIGHT_HOURS
    return frozenset(h for h in range(24) if not (opens_at <= h < closes_at))


def detect_night_consumption(
    site_id: str, meter_id: str, readings: list[ReadingPoint],
    operating_hours: dict | None = None,
) -> list[AnomalyCandidate]:
    """M3-1 'consumo noturno fora de padrao': the exact same trailing-baseline rule as
    `detect_spikes`, restricted to readings whose hour falls inside the site's night window."""
    night_hours = night_hours_from_operating_hours(operating_hours)
    night_readings = [r for r in readings if r.ts.hour in night_hours]
    daily = _daily_totals(night_readings)
    ids_by_day = _ids_by_day(night_readings)
    days = sorted(daily)
    candidates: list[AnomalyCandidate] = []
    for i, day in enumerate(days):
        window = days[max(0, i - _BASELINE_WINDOW_DAYS):i]
        if len(window) < _BASELINE_WINDOW_DAYS:
            continue
        baseline_mean = sum((daily[d] for d in window), Decimal("0")) / len(window)
        if baseline_mean == 0:
            continue
        actual = daily[day]
        deviation_pct = _percent_deviation(baseline_mean, actual)
        if deviation_pct < _NIGHT_THRESHOLD_PCT:
            continue
        expected = baseline_mean.quantize(Decimal("0.001"))
        data_source_ids = [rid for d in window for rid in ids_by_day[d]] + ids_by_day[day]
        candidates.append(AnomalyCandidate(
            anomaly_type="night_consumption", site_id=site_id, meter_id=meter_id,
            period_start=day, period_end=day,
            expected_value=expected, actual_value=actual, deviation_pct=deviation_pct,
            deviation_kwh=(actual - baseline_mean).quantize(Decimal("0.001")),
            confidence=_scaled_confidence(deviation_pct, _NIGHT_THRESHOLD_PCT),
            notes=[f"consumo noturno = leituras com hora (UTC) em {sorted(night_hours)}; "
                   f"baseline = media dos {_BASELINE_WINDOW_DAYS} dias anteriores"],
            data_source_ids=data_source_ids,
            chart_points=[
                {"period": f"baseline ({window[0].isoformat()} a {window[-1].isoformat()})",
                 "expected": str(expected), "actual": str(expected)},
                {"period": day.isoformat(), "expected": str(expected), "actual": str(actual)},
            ],
            methodology_version=NIGHT_CONSUMPTION_METHODOLOGY_VERSION,
        ))
    return candidates
```

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/test_analytics_anomaly_detection.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add detect_night_consumption anomaly detector"`

---

### Task 9: `detect_drift`

**Files:**
- Modify: `backend/app/analytics/anomaly_detection.py`
- Test: `backend/tests/test_analytics_anomaly_detection.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_analytics_anomaly_detection.py (append)
from app.analytics.anomaly_detection import detect_drift


def test_detect_drift_flags_a_sustained_level_shift_across_a_whole_window():
    # 7 days at ~100, then 7 days at ~140 (40% sustained increase) — a level shift, not one spike.
    readings = _series(date(2026, 1, 1), 14, lambda i, d: 140 if i >= 7 else 100)
    candidates = detect_drift("site-1", "meter-1", readings)
    assert len(candidates) == 1
    c = candidates[0]
    assert c.anomaly_type == "drift"
    assert c.period_start == date(2026, 1, 8)
    assert c.period_end == date(2026, 1, 14)
    assert c.deviation_pct == Decimal("40.00")


def test_detect_drift_does_not_flag_a_single_anomalous_day_inside_a_stable_window():
    readings = _series(date(2026, 1, 1), 14, lambda i, d: 400 if i == 13 else 100)
    # A single-day spike moves the recent 7-day mean only modestly; well under the 20% threshold.
    assert detect_drift("site-1", "meter-1", readings) == []


def test_detect_drift_requires_two_full_windows_of_history():
    readings = _series(date(2026, 1, 1), 10, lambda i, d: 140 if i >= 7 else 100)
    assert detect_drift("site-1", "meter-1", readings) == []
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/test_analytics_anomaly_detection.py -q`
Expected: FAIL with `ImportError: cannot import name 'detect_drift'`

**Step 3: Write minimal implementation**
```python
# backend/app/analytics/anomaly_detection.py (append)
_DRIFT_WINDOW_DAYS = 7
_DRIFT_THRESHOLD_PCT = Decimal("20")
DRIFT_METHODOLOGY_VERSION = "drift.v1"


def detect_drift(site_id: str, meter_id: str, readings: list[ReadingPoint]) -> list[AnomalyCandidate]:
    """M3-1 'mudanca brusca': compares the mean of the most recent `_DRIFT_WINDOW_DAYS` days
    against the mean of the `_DRIFT_WINDOW_DAYS` days immediately before that — a *sustained*
    level shift across a whole window, not a single anomalous day (that is `detect_spikes`'s
    job). Requires at least 2x `_DRIFT_WINDOW_DAYS` of history; otherwise no opinion. Flags both
    directions (a sustained drop can itself signal a metering fault), unlike `detect_spikes`/
    `detect_night_consumption`, which only flag increases."""
    daily = _daily_totals(readings)
    ids_by_day = _ids_by_day(readings)
    days = sorted(daily)
    if len(days) < 2 * _DRIFT_WINDOW_DAYS:
        return []
    recent_days = days[-_DRIFT_WINDOW_DAYS:]
    baseline_days = days[-2 * _DRIFT_WINDOW_DAYS:-_DRIFT_WINDOW_DAYS]
    baseline_mean = sum((daily[d] for d in baseline_days), Decimal("0")) / len(baseline_days)
    if baseline_mean == 0:
        return []
    recent_mean = sum((daily[d] for d in recent_days), Decimal("0")) / len(recent_days)
    deviation_pct = _percent_deviation(baseline_mean, recent_mean)
    if abs(deviation_pct) < _DRIFT_THRESHOLD_PCT:
        return []
    expected = baseline_mean.quantize(Decimal("0.001"))
    actual = recent_mean.quantize(Decimal("0.001"))
    data_source_ids = [rid for d in baseline_days + recent_days for rid in ids_by_day[d]]
    return [AnomalyCandidate(
        anomaly_type="drift", site_id=site_id, meter_id=meter_id,
        period_start=recent_days[0], period_end=recent_days[-1],
        expected_value=expected, actual_value=actual, deviation_pct=deviation_pct,
        deviation_kwh=(recent_mean - baseline_mean).quantize(Decimal("0.001")),
        confidence=_scaled_confidence(deviation_pct, _DRIFT_THRESHOLD_PCT),
        notes=[f"baseline = media diaria dos {_DRIFT_WINDOW_DAYS} dias anteriores "
               f"({baseline_days[0].isoformat()} a {baseline_days[-1].isoformat()}); "
               f"periodo recente de mesmo tamanho de janela "
               f"({recent_days[0].isoformat()} a {recent_days[-1].isoformat()})"],
        data_source_ids=data_source_ids,
        chart_points=[
            {"period": f"baseline ({baseline_days[0].isoformat()} a {baseline_days[-1].isoformat()})",
             "expected": str(expected), "actual": str(expected)},
            {"period": f"recente ({recent_days[0].isoformat()} a {recent_days[-1].isoformat()})",
             "expected": str(expected), "actual": str(actual)},
        ],
        methodology_version=DRIFT_METHODOLOGY_VERSION,
    )]
```

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/test_analytics_anomaly_detection.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add detect_drift anomaly detector"`

---

### Task 10: `SiteConsumptionSummary` + `detect_cross_site_deviation`

**Files:**
- Modify: `backend/app/analytics/anomaly_detection.py`
- Test: `backend/tests/test_analytics_anomaly_detection.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_analytics_anomaly_detection.py (append)
from app.analytics.anomaly_detection import SiteConsumptionSummary, detect_cross_site_deviation


def _site(site_id, site_type, area_m2, total_kwh):
    return SiteConsumptionSummary(site_id=site_id, site_type=site_type,
                                   area_m2=Decimal(area_m2), total_consumption_kwh=Decimal(total_kwh),
                                   data_source_ids=[f"{site_id}-bill"])


def test_detect_cross_site_deviation_flags_a_site_far_above_its_peer_median():
    sites = [_site("s1", "store", "100", "500"), _site("s2", "store", "100", "100"),
             _site("s3", "store", "100", "110")]
    candidates = detect_cross_site_deviation(sites, date(2026, 1, 1), date(2026, 1, 31))
    assert len(candidates) == 1
    assert candidates[0].anomaly_type == "cross_site_deviation"
    assert candidates[0].site_id == "s1"
    assert candidates[0].deviation_kwh is None  # intensity metric, not a kWh amount — see ADR-0010


def test_detect_cross_site_deviation_never_compares_across_incompatible_site_types():
    sites = [_site("s1", "store", "100", "500"), _site("s2", "hospital", "100", "100"),
              _site("s3", "hospital", "100", "110")]
    # "s1" has no same-type peers at all (its only group member) — never compared to the hospitals.
    assert detect_cross_site_deviation(sites, date(2026, 1, 1), date(2026, 1, 31)) == []


def test_detect_cross_site_deviation_requires_at_least_two_peers():
    sites = [_site("s1", "store", "100", "500"), _site("s2", "store", "100", "100")]
    assert detect_cross_site_deviation(sites, date(2026, 1, 1), date(2026, 1, 31)) == []
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/test_analytics_anomaly_detection.py -q`
Expected: FAIL with `ImportError: cannot import name 'SiteConsumptionSummary'`

**Step 3: Write minimal implementation**
```python
# backend/app/analytics/anomaly_detection.py (append)
_CROSS_SITE_THRESHOLD_PCT = Decimal("40")
CROSS_SITE_DEVIATION_METHODOLOGY_VERSION = "cross_site_deviation.v1"


@dataclass
class SiteConsumptionSummary:
    site_id: str
    site_type: str
    area_m2: Decimal
    total_consumption_kwh: Decimal
    data_source_ids: list[str]


def _median(values: list[Decimal]) -> Decimal:
    ordered = sorted(values)
    n = len(ordered)
    mid = n // 2
    if n % 2 == 1:
        return ordered[mid]
    return (ordered[mid - 1] + ordered[mid]) / 2


def detect_cross_site_deviation(
    sites: list[SiteConsumptionSummary], period_start: date, period_end: date,
) -> list[AnomalyCandidate]:
    """M3-1 'desvio entre unidades comparaveis': compares each site's kWh/m2 against the median
    kWh/m2 of its *peers* — sites sharing the same `type`, excluding itself — matching M7-3's own
    rule ("nunca uma loja com um hospital sem normalizacao explicita"). Requires at least 2 peers
    of the same type; otherwise there is no meaningful baseline and the site is skipped, never
    compared against a single other site or itself. `deviation_kwh` is always `None` for this
    type: kWh/m2 is an intensity metric, not a kWh amount, so no dollar impact is estimated for
    it in this phase (see ADR-0010)."""
    by_type: dict[str, list[SiteConsumptionSummary]] = {}
    for s in sites:
        if s.area_m2 > 0:
            by_type.setdefault(s.site_type, []).append(s)

    candidates: list[AnomalyCandidate] = []
    for site_type, group in by_type.items():
        if len(group) < 3:
            continue
        for subject in group:
            peers = [s for s in group if s.site_id != subject.site_id]
            peer_intensities = [p.total_consumption_kwh / p.area_m2 for p in peers]
            peer_median = _median(peer_intensities)
            if peer_median == 0:
                continue
            subject_intensity = subject.total_consumption_kwh / subject.area_m2
            deviation_pct = _percent_deviation(peer_median, subject_intensity)
            if abs(deviation_pct) < _CROSS_SITE_THRESHOLD_PCT:
                continue
            expected = peer_median.quantize(Decimal("0.0001"))
            actual = subject_intensity.quantize(Decimal("0.0001"))
            data_source_ids = subject.data_source_ids + [i for p in peers for i in p.data_source_ids]
            candidates.append(AnomalyCandidate(
                anomaly_type="cross_site_deviation", site_id=subject.site_id, meter_id=None,
                period_start=period_start, period_end=period_end,
                expected_value=expected, actual_value=actual, deviation_pct=deviation_pct,
                deviation_kwh=None,
                confidence=_scaled_confidence(deviation_pct, _CROSS_SITE_THRESHOLD_PCT),
                notes=[f"mediana de {len(peers)} unidades do tipo {site_type!r} = {expected} "
                       f"kWh/m2 no periodo {period_start.isoformat()} a {period_end.isoformat()}"],
                data_source_ids=data_source_ids,
                chart_points=[
                    {"period": f"mediana de pares ({site_type})", "expected": str(expected),
                     "actual": str(expected)},
                    {"period": f"unidade {subject.site_id}", "expected": str(expected),
                     "actual": str(actual)},
                ],
                methodology_version=CROSS_SITE_DEVIATION_METHODOLOGY_VERSION,
            ))
    return candidates
```

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/test_analytics_anomaly_detection.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add detect_cross_site_deviation anomaly detector"`

---

### Task 11: Synthetic precision/recall regression suite for all four detectors

**Files:**
- Create: `backend/tests/test_anomaly_detection_precision_recall.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_anomaly_detection_precision_recall.py
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from app.analytics.anomaly_detection import (
    ReadingPoint, SiteConsumptionSummary, detect_spikes, detect_night_consumption, detect_drift,
    detect_cross_site_deviation,
)


def _pt(id_, day, hour, value):
    return ReadingPoint(id=id_, ts=datetime(day.year, day.month, day.day, hour,
                                             tzinfo=timezone.utc), value=Decimal(value))


def _precision_recall(flagged: set, labeled_positive: set) -> tuple[Decimal, Decimal]:
    true_positives = flagged & labeled_positive
    precision = (Decimal(len(true_positives)) / Decimal(len(flagged))) if flagged else Decimal("1")
    recall = Decimal(len(true_positives)) / Decimal(len(labeled_positive))
    return precision, recall


def test_detect_spikes_precision_and_recall_on_a_labeled_synthetic_month():
    labeled_positive = {date(2026, 1, 15)}
    readings = [
        _pt(f"r{i}", date(2026, 1, 1) + timedelta(days=i), 12,
            "250" if (date(2026, 1, 1) + timedelta(days=i)) in labeled_positive else "100")
        for i in range(20)
    ]
    flagged = {c.period_start for c in detect_spikes("s1", "m1", readings)}
    precision, recall = _precision_recall(flagged, labeled_positive)
    assert precision == Decimal("1"), f"false positives: {flagged - labeled_positive}"
    assert recall == Decimal("1"), f"missed: {labeled_positive - flagged}"


def test_detect_night_consumption_precision_and_recall_on_a_labeled_synthetic_month():
    labeled_positive = {date(2026, 1, 15)}
    readings = []
    for i in range(20):
        day = date(2026, 1, 1) + timedelta(days=i)
        readings.append(_pt(f"r{i}-day", day, 12, "50"))
        readings.append(_pt(f"r{i}-night", day, 2, "80" if day in labeled_positive else "20"))
    flagged = {c.period_start for c in detect_night_consumption("s1", "m1", readings)}
    precision, recall = _precision_recall(flagged, labeled_positive)
    assert precision == Decimal("1"), f"false positives: {flagged - labeled_positive}"
    assert recall == Decimal("1"), f"missed: {labeled_positive - flagged}"


def test_detect_drift_precision_and_recall_on_a_labeled_synthetic_level_shift():
    readings = [
        _pt(f"r{i}", date(2026, 1, 1) + timedelta(days=i), 12, "140" if i >= 7 else "100")
        for i in range(14)
    ]
    candidates = detect_drift("s1", "m1", readings)
    assert len(candidates) == 1
    assert candidates[0].period_start == date(2026, 1, 8)  # exactly the labeled shift start
    no_shift_readings = [
        _pt(f"r{i}", date(2026, 1, 1) + timedelta(days=i), 12, "100") for i in range(14)
    ]
    assert detect_drift("s1", "m1", no_shift_readings) == []  # zero false positives on flat data


def test_detect_cross_site_deviation_precision_and_recall_on_a_labeled_peer_group():
    sites = [
        SiteConsumptionSummary(site_id="outlier", site_type="store", area_m2=Decimal("100"),
                                total_consumption_kwh=Decimal("600"), data_source_ids=["b1"]),
        SiteConsumptionSummary(site_id="normal-1", site_type="store", area_m2=Decimal("100"),
                                total_consumption_kwh=Decimal("100"), data_source_ids=["b2"]),
        SiteConsumptionSummary(site_id="normal-2", site_type="store", area_m2=Decimal("100"),
                                total_consumption_kwh=Decimal("110"), data_source_ids=["b3"]),
    ]
    flagged = {c.site_id for c in detect_cross_site_deviation(sites, date(2026, 1, 1), date(2026, 1, 31))}
    assert flagged == {"outlier"}
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/test_anomaly_detection_precision_recall.py -q`
Expected: FAIL (module exists, but this file is new — run once to confirm collection works
before any detector change; if all four detector tasks above already pass, this file should
instead PASS immediately — in that case treat this task as the "document it" task and skip
straight to Step 4).

**Step 3: No implementation change** — this task exercises the four detectors built in Tasks
7–10 against larger labeled synthetic datasets; no production code changes here.

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/test_anomaly_detection_precision_recall.py -q`
Expected: PASS — precision = recall = 1.0 on every one of these four labeled synthetic sets.

**Step 5: Commit**
`git commit -m "test: add synthetic precision/recall regression suite for the four anomaly detectors"`

---

### Task 12: ADR-0009 — Anomaly detection engine (rule-based, sync execution)

**Files:**
- Create: `docs/decisions/ADR-0009-anomaly-detection-engine.md`

**Step 1-4:** N/A (documentation task).

**Step 5: Write the ADR**
```markdown
# ADR-0009: Anomaly detection is deterministic statistical rules, run by a sync job function

**Status:** Accepted
**Context:** `architecture.md` §7 lists "regras estatisticas + isolation forest" as the V1 Anomaly
Detection motor, and `backlog.md`'s M3-1 requires every detector to emit `confidence`,
`assumptions`, `data_source_ids`, and to be "testado contra casos sinteticos conhecidos
(precisao/recall minimamente aceitavel documentado)". No RQ worker has ever been wired in this
codebase (ADR-0007), and no tela among the 28 screens asks a user to "run detection now" — telas
13/14 only display already-detected anomalies.
**Decision:** Four detectors (`app/analytics/anomaly_detection.py`), each a pure, DB-free,
trailing-baseline-and-threshold rule over `meter_readings`:
- `detect_spikes` (`spike.v1`): a day's total exceeds the trailing 7-day mean by >=30%.
- `detect_night_consumption` (`night_consumption.v1`): same rule, restricted to night-hour
  readings (site's `operating_hours`, or 00h-04h UTC when absent).
- `detect_drift` (`drift.v1`): the most recent 7-day mean deviates from the prior 7-day mean by
  >=20%, in either direction — a sustained level shift, not a single anomalous day.
- `detect_cross_site_deviation` (`cross_site_deviation.v1`): a site's kWh/m2 deviates from the
  median of same-`type` peers by >=40% (requires >=2 peers; never crosses incompatible `type`s).

Each detector never flags a day/window without enough real history to compute a trailing
baseline — "no opinion" rather than a guessed baseline, the same discipline `period_series.py`
established in Fase 5. Confidence is a simple monotonic heuristic,
`min(0.99, deviation_pct/threshold_pct * 0.5)` — documented as a heuristic, not a calibrated
probability.

`app/jobs/anomaly_detection.py::run_anomaly_detection_for_organization` runs these four
detectors (plus severity/impact/explanation, ADR-0010/0011) against real `meter_readings` through
`tenant_scoped_session`, exactly mirroring ADR-0007's reasoning: no RQ worker exists yet, and the
cost profile of four in-process rule evaluations over one organization's recent readings is
comparable to Fase 3/4's synchronous CSV parsers. `scripts/run_anomaly_detection.py` is a thin
CLI wrapper, exactly mirroring `scripts/seed.py`.
**Why not isolation forest (or any ML) yet:** a model needs a labeled/validated training set this
phase does not have, adds a new runtime dependency (scikit-learn), and would make "why was this
flagged" materially harder to audit than a named threshold rule — a regression from this
codebase's "regra de determinismo" (architecture.md §1), for no proven detection-quality benefit
over the threshold rules above at this stage.
**Precision/recall:** `tests/test_anomaly_detection_precision_recall.py` proves precision =
recall = 1.0 for each detector on its own small, labeled synthetic dataset (a handful of known-
positive days/sites against known-negative ones). This is a deterministic regression safety net
for the exact rule as coded, not a statistically validated real-world accuracy claim — tuning the
thresholds against real customer data is an explicit future product decision, not a regression if
it changes these numbers.
**Consequences:** Every `anomalies` row's `methodology_version` pins the exact rule version that
produced it, so a future `spike.v2` (tighter thresholds, or eventually an ML model) can coexist
with historical `spike.v1` rows without silently reinterpreting them. No HTTP route triggers
detection; it is run as a job function/script, consistent with every other "motor" in this
codebase having no UI-triggered execution yet.
**Revisit when:** (a) enough real customer `meter_readings` history exists to validate or retune
these thresholds against actual false-positive/false-negative rates; (b) isolation forest (or
another model) is justified by a concrete detection-quality gap these rules demonstrably miss;
(c) an RQ worker exists for another reason, at which point this job function is wrapped in a task
instead of invoked by a CLI script, with no change to its own logic.
```

**Step 6: Commit**
`git commit -m "docs: add ADR-0009 for the anomaly detection engine and execution model"`

---

### Task 13: `anomaly_impact.py` — `rate_per_kwh_from_tariff` + `estimate_financial_impact`

**Files:**
- Create: `backend/app/analytics/anomaly_impact.py`
- Test: `backend/tests/test_analytics_anomaly_impact.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_analytics_anomaly_impact.py
from decimal import Decimal
from app.analytics.anomaly_impact import rate_per_kwh_from_tariff, estimate_financial_impact


def test_rate_per_kwh_from_tariff_sums_te_and_tusd():
    assert rate_per_kwh_from_tariff({"te": 0.75, "tusd": 0.35}) == Decimal("1.10")


def test_rate_per_kwh_from_tariff_is_none_when_rates_missing_or_incomplete():
    assert rate_per_kwh_from_tariff(None) is None
    assert rate_per_kwh_from_tariff({}) is None
    assert rate_per_kwh_from_tariff({"te": 0.75}) is None


def test_estimate_financial_impact_uses_the_given_rate_never_a_fixed_value():
    impact = estimate_financial_impact(Decimal("150.000"), {"te": 0.75, "tusd": 0.35})
    assert impact == Decimal("165.00")  # 150 * 1.10


def test_estimate_financial_impact_is_none_without_a_registered_tariff():
    assert estimate_financial_impact(Decimal("150.000"), None) is None


def test_estimate_financial_impact_uses_absolute_deviation():
    impact = estimate_financial_impact(Decimal("-150.000"), {"te": 0.75, "tusd": 0.35})
    assert impact == Decimal("165.00")
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/test_analytics_anomaly_impact.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.analytics.anomaly_impact'`

**Step 3: Write minimal implementation**
```python
# backend/app/analytics/anomaly_impact.py
from decimal import Decimal, ROUND_HALF_UP

# Formula documented in docs/decisions/ADR-0010-anomaly-severity-and-impact.md (M3-2's literal
# acceptance criterion: "usa tarifa vigente do site, nao um valor fixo").

_IMPACT_SCALE = Decimal("0.01")


def rate_per_kwh_from_tariff(rates: dict | None) -> Decimal | None:
    """Current R$/kWh from a `tariffs.rates` jsonb payload (`te` + `tusd`, per this codebase's
    own seed example in `test_tariffs_route.py`). Returns None — never 0, never a hardcoded
    default — when the tariff has no rates recorded yet or is missing either component, per
    M3-2's 'nunca um valor fixo' rule: an anomaly's financial impact must come from this site's
    actual registered tariff or be explicitly unavailable, never a guessed number."""
    if not rates:
        return None
    te = rates.get("te")
    tusd = rates.get("tusd")
    if te is None or tusd is None:
        return None
    return Decimal(str(te)) + Decimal(str(tusd))


def estimate_financial_impact(deviation_kwh: Decimal, rates: dict | None) -> Decimal | None:
    """M3-2: `estimated_impact_amount` = |deviation_kwh| x the current R$/kWh rate derived from
    this site's own `utility_account`'s tariff effective at detection time — the caller is
    responsible for passing the correct effective `tariffs.rates` row looked up by date; this
    function never looks up a tariff itself (DB-free, pure, and therefore trivially recalculable/
    auditable, per M3-2's 'impacto recalculavel e auditavel linha a linha'). Returns None when no
    rate is available, so the UI shows 'impacto nao pode ser estimado' instead of a fabricated
    R$ 0,00."""
    rate = rate_per_kwh_from_tariff(rates)
    if rate is None:
        return None
    return (abs(deviation_kwh) * rate).quantize(_IMPACT_SCALE, rounding=ROUND_HALF_UP)
```

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/test_analytics_anomaly_impact.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add anomaly financial impact estimation from the site's current tariff"`

---

### Task 14: `anomaly_severity.py` — `classify_severity`

**Files:**
- Create: `backend/app/analytics/anomaly_severity.py`
- Test: `backend/tests/test_analytics_anomaly_severity.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_analytics_anomaly_severity.py
from decimal import Decimal
from app.analytics.anomaly_severity import classify_severity


def test_classify_severity_thresholds():
    assert classify_severity(Decimal("5")) == "low"
    assert classify_severity(Decimal("10")) == "medium"
    assert classify_severity(Decimal("24.99")) == "medium"
    assert classify_severity(Decimal("25")) == "high"
    assert classify_severity(Decimal("49.99")) == "high"
    assert classify_severity(Decimal("50")) == "critical"
    assert classify_severity(Decimal("200")) == "critical"


def test_classify_severity_uses_the_absolute_value():
    assert classify_severity(Decimal("-60")) == "critical"
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/test_analytics_anomaly_severity.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.analytics.anomaly_severity'`

**Step 3: Write minimal implementation**
```python
# backend/app/analytics/anomaly_severity.py
from decimal import Decimal

# Thresholds documented in docs/decisions/ADR-0010-anomaly-severity-and-impact.md.

_SEVERITY_THRESHOLDS = (
    (Decimal("50"), "critical"),
    (Decimal("25"), "high"),
    (Decimal("10"), "medium"),
)


def classify_severity(deviation_pct: Decimal) -> str:
    """Deterministic severity classification from |deviation_pct| (M3-2): >=50% critical, >=25%
    high, >=10% medium, else low. Uses the absolute value so a large negative deviation (a sharp
    consumption *drop*, which can itself signal a metering fault) is classified on the same scale
    as a large positive one."""
    magnitude = abs(deviation_pct)
    for threshold, severity in _SEVERITY_THRESHOLDS:
        if magnitude >= threshold:
            return severity
    return "low"
```

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/test_analytics_anomaly_severity.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add deterministic anomaly severity classification"`

---

### Task 15: ADR-0010 — Severity thresholds + financial impact formula

**Files:**
- Create: `docs/decisions/ADR-0010-anomaly-severity-and-impact.md`

**Step 1-4:** N/A (documentation task).

**Step 5: Write the ADR**
```markdown
# ADR-0010: Anomaly severity thresholds and financial impact formula

**Status:** Accepted
**Context:** M3-2 requires a deterministic severity classification and a financial impact
estimate that "usa tarifa vigente do site, nao um valor fixo," recalculable and auditable line by
line.
**Decision:** `classify_severity(deviation_pct)` (`app/analytics/anomaly_severity.py`): `low`
(<10%), `medium` (10-24.99%), `high` (25-49.99%), `critical` (>=50%), using `|deviation_pct|` so a
large drop classifies the same as a large increase.
`estimate_financial_impact(deviation_kwh, rates)` (`app/analytics/anomaly_impact.py`):
`|deviation_kwh| x (rates["te"] + rates["tusd"])`, where `rates` is the exact `tariffs.rates`
jsonb row effective for this site's `utility_account` at detection time (never a constant in
code). Returns `None` — never `R$ 0,00` — when no tariff is registered yet, so the UI can show
"impacto nao pode ser estimado" honestly.
`cross_site_deviation` never produces a financial impact in this phase: its `deviation_kwh` is
always `None` because kWh/m2 is an intensity metric, not a kWh amount, and converting it back into
a comparable kWh deviation (e.g. via the subject site's own `area_m2`) is a judgment call left for
a future phase rather than guessed here.
**Why these specific thresholds:** round, memorable, order-of-magnitude boundaries (10/25/50%),
matching the same "simple, documented, revisable" spirit as `kpi.py`'s ADR-0008 formulas — not a
statistically fitted cutoff. Revisable without a migration (it is a pure function, not a stored
threshold), so retuning against real customer feedback is a code change with a new
`methodology_version`, not a schema change.
**Consequences:** Every anomaly's `estimated_impact_amount` can be recomputed from
`assumptions["actual_value"]`/`["expected_value"]` and the historical tariff row alone — no
hidden state. A site with no `tariffs` row yet (or a `utility_account` not yet linked to one)
always shows "nao pode ser estimado," never a silently wrong number.
**Revisit when:** severity thresholds need per-industry tuning (e.g. a hospital's acceptable
night-consumption deviation differs from a store's), or `cross_site_deviation` needs its own
financial-impact formula (e.g. normalized back to kWh via the subject's own `area_m2` and its own
tariff) once a real use case asks for it.
```

**Step 6: Commit**
`git commit -m "docs: add ADR-0010 for anomaly severity thresholds and impact formula"`

---

### Task 16: `anomaly_explanation.py` — `explain_anomaly`

**Files:**
- Create: `backend/app/analytics/anomaly_explanation.py`
- Test: `backend/tests/test_analytics_anomaly_explanation.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_analytics_anomaly_explanation.py
from datetime import date
from decimal import Decimal
from app.analytics.anomaly_explanation import explain_anomaly


def test_explain_anomaly_spike_with_impact():
    text = explain_anomaly("spike", "high", date(2026, 1, 10), date(2026, 1, 10),
                            Decimal("150.00"), Decimal("165.00"))
    assert "Pico de consumo" in text
    assert "2026-01-10" in text
    assert "150.00% acima" in text
    assert "severidade high" in text
    assert "R$ 165.00" in text


def test_explain_anomaly_without_impact_says_so_explicitly():
    text = explain_anomaly("night_consumption", "medium", date(2026, 1, 10), date(2026, 1, 10),
                            Decimal("40.00"), None)
    assert "nao pode ser estimado" in text or "não pôde ser estimado" in text


def test_explain_anomaly_renders_a_date_range_for_multi_day_periods():
    text = explain_anomaly("drift", "critical", date(2026, 1, 8), date(2026, 1, 14),
                            Decimal("-40.00"), None)
    assert "2026-01-08 a 2026-01-14" in text
    assert "40.00% abaixo" in text  # negative deviation renders as "abaixo"


def test_explain_anomaly_covers_every_anomaly_type():
    for anomaly_type in ("spike", "night_consumption", "drift", "cross_site_deviation"):
        text = explain_anomaly(anomaly_type, "low", date(2026, 1, 1), date(2026, 1, 1),
                                Decimal("12.00"), None)
        assert anomaly_type not in text  # the raw type code never leaks into the sentence
        assert len(text) > 0
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/test_analytics_anomaly_explanation.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.analytics.anomaly_explanation'`

**Step 3: Write minimal implementation**
```python
# backend/app/analytics/anomaly_explanation.py
from datetime import date
from decimal import Decimal

# M3-4: deterministic, template-only explanation from already-calculated fields — never a
# free-form LLM output (architecture.md section 7). See ADR-0011: a real LLM "fluency layer" is
# explicitly unimplemented in this phase, not merely disabled behind a flag.

_TYPE_LABELS = {
    "spike": "Pico de consumo",
    "night_consumption": "Consumo noturno fora do padrao",
    "drift": "Mudanca brusca e sustentada de consumo",
    "cross_site_deviation": "Desvio de consumo entre unidades comparaveis",
}


def explain_anomaly(
    anomaly_type: str, severity: str, period_start: date, period_end: date,
    deviation_pct: Decimal, estimated_impact_amount: Decimal | None,
) -> str:
    """Builds the deterministic sentence from fields the detection/severity/impact pipeline has
    already computed — nothing here derives a new number, it only formats existing ones. The
    period is always rendered as the explicit `period_start`/`period_end` range so the sentence
    stays auditable against the stored row without re-deriving anything."""
    label = _TYPE_LABELS.get(anomaly_type, anomaly_type)
    direction = "acima" if deviation_pct >= 0 else "abaixo"
    period = (
        period_start.isoformat() if period_start == period_end
        else f"{period_start.isoformat()} a {period_end.isoformat()}"
    )
    sentence = (
        f"{label} identificado em {period}: {abs(deviation_pct)}% {direction} do padrao "
        f"esperado (severidade {severity})."
    )
    if estimated_impact_amount is not None:
        sentence += f" Impacto financeiro estimado: R$ {estimated_impact_amount}."
    else:
        sentence += (
            " Impacto financeiro não pôde ser estimado (nenhuma tarifa vigente cadastrada "
            "para este site)."
        )
    return sentence
```

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/test_analytics_anomaly_explanation.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add deterministic template-based anomaly explanation"`

---

### Task 17: ADR-0011 — Deterministic-only explanation; LLM layer unimplemented

**Files:**
- Create: `docs/decisions/ADR-0011-anomaly-explanation-deterministic-only.md`

**Step 1-4:** N/A (documentation task).

**Step 5: Write the ADR**
```markdown
# ADR-0011: Anomaly explanations are template-only in this phase; the LLM fluency layer is unimplemented

**Status:** Accepted
**Context:** `architecture.md` §7 allows an optional, feature-flagged LLM layer that rewrites an
explanation's *phrasing* without ever touching its numbers, and M3-4's acceptance criterion is
"desligar a flag nao altera nenhum numero exibido, so a formatacao da frase." This codebase has no
feature-flag infrastructure anywhere yet — that is M10-4 (Modulo 10, Fase 11).
**Decision:** `explain_anomaly` (Task 16) is the one and only code path that produces
`anomalies.explanation_text`, for every anomaly, always. No `anomaly_llm_explanation_enabled`
setting, no LLM client, no prompt template is added in this phase. M3-4's flag-toggle acceptance
criterion is satisfied vacuously and honestly: there is no flag to toggle, so there is no code path
by which toggling anything could change a displayed number — the invariant holds by the absence of
the feature, not by a guard inside a half-built one.
**Why not add a disabled flag now anyway:** a flag with no implementation behind it is dead code
that invites someone to wire it up incorrectly later without re-reading this ADR, and it would
need to live in `app/config.py` with no corresponding feature to configure — the YAGNI violation
this plan's own instructions explicitly warn against. Documenting the decision here, instead of
encoding a no-op flag, is the more honest and lower-risk choice.
**Consequences:** Every anomaly's explanation is 100% deterministic and auditable from its own
stored fields (`anomaly_type`, `severity`, `period_start`/`period_end`, the deviation inside
`assumptions`, `estimated_impact_amount`) — there is no code path anywhere in this phase that
calls an external LLM for anything anomaly-related.
**Revisit when:** M10-4's feature-flag infrastructure exists. At that point, add a flag (default
OFF) whose only effect is calling an LLM to *rephrase* `explain_anomaly`'s output string — never to
recompute or alter `severity`, `estimated_impact_amount`, `confidence`, or any other stored field
— and add the exact regression test M3-4 asks for ("desligar a flag nao altera nenhum numero").
```

**Step 6: Commit**
`git commit -m "docs: add ADR-0011 documenting the deterministic-only explanation decision"`

---

### Task 18: `anomaly_pipeline.py::finalize_anomaly_candidate`

**Files:**
- Create: `backend/app/analytics/anomaly_pipeline.py`
- Test: `backend/tests/test_analytics_anomaly_pipeline.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_analytics_anomaly_pipeline.py
from datetime import date
from decimal import Decimal
from app.analytics.anomaly_detection import AnomalyCandidate
from app.analytics.anomaly_pipeline import finalize_anomaly_candidate


def _candidate(deviation_pct, deviation_kwh):
    return AnomalyCandidate(
        anomaly_type="spike", site_id="site-1", meter_id="meter-1",
        period_start=date(2026, 1, 10), period_end=date(2026, 1, 10),
        expected_value=Decimal("100.000"), actual_value=Decimal("250.000"),
        deviation_pct=Decimal(deviation_pct), deviation_kwh=Decimal(deviation_kwh) if deviation_kwh else None,
        confidence=Decimal("0.75"), notes=["baseline note"],
        data_source_ids=["r1", "r2"],
        chart_points=[{"period": "baseline", "expected": "100.000", "actual": "100.000"}],
        methodology_version="spike.v1",
    )


def test_finalize_anomaly_candidate_attaches_severity_impact_and_explanation():
    candidate = _candidate("150.00", "150.000")
    record = finalize_anomaly_candidate(candidate, {"te": 0.75, "tusd": 0.35})

    assert record["site_id"] == "site-1"
    assert record["meter_id"] == "meter-1"
    assert record["anomaly_type"] == "spike"
    assert record["severity"] == "critical"
    assert record["estimated_impact_amount"] == Decimal("165.00")
    assert record["confidence"] == Decimal("0.75")
    assert record["methodology_version"] == "spike.v1"
    assert record["status"] == "open"
    assert "R$ 165.00" in record["explanation_text"]
    assert record["assumptions"]["notes"] == ["baseline note"]
    assert record["assumptions"]["expected_value"] == "100.000"
    assert record["assumptions"]["deviation_pct"] == "150.00"
    assert record["assumptions"]["chart_points"][0]["period"] == "baseline"
    assert record["data_source_ids"] == ["r1", "r2"]


def test_finalize_anomaly_candidate_has_no_impact_without_rates():
    record = finalize_anomaly_candidate(_candidate("150.00", "150.000"), None)
    assert record["estimated_impact_amount"] is None
    assert "não pôde ser estimado" in record["explanation_text"]


def test_finalize_anomaly_candidate_has_no_impact_when_deviation_kwh_is_none():
    # cross_site_deviation's own case: an intensity metric, not a kWh amount.
    record = finalize_anomaly_candidate(_candidate("150.00", None), {"te": 0.75, "tusd": 0.35})
    assert record["estimated_impact_amount"] is None
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/test_analytics_anomaly_pipeline.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.analytics.anomaly_pipeline'`

**Step 3: Write minimal implementation**
```python
# backend/app/analytics/anomaly_pipeline.py
from app.analytics.anomaly_detection import AnomalyCandidate
from app.analytics.anomaly_impact import estimate_financial_impact
from app.analytics.anomaly_severity import classify_severity
from app.analytics.anomaly_explanation import explain_anomaly


def finalize_anomaly_candidate(candidate: AnomalyCandidate, rates: dict | None) -> dict:
    """Capstone of the M3-1/M3-2/M3-4 pipeline: turns one pure `AnomalyCandidate` into a plain
    dict ready to be passed as `Anomaly(**record, organization_id=...)` (the DB-touching caller
    in `app/jobs/anomaly_detection.py` adds `organization_id` and converts id strings to
    `uuid.UUID`). Pure/DB-free: `rates` must already be the caller's own tariff lookup, never
    looked up here."""
    severity = classify_severity(candidate.deviation_pct)
    estimated_impact_amount = (
        estimate_financial_impact(candidate.deviation_kwh, rates)
        if candidate.deviation_kwh is not None else None
    )
    explanation_text = explain_anomaly(
        candidate.anomaly_type, severity, candidate.period_start, candidate.period_end,
        candidate.deviation_pct, estimated_impact_amount,
    )
    assumptions = {
        "notes": candidate.notes,
        "expected_value": str(candidate.expected_value),
        "actual_value": str(candidate.actual_value),
        "deviation_pct": str(candidate.deviation_pct),
        "chart_points": candidate.chart_points,
    }
    return {
        "site_id": candidate.site_id, "meter_id": candidate.meter_id,
        "anomaly_type": candidate.anomaly_type,
        "period_start": candidate.period_start, "period_end": candidate.period_end,
        "severity": severity, "estimated_impact_amount": estimated_impact_amount,
        "confidence": candidate.confidence, "methodology_version": candidate.methodology_version,
        "assumptions": assumptions, "data_source_ids": candidate.data_source_ids,
        "status": "open", "explanation_text": explanation_text,
    }
```

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/test_analytics_anomaly_pipeline.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add finalize_anomaly_candidate pipeline wiring detection+severity+impact+explanation"`

---

# Part C — Job function, CLI wrapper, and backend routes

### Task 19: `app/jobs/anomaly_detection.py::run_anomaly_detection_for_organization`

**Files:**
- Create: `backend/app/jobs/anomaly_detection.py`
- Test: `backend/tests/integration/test_run_anomaly_detection_job.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_run_anomaly_detection_job.py
import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import pytest
from sqlalchemy import text
from app.db import tenant_scoped_session
from app.jobs.anomaly_detection import run_anomaly_detection_for_organization


async def _setup_site_with_spike(org_id: str) -> str:
    async for session in tenant_scoped_session(org_id):
        site_id = (await session.execute(text(
            "INSERT INTO sites (organization_id, name, area_m2, type) VALUES "
            "(:o, 'Spike Site', 100, 'store') RETURNING id"), {"o": org_id})).scalar()
        meter_id = (await session.execute(text(
            "INSERT INTO meters (organization_id, site_id, serial_number) VALUES "
            "(:o, :s, 'MTR-1') RETURNING id"), {"o": org_id, "s": site_id})).scalar()
        today = date.today()
        for i in range(10):
            day = today - timedelta(days=9 - i)
            value = 250 if i == 9 else 100
            await session.execute(text(
                "INSERT INTO meter_readings (organization_id, meter_id, ts, value) VALUES "
                "(:o, :m, :ts, :v)"),
                {"o": org_id, "m": meter_id,
                 "ts": datetime(day.year, day.month, day.day, 12, tzinfo=timezone.utc), "v": value})
        await session.commit()
    return site_id


@pytest.mark.asyncio
async def test_job_persists_a_spike_anomaly_for_a_fresh_organization():
    org_id = None
    async for session in tenant_scoped_session(None):
        org_id = str((await session.execute(text(
            f"INSERT INTO organizations (name) VALUES ('Anomaly Job Org {uuid.uuid4()}') "
            "RETURNING id"))).scalar())
        await session.commit()
    site_id = str(await _setup_site_with_spike(org_id))

    created = await run_anomaly_detection_for_organization(org_id)
    assert created >= 1

    async for session in tenant_scoped_session(org_id):
        rows = (await session.execute(text(
            "SELECT anomaly_type, severity, status, site_id FROM anomalies WHERE site_id = :s"),
            {"s": site_id})).all()
    assert any(r.anomaly_type == "spike" for r in rows)
    assert all(str(r.site_id) == site_id for r in rows)


@pytest.mark.asyncio
async def test_job_is_idempotent_and_never_duplicates_an_open_anomaly():
    org_id = None
    async for session in tenant_scoped_session(None):
        org_id = str((await session.execute(text(
            f"INSERT INTO organizations (name) VALUES ('Anomaly Job Idem Org {uuid.uuid4()}') "
            "RETURNING id"))).scalar())
        await session.commit()
    await _setup_site_with_spike(org_id)

    first_run = await run_anomaly_detection_for_organization(org_id)
    second_run = await run_anomaly_detection_for_organization(org_id)
    assert first_run >= 1
    assert second_run == 0  # same open anomaly already exists for the same site/type/period
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_run_anomaly_detection_job.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.jobs.anomaly_detection'`

**Step 3: Write minimal implementation**
```python
# backend/app/jobs/anomaly_detection.py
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
```

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/integration/test_run_anomaly_detection_job.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add run_anomaly_detection_for_organization job function"`

---

### Task 20: `scripts/run_anomaly_detection.py` CLI wrapper

**Files:**
- Create: `backend/scripts/run_anomaly_detection.py`

**Step 1-4:** No new logic to unit-test here — `run_anomaly_detection_for_organization` (Task 19)
already has full integration-test coverage; this is a thin CLI wrapper with zero branching of its
own, exactly mirroring `scripts/seed.py`'s relationship to `app/seed.py::seed_all`. Verified by
manual run instead of a dedicated test file (same as `scripts/seed.py`, which also has none).

**Step 5: Write the script**
```python
# backend/scripts/run_anomaly_detection.py
import argparse
import asyncio
from sqlalchemy import select
from app.db import AsyncSessionLocal
from app.jobs.anomaly_detection import run_anomaly_detection_for_organization
from app.models.organization import Organization


async def main(organization_id: str | None) -> None:
    if organization_id is not None:
        org_ids = [organization_id]
    else:
        async with AsyncSessionLocal() as session:
            org_ids = [str(o.id) for o in (await session.execute(select(Organization))).scalars().all()]

    total = 0
    for org_id in org_ids:
        total += await run_anomaly_detection_for_organization(org_id)
    print(f"Anomaly detection complete: {total} new anomalies created across {len(org_ids)} organization(s).")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run the M3-1 anomaly detection engine.")
    parser.add_argument("--organization-id", default=None,
                         help="Run for a single organization; omit to run for every organization.")
    args = parser.parse_args()
    asyncio.run(main(args.organization_id))
```

**Manual verification:**
```bash
cd backend
VOLTAI_DATABASE_URL=postgresql+asyncpg://voltai:voltai@localhost:5432/voltai python scripts/seed.py
VOLTAI_DATABASE_URL=postgresql+asyncpg://voltai:voltai@localhost:5432/voltai python scripts/run_anomaly_detection.py
```
Expected: prints `Anomaly detection complete: 0 new anomalies created across 1 organization(s).`
for a freshly seeded demo org with no meter readings yet — zero anomalies, no crash, no error
(the empty-data case is a normal, expected outcome, not a failure).

**Step 6: Commit**
`git commit -m "feat: add scripts/run_anomaly_detection.py CLI wrapper"`

---

### Task 21: `GET /anomalies` — happy path + router wiring

**Files:**
- Create: `backend/app/api/routes_anomalies.py`
- Modify: `backend/app/main.py`
- Test: `backend/tests/integration/test_anomalies_list_route.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_anomalies_list_route.py
import uuid
import pytest
from httpx import ASGITransport, AsyncClient
from fakeredis.aioredis import FakeRedis
from sqlalchemy import select, text
from app.main import app
from app.auth import dependencies
from app.auth.session import SessionStore
from app.auth.cookies import sign_session_id, COOKIE_NAME
from app.db import AsyncSessionLocal, tenant_scoped_session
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


async def _insert_anomaly(org_id: str, **overrides) -> str:
    defaults = {
        "period_start": "2026-01-10", "period_end": "2026-01-10", "anomaly_type": "spike",
        "severity": "high", "confidence": 0.8, "methodology_version": "spike.v1",
        "explanation_text": "teste",
    }
    defaults.update(overrides)
    async for session in tenant_scoped_session(org_id):
        site_id = (await session.execute(text(
            "INSERT INTO sites (organization_id, name, area_m2) VALUES (:o, 'List Site', 100) "
            "RETURNING id"), {"o": org_id})).scalar()
        anomaly_id = (await session.execute(text(
            "INSERT INTO anomalies (organization_id, site_id, period_start, period_end, "
            "anomaly_type, severity, confidence, methodology_version, explanation_text) "
            "VALUES (:o, :s, :period_start, :period_end, :anomaly_type, :severity, :confidence, "
            ":methodology_version, :explanation_text) RETURNING id"),
            {"o": org_id, "s": site_id, **defaults})).scalar()
        await session.commit()
    return str(anomaly_id)


@pytest.mark.asyncio
async def test_list_anomalies_returns_a_just_inserted_anomaly(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    anomaly_id = await _insert_anomaly(org_id)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/anomalies", cookies={COOKIE_NAME: cookie})

    assert resp.status_code == 200
    body = resp.json()
    assert body["is_empty"] is False
    ids = {a["id"] for a in body["anomalies"]}
    assert anomaly_id in ids  # scoped to this specific inserted row, not an org-wide count
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_anomalies_list_route.py -q`
Expected: FAIL with `404 Not Found` (route doesn't exist yet).

**Step 3: Write minimal implementation**
```python
# backend/app/api/routes_anomalies.py
import uuid
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.auth.dependencies import require_permission
from app.db import get_db_for_session
from app.models.anomaly import Anomaly

router = APIRouter(tags=["anomalies"])


def _anomaly_to_dict(a: Anomaly) -> dict:
    return {
        "id": str(a.id), "organization_id": str(a.organization_id), "site_id": str(a.site_id),
        "meter_id": str(a.meter_id) if a.meter_id else None,
        "detected_at": a.detected_at.isoformat(),
        "period_start": a.period_start.isoformat(), "period_end": a.period_end.isoformat(),
        "anomaly_type": a.anomaly_type, "severity": a.severity,
        "estimated_impact_amount": (
            str(a.estimated_impact_amount) if a.estimated_impact_amount is not None else None
        ),
        "confidence": str(a.confidence), "methodology_version": a.methodology_version,
        "assumptions": a.assumptions, "data_source_ids": [str(x) for x in a.data_source_ids],
        "status": a.status, "explanation_text": a.explanation_text,
    }


@router.get("/anomalies")
async def list_anomalies(
    severity: str | None = None, site_id: uuid.UUID | None = None, status: str | None = None,
    session: dict = Depends(require_permission("anomalies.read")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    query = select(Anomaly).where(Anomaly.organization_id == organization_id)
    if severity is not None:
        query = query.where(Anomaly.severity == severity)
    if site_id is not None:
        query = query.where(Anomaly.site_id == site_id)
    if status is not None:
        query = query.where(Anomaly.status == status)
    rows = (await db.execute(query.order_by(Anomaly.detected_at.desc()))).scalars().all()
    if not rows:
        return {"is_empty": True, "anomalies": []}
    return {"is_empty": False, "anomalies": [_anomaly_to_dict(a) for a in rows]}
```
```python
# backend/app/main.py (modify)
from app.api.routes_anomalies import router as anomalies_router
# ... (inside create_app, alongside the other application.include_router(...) calls)
application.include_router(anomalies_router)
```

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/integration/test_anomalies_list_route.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add GET /anomalies list route"`

---

### Task 22: `GET /anomalies` — filters (severity/site_id/status)

**Files:**
- Test: `backend/tests/integration/test_anomalies_list_route.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_anomalies_list_route.py (append)
@pytest.mark.asyncio
async def test_list_anomalies_filters_by_severity_site_and_status(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    high_id = await _insert_anomaly(org_id, severity="high")
    low_id = await _insert_anomaly(org_id, severity="low")
    resolved_id = await _insert_anomaly(org_id, severity="high", status="resolved")

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        by_severity = await client.get("/anomalies?severity=high", cookies={COOKIE_NAME: cookie})
        by_status = await client.get("/anomalies?status=resolved", cookies={COOKIE_NAME: cookie})

    severity_ids = {a["id"] for a in by_severity.json()["anomalies"]}
    assert high_id in severity_ids and resolved_id in severity_ids and low_id not in severity_ids

    status_ids = {a["id"] for a in by_status.json()["anomalies"]}
    assert resolved_id in status_ids and high_id not in status_ids and low_id not in status_ids
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_anomalies_list_route.py -q`
Expected: FAIL only if the `_insert_anomaly` helper's `status` override isn't yet accepted by the
raw-SQL insert — check: the helper already builds its INSERT from `defaults`/`overrides`, but the
literal INSERT statement in Task 21 doesn't include a `status` column. Add it:
```python
# backend/tests/integration/test_anomalies_list_route.py (fix _insert_anomaly's INSERT)
        anomaly_id = (await session.execute(text(
            "INSERT INTO anomalies (organization_id, site_id, period_start, period_end, "
            "anomaly_type, severity, confidence, methodology_version, explanation_text, status) "
            "VALUES (:o, :s, :period_start, :period_end, :anomaly_type, :severity, :confidence, "
            ":methodology_version, :explanation_text, :status) RETURNING id"),
            {"o": org_id, "s": site_id, "status": defaults.get("status", "open"), **defaults})).scalar()
```
(`defaults` needs a `"status": overrides.get("status", "open")` default too — add it next to the
other keys in `defaults = {...}`.)
Re-run: `cd backend && pytest tests/integration/test_anomalies_list_route.py -q`
Expected: FAIL — filters aren't implemented in the route yet (query params are silently
ignored... actually they ARE already implemented in Task 21's route; if this still fails, the bug
is in the test helper above, not the route — fix the helper, then this test should pass without
any route change).

**Step 3: No further production code change** — Task 21's route already implements all three
filters; this task only proves it with multi-row, multi-filter assertions.

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/integration/test_anomalies_list_route.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "test: cover GET /anomalies severity/site_id/status filters"`

---

### Task 23: `GET /anomalies` — empty-state (fresh organization)

**Files:**
- Test: `backend/tests/integration/test_anomalies_list_route.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_anomalies_list_route.py (append)
from app.models.organization import Organization
from app.models.role import Role
from app.models.permission import Permission
from app.models.role_permission import RolePermission


@pytest.mark.asyncio
async def test_list_anomalies_is_empty_for_a_fresh_organization_with_zero_anomalies(monkeypatch):
    # Deliberately NOT the shared demo org (see this plan's "Conventions note") — an is_empty
    # assertion must never depend on no other test having touched the shared org first.
    suffix = uuid.uuid4()
    async with AsyncSessionLocal() as session:
        org = Organization(name=f"Anomalies Empty Org {suffix}")
        session.add(org)
        await session.flush()
        role = Role(organization_id=org.id, name="anomalies_empty_role", is_system_role=False)
        session.add(role)
        await session.flush()
        anomalies_read = (await session.execute(
            select(Permission).where(Permission.code == "anomalies.read"))).scalar_one()
        session.add(RolePermission(role_id=role.id, permission_id=anomalies_read.id))
        user = User(email=f"anomalies-empty-{suffix}@test.local")
        session.add(user)
        await session.flush()
        session.add(Membership(organization_id=org.id, user_id=user.id, role_id=role.id,
                                status="active"))
        await session.commit()
        org_id, user_id = str(org.id), str(user.id)

    fake = FakeRedis()
    monkeypatch.setattr(dependencies, "get_redis", lambda: fake)
    store = SessionStore(fake)
    session_id = await store.create({"user_id": user_id, "organization_id": org_id})
    cookie = sign_session_id(session_id)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/anomalies", cookies={COOKIE_NAME: cookie})

    assert resp.json() == {"is_empty": True, "anomalies": []}
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_anomalies_list_route.py -q`
Expected: this should already PASS, since Task 21's route already returns the empty-state shape —
run it once to confirm; if it fails, the bug is in fixture setup (e.g. a missing permission seed),
not in the route.

**Step 3: No production code change** — confirms the existing empty-state branch with a properly
isolated fresh org, per this plan's conventions note.

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/integration/test_anomalies_list_route.py -q`
Expected: PASS (all tests in this file)

**Step 5: Commit**
`git commit -m "test: cover GET /anomalies empty-state with a freshly-created organization"`

---

### Task 24: `GET /anomalies/{anomaly_id}` — detail route

**Files:**
- Modify: `backend/app/api/routes_anomalies.py`
- Test: `backend/tests/integration/test_anomalies_detail_route.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_anomalies_detail_route.py
import uuid
import pytest
from httpx import ASGITransport, AsyncClient
from app.main import app
from app.auth.cookies import COOKIE_NAME
from tests.integration.test_anomalies_list_route import _admin_cookie, _insert_anomaly


@pytest.mark.asyncio
async def test_get_anomaly_detail_returns_full_payload(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    anomaly_id = await _insert_anomaly(org_id)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get(f"/anomalies/{anomaly_id}", cookies={COOKIE_NAME: cookie})

    assert resp.status_code == 200
    body = resp.json()
    assert body["id"] == anomaly_id
    assert body["anomaly_type"] == "spike"
    assert body["status"] == "open"
    assert "confidence" in body and "assumptions" in body and "data_source_ids" in body


@pytest.mark.asyncio
async def test_get_anomaly_detail_404s_for_an_unknown_id_in_the_same_org(monkeypatch):
    cookie, _ = await _admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get(f"/anomalies/{uuid.uuid4()}", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 404
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_anomalies_detail_route.py -q`
Expected: FAIL with `404 Not Found` on the first test (route doesn't exist) — note this means
both tests currently "pass" the same way for different reasons; the first assertion
(`resp.status_code == 200`) is what actually fails and proves the route is missing.

**Step 3: Write minimal implementation**
```python
# backend/app/api/routes_anomalies.py (append)
@router.get("/anomalies/{anomaly_id}")
async def get_anomaly(
    anomaly_id: uuid.UUID,
    session: dict = Depends(require_permission("anomalies.read")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    anomaly = (await db.execute(
        select(Anomaly).where(Anomaly.id == anomaly_id, Anomaly.organization_id == organization_id)
    )).scalar_one_or_none()
    if anomaly is None:
        raise HTTPException(status_code=404, detail="anomaly not found")
    return _anomaly_to_dict(anomaly)
```

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/integration/test_anomalies_detail_route.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add GET /anomalies/{id} detail route"`

---

### Task 25: `POST /anomalies/{anomaly_id}/investigate`

**Files:**
- Modify: `backend/app/api/routes_anomalies.py`
- Test: `backend/tests/integration/test_anomalies_investigate_route.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_anomalies_investigate_route.py
import pytest
from httpx import ASGITransport, AsyncClient
from app.main import app
from app.auth.cookies import COOKIE_NAME
from tests.integration.test_anomalies_list_route import _admin_cookie, _insert_anomaly


@pytest.mark.asyncio
async def test_investigate_transitions_open_to_investigating(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    anomaly_id = await _insert_anomaly(org_id)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(f"/anomalies/{anomaly_id}/investigate", cookies={COOKIE_NAME: cookie})

    assert resp.status_code == 200
    assert resp.json()["status"] == "investigating"


@pytest.mark.asyncio
async def test_investigate_rejects_an_already_resolved_anomaly(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    anomaly_id = await _insert_anomaly(org_id, status="resolved")

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(f"/anomalies/{anomaly_id}/investigate", cookies={COOKIE_NAME: cookie})

    assert resp.status_code == 409
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_anomalies_investigate_route.py -q`
Expected: FAIL with `404 Not Found` (route doesn't exist yet).

**Step 3: Write minimal implementation**
```python
# backend/app/api/routes_anomalies.py (append)
@router.post("/anomalies/{anomaly_id}/investigate")
async def investigate_anomaly(
    anomaly_id: uuid.UUID,
    session: dict = Depends(require_permission("anomalies.resolve")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    anomaly = (await db.execute(
        select(Anomaly).where(Anomaly.id == anomaly_id, Anomaly.organization_id == organization_id)
    )).scalar_one_or_none()
    if anomaly is None:
        raise HTTPException(status_code=404, detail="anomaly not found")
    if anomaly.status not in ("open", "investigating"):
        raise HTTPException(status_code=409,
                             detail=f"cannot investigate an anomaly in status {anomaly.status!r}")
    anomaly.status = "investigating"
    await db.commit()
    return _anomaly_to_dict(anomaly)
```

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/integration/test_anomalies_investigate_route.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add POST /anomalies/{id}/investigate route"`

---

### Task 26: `POST /anomalies/{anomaly_id}/resolve` — requires a cause note, auditable

**Files:**
- Modify: `backend/app/api/routes_anomalies.py`
- Test: `backend/tests/integration/test_anomalies_resolve_route.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_anomalies_resolve_route.py
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from app.main import app
from app.auth.cookies import COOKIE_NAME
from app.db import AsyncSessionLocal
from app.models.audit_log import AuditLog
from tests.integration.test_anomalies_list_route import _admin_cookie, _insert_anomaly


@pytest.mark.asyncio
async def test_resolve_requires_a_non_blank_cause_note(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    anomaly_id = await _insert_anomaly(org_id)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        missing = await client.post(f"/anomalies/{anomaly_id}/resolve", json={},
                                     cookies={COOKIE_NAME: cookie})
        blank = await client.post(f"/anomalies/{anomaly_id}/resolve", json={"cause_note": "   "},
                                   cookies={COOKIE_NAME: cookie})

    assert missing.status_code == 422
    assert blank.status_code == 422


@pytest.mark.asyncio
async def test_resolve_with_a_cause_note_succeeds_and_is_audited(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    anomaly_id = await _insert_anomaly(org_id)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(f"/anomalies/{anomaly_id}/resolve",
                                  json={"cause_note": "Reparo de vazamento de ar comprimido confirmado."},
                                  cookies={COOKIE_NAME: cookie})

    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "resolved"
    assert body["assumptions"]["resolution_note"] == "Reparo de vazamento de ar comprimido confirmado."
    assert "resolved_by_user_id" in body["assumptions"]
    assert "resolved_at" in body["assumptions"]

    async with AsyncSessionLocal() as session:
        audit_rows = (await session.execute(
            select(AuditLog).where(AuditLog.entity_type == "anomalies", AuditLog.action == "update")
        )).scalars().all()
    matching = [r for r in audit_rows if str(r.entity_id) == anomaly_id]
    assert matching, "resolving an anomaly must leave an audit_logs row (M3-3's 'auditavel')"
    assert matching[0].after["assumptions"]["resolution_note"] == (
        "Reparo de vazamento de ar comprimido confirmado."
    )


@pytest.mark.asyncio
async def test_resolve_rejects_an_already_resolved_anomaly(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    anomaly_id = await _insert_anomaly(org_id, status="resolved")

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(f"/anomalies/{anomaly_id}/resolve",
                                  json={"cause_note": "nota"}, cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 409
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_anomalies_resolve_route.py -q`
Expected: FAIL with `404 Not Found` (route doesn't exist yet).

**Step 3: Write minimal implementation**
```python
# backend/app/api/routes_anomalies.py (append)
import datetime
from datetime import timezone as dt_timezone
from pydantic import BaseModel, field_validator


class ResolveAnomalyRequest(BaseModel):
    cause_note: str

    @field_validator("cause_note")
    @classmethod
    def cause_note_must_not_be_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("cause_note must not be blank")
        return v


@router.post("/anomalies/{anomaly_id}/resolve")
async def resolve_anomaly(
    anomaly_id: uuid.UUID,
    payload: ResolveAnomalyRequest,
    session: dict = Depends(require_permission("anomalies.resolve")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    anomaly = (await db.execute(
        select(Anomaly).where(Anomaly.id == anomaly_id, Anomaly.organization_id == organization_id)
    )).scalar_one_or_none()
    if anomaly is None:
        raise HTTPException(status_code=404, detail="anomaly not found")
    if anomaly.status not in ("open", "investigating"):
        raise HTTPException(status_code=409,
                             detail=f"cannot resolve an anomaly in status {anomaly.status!r}")

    assumptions = dict(anomaly.assumptions or {})
    assumptions["resolution_note"] = payload.cause_note
    assumptions["resolved_by_user_id"] = session["user_id"]
    assumptions["resolved_at"] = datetime.datetime.now(dt_timezone.utc).isoformat()
    anomaly.assumptions = assumptions  # full reassignment: JSONB mutation is not tracked in-place
    anomaly.status = "resolved"
    await db.commit()
    return _anomaly_to_dict(anomaly)
```

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/integration/test_anomalies_resolve_route.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add POST /anomalies/{id}/resolve route requiring an auditable cause note"`

---

### Task 27: RLS-wiring regression test for `GET /anomalies`

**Files:**
- Test: `backend/tests/integration/test_anomalies_route_enforces_rls.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_anomalies_route_enforces_rls.py
import pytest
from httpx import ASGITransport, AsyncClient
from app.main import app
from app.auth.cookies import COOKIE_NAME
import app.db as db_module
from tests.integration.test_anomalies_list_route import _admin_cookie


@pytest.mark.asyncio
async def test_get_anomalies_uses_get_db_for_session_not_plain_get_db(monkeypatch):
    calls = {"tenant_scoped": 0, "plain": 0}
    original_tenant_scoped = db_module.get_db_for_session
    original_plain = db_module.get_db

    async def spy_tenant_scoped(*args, **kwargs):
        calls["tenant_scoped"] += 1
        async for s in original_tenant_scoped(*args, **kwargs):
            yield s

    async def spy_plain(*args, **kwargs):
        calls["plain"] += 1
        async for s in original_plain(*args, **kwargs):
            yield s

    monkeypatch.setattr(db_module, "get_db_for_session", spy_tenant_scoped)
    monkeypatch.setattr(db_module, "get_db", spy_plain)

    cookie, _ = await _admin_cookie(monkeypatch)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/anomalies", cookies={COOKIE_NAME: cookie})

    assert resp.status_code == 200
    assert calls["plain"] == 0, "GET /anomalies must never use the plain (non-RLS) get_db"
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_anomalies_route_enforces_rls.py -q`
Expected: this should already PASS, since every route in Task 21–26 already depends on
`get_db_for_session`. Run it once to confirm the regression guard is wired correctly; if it fails,
that is itself the bug this test exists to catch — fix the route, not the test.

**Step 3: No production code change** — this task only adds the regression guard.

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/integration/test_anomalies_route_enforces_rls.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "test: add RLS-wiring regression test for GET /anomalies"`

---

### Task 28: Cross-org isolation HTTP test (list/detail/investigate/resolve)

**Files:**
- Test: `backend/tests/integration/test_anomalies_route_cross_org_isolation.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_anomalies_route_cross_org_isolation.py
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
from app.models.organization import Organization
from app.models.role import Role
from app.models.permission import Permission
from app.models.role_permission import RolePermission
from app.models.user import User
from app.models.membership import Membership
from tests.integration.test_anomalies_list_route import _admin_cookie, _insert_anomaly


@pytest.mark.asyncio
async def test_org_b_cannot_read_or_act_on_org_a_anomaly(monkeypatch):
    cookie_a, org_a_id = await _admin_cookie(monkeypatch)
    anomaly_id = await _insert_anomaly(org_a_id)

    suffix = uuid.uuid4()
    async with AsyncSessionLocal() as session:
        org_b = Organization(name=f"Anomaly Iso Org B {suffix}")
        session.add(org_b)
        await session.flush()
        role_b = Role(organization_id=org_b.id, name="anomaly_role_b", is_system_role=False)
        session.add(role_b)
        await session.flush()
        for code in ("anomalies.read", "anomalies.resolve"):
            perm = (await session.execute(select(Permission).where(Permission.code == code))).scalar_one()
            session.add(RolePermission(role_id=role_b.id, permission_id=perm.id))
        user_b = User(email=f"anomaly-iso-b-{suffix}@test.local")
        session.add(user_b)
        await session.flush()
        session.add(Membership(organization_id=org_b.id, user_id=user_b.id, role_id=role_b.id,
                                status="active"))
        await session.commit()
        org_b_id, user_b_id = str(org_b.id), str(user_b.id)

    fake = FakeRedis()
    monkeypatch.setattr(dependencies, "get_redis", lambda: fake)
    store = SessionStore(fake)
    session_id_b = await store.create({"user_id": user_b_id, "organization_id": org_b_id})
    cookie_b = sign_session_id(session_id_b)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        list_resp = await client.get("/anomalies", cookies={COOKIE_NAME: cookie_b})
        detail_resp = await client.get(f"/anomalies/{anomaly_id}", cookies={COOKIE_NAME: cookie_b})
        investigate_resp = await client.post(f"/anomalies/{anomaly_id}/investigate",
                                              cookies={COOKIE_NAME: cookie_b})
        resolve_resp = await client.post(f"/anomalies/{anomaly_id}/resolve",
                                          json={"cause_note": "tentativa invalida"},
                                          cookies={COOKIE_NAME: cookie_b})

    assert list_resp.json() == {"is_empty": True, "anomalies": []}
    assert detail_resp.status_code == 404
    assert investigate_resp.status_code == 404
    assert resolve_resp.status_code == 404
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_anomalies_route_cross_org_isolation.py -q`
Expected: this should already PASS given Tasks 21–26's `organization_id`-scoped queries — run it
once to confirm; any failure here is a real cross-tenant leak, fix the route before proceeding.

**Step 3: No production code change** — this task only adds the cross-org regression guard.

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/integration/test_anomalies_route_cross_org_isolation.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "test: add cross-org isolation test for the anomalies routes"`

---

# Part D — Frontend (telas 13–14)

### Task 29: `frontend/lib/anomalies.ts` — API client

**Files:**
- Create: `frontend/lib/anomalies.ts`
- Test: `frontend/lib/anomalies.test.ts`

**Step 1: Write the failing test**
```typescript
// frontend/lib/anomalies.test.ts
import { describe, it, expect, vi, afterEach } from "vitest";
import * as api from "./api";
import { listAnomalies, getAnomaly, investigateAnomaly, resolveAnomaly } from "./anomalies";

afterEach(() => vi.restoreAllMocks());

describe("anomalies API client", () => {
  it("listAnomalies fetches with no query string when no filters are given", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ is_empty: true, anomalies: [] });
    await listAnomalies();
    expect(spy).toHaveBeenCalledWith("/anomalies");
  });

  it("listAnomalies appends only the filters that are provided", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ is_empty: true, anomalies: [] });
    await listAnomalies({ severity: "high", status: "open" });
    expect(spy).toHaveBeenCalledWith("/anomalies?severity=high&status=open");
  });

  it("getAnomaly fetches a single anomaly by id", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ id: "a1" });
    await getAnomaly("a1");
    expect(spy).toHaveBeenCalledWith("/anomalies/a1");
  });

  it("investigateAnomaly POSTs to the investigate sub-route", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ id: "a1", status: "investigating" });
    await investigateAnomaly("a1");
    expect(spy).toHaveBeenCalledWith("/anomalies/a1/investigate", { method: "POST" });
  });

  it("resolveAnomaly POSTs the cause note to the resolve sub-route", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ id: "a1", status: "resolved" });
    await resolveAnomaly("a1", "Vazamento reparado");
    expect(spy).toHaveBeenCalledWith("/anomalies/a1/resolve", {
      method: "POST", json: { cause_note: "Vazamento reparado" },
    });
  });
});
```

**Step 2: Run test to verify it fails**
Run: `cd frontend && npx vitest run lib/anomalies.test.ts`
Expected: FAIL with `Cannot find module './anomalies'`

**Step 3: Write minimal implementation**
```typescript
// frontend/lib/anomalies.ts
import { apiFetch } from "./api";

export interface AnomalyChartPoint {
  period: string;
  expected: string;
  actual: string;
}

export interface AnomalyAssumptions {
  notes: string[];
  expected_value: string;
  actual_value: string;
  deviation_pct: string;
  chart_points: AnomalyChartPoint[];
  resolution_note?: string;
  resolved_by_user_id?: string;
  resolved_at?: string;
}

export interface Anomaly {
  id: string;
  organization_id: string;
  site_id: string;
  meter_id: string | null;
  detected_at: string;
  period_start: string;
  period_end: string;
  anomaly_type: string;
  severity: string;
  estimated_impact_amount: string | null;
  confidence: string;
  methodology_version: string;
  assumptions: AnomalyAssumptions;
  data_source_ids: string[];
  status: string;
  explanation_text: string;
}

export interface AnomalyListResult {
  is_empty: boolean;
  anomalies: Anomaly[];
}

export interface AnomalyFilters {
  severity?: string;
  siteId?: string;
  status?: string;
}

export function listAnomalies(filters: AnomalyFilters = {}): Promise<AnomalyListResult> {
  const params = new URLSearchParams();
  if (filters.severity) params.set("severity", filters.severity);
  if (filters.siteId) params.set("site_id", filters.siteId);
  if (filters.status) params.set("status", filters.status);
  const qs = params.toString();
  return apiFetch<AnomalyListResult>(qs ? `/anomalies?${qs}` : "/anomalies");
}

export function getAnomaly(anomalyId: string): Promise<Anomaly> {
  return apiFetch<Anomaly>(`/anomalies/${anomalyId}`);
}

export function investigateAnomaly(anomalyId: string): Promise<Anomaly> {
  return apiFetch<Anomaly>(`/anomalies/${anomalyId}/investigate`, { method: "POST" });
}

export function resolveAnomaly(anomalyId: string, causeNote: string): Promise<Anomaly> {
  return apiFetch<Anomaly>(`/anomalies/${anomalyId}/resolve`, {
    method: "POST", json: { cause_note: causeNote },
  });
}
```

**Step 4: Run test to verify it passes**
Run: `cd frontend && npx vitest run lib/anomalies.test.ts`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add anomalies API client"`

---

### Task 30: `AnomalyCentral` component — tela 13

**Files:**
- Create: `frontend/components/AnomalyCentral.tsx`
- Test: `frontend/components/AnomalyCentral.test.tsx`

**Step 1: Write the failing test**
```typescript
// frontend/components/AnomalyCentral.test.tsx
import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import * as anomaliesApi from "../lib/anomalies";
import { AnomalyCentral } from "./AnomalyCentral";

afterEach(() => vi.restoreAllMocks());

describe("AnomalyCentral", () => {
  it("lists anomalies and links each one to its detail page (tela 14)", async () => {
    vi.spyOn(anomaliesApi, "listAnomalies").mockResolvedValue({
      is_empty: false,
      anomalies: [
        { id: "a1", organization_id: "o1", site_id: "s1", meter_id: null,
          detected_at: "2026-01-10T00:00:00Z", period_start: "2026-01-10", period_end: "2026-01-10",
          anomaly_type: "spike", severity: "high", estimated_impact_amount: "165.00",
          confidence: "0.75", methodology_version: "spike.v1",
          assumptions: { notes: [], expected_value: "100", actual_value: "250",
                         deviation_pct: "150.00", chart_points: [] },
          data_source_ids: [], status: "open", explanation_text: "Pico de consumo..." },
      ],
    });

    render(<AnomalyCentral />);

    await waitFor(() => expect(screen.getByText("spike")).toBeInTheDocument());
    expect(screen.getByRole("link", { name: "spike" })).toHaveAttribute("href", "/anomalies/a1");
  });

  it("shows an empty-state message when there are no anomalies yet", async () => {
    vi.spyOn(anomaliesApi, "listAnomalies").mockResolvedValue({ is_empty: true, anomalies: [] });
    render(<AnomalyCentral />);
    expect(await screen.findByText(/nenhuma anomalia detectada/i)).toBeInTheDocument();
  });

  it("re-fetches with the chosen severity filter", async () => {
    const spy = vi.spyOn(anomaliesApi, "listAnomalies").mockResolvedValue({ is_empty: true, anomalies: [] });
    render(<AnomalyCentral />);
    await waitFor(() => expect(spy).toHaveBeenCalledWith({ severity: undefined, status: undefined }));

    fireEvent.change(screen.getByLabelText("Filtrar por severidade"), { target: { value: "critical" } });

    await waitFor(() => expect(spy).toHaveBeenCalledWith({ severity: "critical", status: undefined }));
  });
});
```

**Step 2: Run test to verify it fails**
Run: `cd frontend && npx vitest run components/AnomalyCentral.test.tsx`
Expected: FAIL with `Cannot find module './AnomalyCentral'`

**Step 3: Write minimal implementation**
```tsx
// frontend/components/AnomalyCentral.tsx
"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { listAnomalies, Anomaly } from "../lib/anomalies";

export function AnomalyCentral() {
  const [anomalies, setAnomalies] = useState<Anomaly[]>([]);
  const [isEmpty, setIsEmpty] = useState(false);
  const [severity, setSeverity] = useState("");
  const [status, setStatus] = useState("");

  useEffect(() => {
    listAnomalies({ severity: severity || undefined, status: status || undefined }).then((result) => {
      setAnomalies(result.anomalies);
      setIsEmpty(result.is_empty);
    });
  }, [severity, status]);

  return (
    <div>
      <h2>Central de anomalias</h2>
      <select aria-label="Filtrar por severidade" value={severity}
              onChange={(e) => setSeverity(e.target.value)}>
        <option value="">Todas as severidades</option>
        <option value="low">Baixa</option>
        <option value="medium">Média</option>
        <option value="high">Alta</option>
        <option value="critical">Crítica</option>
      </select>
      <select aria-label="Filtrar por status" value={status}
              onChange={(e) => setStatus(e.target.value)}>
        <option value="">Todos os status</option>
        <option value="open">Aberta</option>
        <option value="investigating">Investigando</option>
        <option value="resolved">Resolvida</option>
        <option value="dismissed">Descartada</option>
      </select>
      {isEmpty && <p>Nenhuma anomalia detectada ainda.</p>}
      <table>
        <tbody>
          {anomalies.map((a) => (
            <tr key={a.id}>
              <td><Link href={`/anomalies/${a.id}`}>{a.anomaly_type}</Link></td>
              <td>{a.severity}</td>
              <td>{a.status}</td>
              <td>{a.period_start} a {a.period_end}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
```

**Step 4: Run test to verify it passes**
Run: `cd frontend && npx vitest run components/AnomalyCentral.test.tsx`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add AnomalyCentral component (tela 13)"`

---

### Task 31: `/anomalies` page — tela 13 assembled

**Files:**
- Create: `frontend/app/anomalies/page.tsx`
- Test: `frontend/app/anomalies/page.test.tsx`

**Step 1: Write the failing test**
```tsx
// frontend/app/anomalies/page.test.tsx
import { describe, it, expect, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import * as anomaliesApi from "../../lib/anomalies";
import AnomaliesPage from "./page";

describe("AnomaliesPage", () => {
  it("renders the AnomalyCentral component (tela 13)", async () => {
    vi.spyOn(anomaliesApi, "listAnomalies").mockResolvedValue({ is_empty: true, anomalies: [] });
    render(<AnomaliesPage />);
    expect(await screen.findByText(/nenhuma anomalia detectada/i)).toBeInTheDocument();
  });
});
```

**Step 2: Run test to verify it fails**
Run: `cd frontend && npx vitest run app/anomalies/page.test.tsx`
Expected: FAIL with `Cannot find module './page'`

**Step 3: Write minimal implementation**
```tsx
// frontend/app/anomalies/page.tsx
import { AnomalyCentral } from "../../components/AnomalyCentral";

export default function AnomaliesPage() {
  return (
    <main>
      <h1>Central de anomalias</h1>
      <AnomalyCentral />
    </main>
  );
}
```

**Step 4: Run test to verify it passes**
Run: `cd frontend && npx vitest run app/anomalies/page.test.tsx`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add /anomalies page (tela 13)"`

---

### Task 32: `AnomalyDetail` component — core render (tela 14)

**Files:**
- Create: `frontend/components/AnomalyDetail.tsx`
- Test: `frontend/components/AnomalyDetail.test.tsx`

**Step 1: Write the failing test**
```tsx
// frontend/components/AnomalyDetail.test.tsx
import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import * as anomaliesApi from "../lib/anomalies";
import { AnomalyDetail } from "./AnomalyDetail";

afterEach(() => vi.restoreAllMocks());

function mockAnomaly(overrides: Partial<anomaliesApi.Anomaly> = {}): anomaliesApi.Anomaly {
  return {
    id: "a1", organization_id: "o1", site_id: "s1", meter_id: "m1",
    detected_at: "2026-01-10T00:00:00Z", period_start: "2026-01-10", period_end: "2026-01-10",
    anomaly_type: "spike", severity: "high", estimated_impact_amount: "165.00",
    confidence: "0.75", methodology_version: "spike.v1",
    assumptions: {
      notes: ["baseline = média dos 7 dias anteriores"],
      expected_value: "100.000", actual_value: "250.000", deviation_pct: "150.00",
      chart_points: [
        { period: "baseline (2026-01-01 a 2026-01-09)", expected: "100.000", actual: "100.000" },
        { period: "2026-01-10", expected: "100.000", actual: "250.000" },
      ],
    },
    data_source_ids: ["r1", "r2"], status: "open",
    explanation_text: "Pico de consumo identificado em 2026-01-10: 150.00% acima do padrão esperado (severidade high). Impacto financeiro estimado: R$ 165.00.",
    ...overrides,
  };
}

describe("AnomalyDetail", () => {
  it("renders severity, status, period, confidence, impact, explanation, chart, notes and sources", async () => {
    vi.spyOn(anomaliesApi, "getAnomaly").mockResolvedValue(mockAnomaly());

    render(<AnomalyDetail anomalyId="a1" />);

    await waitFor(() => expect(screen.getByText("high")).toBeInTheDocument());
    expect(screen.getByText("open")).toBeInTheDocument();
    expect(screen.getByText("0.75")).toBeInTheDocument();
    expect(screen.getByText("165.00")).toBeInTheDocument();
    expect(screen.getByText(/pico de consumo identificado/i)).toBeInTheDocument();
    expect(screen.getByText("baseline (2026-01-01 a 2026-01-09)")).toBeInTheDocument();
    expect(screen.getByText("baseline = média dos 7 dias anteriores")).toBeInTheDocument();
    expect(screen.getByText("r1")).toBeInTheDocument();
    expect(screen.getByText("r2")).toBeInTheDocument();
  });

  it("shows the explicit unavailable-impact message, never a fabricated R$ 0,00", async () => {
    vi.spyOn(anomaliesApi, "getAnomaly").mockResolvedValue(
      mockAnomaly({ estimated_impact_amount: null })
    );
    render(<AnomalyDetail anomalyId="a1" />);
    expect(await screen.findByText(/não pôde ser estimado/i)).toBeInTheDocument();
  });
});
```

**Step 2: Run test to verify it fails**
Run: `cd frontend && npx vitest run components/AnomalyDetail.test.tsx`
Expected: FAIL with `Cannot find module './AnomalyDetail'`

**Step 3: Write minimal implementation**
```tsx
// frontend/components/AnomalyDetail.tsx
"use client";
import { useEffect, useState } from "react";
import { getAnomaly, Anomaly } from "../lib/anomalies";

export function AnomalyDetail({ anomalyId }: { anomalyId: string }) {
  const [anomaly, setAnomaly] = useState<Anomaly | null>(null);

  useEffect(() => {
    getAnomaly(anomalyId).then(setAnomaly);
  }, [anomalyId]);

  if (!anomaly) return <p>Carregando...</p>;

  return (
    <div>
      <h2>Anomalia — {anomaly.anomaly_type}</h2>
      <dl>
        <dt>Severidade</dt><dd>{anomaly.severity}</dd>
        <dt>Status</dt><dd>{anomaly.status}</dd>
        <dt>Período</dt><dd>{anomaly.period_start} a {anomaly.period_end}</dd>
        <dt>Confiança</dt><dd>{anomaly.confidence}</dd>
        <dt>Impacto financeiro estimado</dt>
        <dd>{anomaly.estimated_impact_amount ?? "Não pôde ser estimado (sem tarifa vigente)"}</dd>
      </dl>

      <h3>Explicação</h3>
      <p>{anomaly.explanation_text}</p>

      <h3>Esperado vs. real</h3>
      <table>
        <thead><tr><th>Período</th><th>Esperado</th><th>Real</th></tr></thead>
        <tbody>
          {anomaly.assumptions.chart_points.map((p, idx) => (
            <tr key={idx}><td>{p.period}</td><td>{p.expected}</td><td>{p.actual}</td></tr>
          ))}
        </tbody>
      </table>

      <h3>Premissas</h3>
      <ul>
        {anomaly.assumptions.notes.map((n, idx) => <li key={idx}>{n}</li>)}
      </ul>

      <h3>Fontes de dados</h3>
      <ul>
        {anomaly.data_source_ids.map((id) => <li key={id}>{id}</li>)}
      </ul>
    </div>
  );
}
```

**Step 4: Run test to verify it passes**
Run: `cd frontend && npx vitest run components/AnomalyDetail.test.tsx`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add AnomalyDetail component core render (tela 14)"`

---

### Task 33: `AnomalyDetail` — "marcar como investigando" action

**Files:**
- Modify: `frontend/components/AnomalyDetail.tsx`
- Test: `frontend/components/AnomalyDetail.test.tsx`

**Step 1: Write the failing test**
```tsx
// frontend/components/AnomalyDetail.test.tsx (append)
import { fireEvent } from "@testing-library/react";

describe("AnomalyDetail — investigate action", () => {
  it("marks the anomaly as investigating and re-renders its new status", async () => {
    vi.spyOn(anomaliesApi, "getAnomaly").mockResolvedValue(mockAnomaly({ status: "open" }));
    const investigateSpy = vi.spyOn(anomaliesApi, "investigateAnomaly").mockResolvedValue(
      mockAnomaly({ status: "investigating" })
    );

    render(<AnomalyDetail anomalyId="a1" />);
    await waitFor(() => expect(screen.getByText("open")).toBeInTheDocument());

    fireEvent.click(screen.getByRole("button", { name: "Marcar como investigando" }));

    await waitFor(() => expect(investigateSpy).toHaveBeenCalledWith("a1"));
    expect(await screen.findByText("investigating")).toBeInTheDocument();
  });
});
```

**Step 2: Run test to verify it fails**
Run: `cd frontend && npx vitest run components/AnomalyDetail.test.tsx`
Expected: FAIL — no such button exists yet.

**Step 3: Write minimal implementation**
```tsx
// frontend/components/AnomalyDetail.tsx (modify)
import { getAnomaly, investigateAnomaly, Anomaly } from "../lib/anomalies";
// ... (inside the component, after the `anomaly`/`setAnomaly` state)
  async function handleInvestigate() {
    const updated = await investigateAnomaly(anomalyId);
    setAnomaly(updated);
  }
// ... (append just before the closing `</div>` of the component's returned JSX)
      <button type="button" onClick={handleInvestigate}>Marcar como investigando</button>
```

**Step 4: Run test to verify it passes**
Run: `cd frontend && npx vitest run components/AnomalyDetail.test.tsx`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add 'marcar como investigando' action to AnomalyDetail"`

---

### Task 34: `AnomalyDetail` — "resolver" action (cause note required)

**Files:**
- Modify: `frontend/components/AnomalyDetail.tsx`
- Test: `frontend/components/AnomalyDetail.test.tsx`

**Step 1: Write the failing test**
```tsx
// frontend/components/AnomalyDetail.test.tsx (append)
describe("AnomalyDetail — resolve action", () => {
  it("blocks resolving with a blank cause note and never calls the API", async () => {
    vi.spyOn(anomaliesApi, "getAnomaly").mockResolvedValue(mockAnomaly());
    const resolveSpy = vi.spyOn(anomaliesApi, "resolveAnomaly");

    render(<AnomalyDetail anomalyId="a1" />);
    await waitFor(() => expect(screen.getByText("open")).toBeInTheDocument());

    fireEvent.click(screen.getByRole("button", { name: "Resolver" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(/nota de causa é obrigatória/i);
    expect(resolveSpy).not.toHaveBeenCalled();
  });

  it("resolves with a cause note and re-renders the resolved status", async () => {
    vi.spyOn(anomaliesApi, "getAnomaly").mockResolvedValue(mockAnomaly());
    const resolveSpy = vi.spyOn(anomaliesApi, "resolveAnomaly").mockResolvedValue(
      mockAnomaly({ status: "resolved" })
    );

    render(<AnomalyDetail anomalyId="a1" />);
    await waitFor(() => expect(screen.getByText("open")).toBeInTheDocument());

    fireEvent.change(screen.getByLabelText("Nota de causa"), {
      target: { value: "Vazamento de ar comprimido reparado." },
    });
    fireEvent.click(screen.getByRole("button", { name: "Resolver" }));

    await waitFor(() => expect(resolveSpy).toHaveBeenCalledWith("a1", "Vazamento de ar comprimido reparado."));
    expect(await screen.findByText("resolved")).toBeInTheDocument();
  });
});
```

**Step 2: Run test to verify it fails**
Run: `cd frontend && npx vitest run components/AnomalyDetail.test.tsx`
Expected: FAIL — no cause-note field/"Resolver" button exists yet.

**Step 3: Write minimal implementation**
```tsx
// frontend/components/AnomalyDetail.tsx (modify)
import { getAnomaly, investigateAnomaly, resolveAnomaly, Anomaly } from "../lib/anomalies";
// ... (inside the component, alongside the existing state)
  const [causeNote, setCauseNote] = useState("");
  const [resolveError, setResolveError] = useState<string | null>(null);
// ... (alongside handleInvestigate)
  async function handleResolve() {
    setResolveError(null);
    if (!causeNote.trim()) {
      setResolveError("Nota de causa é obrigatória para resolver uma anomalia.");
      return;
    }
    try {
      const updated = await resolveAnomaly(anomalyId, causeNote);
      setAnomaly(updated);
    } catch (err) {
      setResolveError((err as Error).message);
    }
  }
// ... (append after the "Marcar como investigando" button)
      <div>
        <label htmlFor="cause-note">Nota de causa</label>
        <textarea id="cause-note" aria-label="Nota de causa" value={causeNote}
                  onChange={(e) => setCauseNote(e.target.value)} />
        <button type="button" onClick={handleResolve}>Resolver</button>
        {resolveError && <p role="alert">{resolveError}</p>}
      </div>
```

**Step 4: Run test to verify it passes**
Run: `cd frontend && npx vitest run components/AnomalyDetail.test.tsx`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add 'resolver' action to AnomalyDetail, blocked without a cause note"`

---

### Task 35: `AnomalyDetail` — disabled "criar recomendação" stub button

**Files:**
- Modify: `frontend/components/AnomalyDetail.tsx`
- Test: `frontend/components/AnomalyDetail.test.tsx`

**Step 1: Write the failing test**
```tsx
// frontend/components/AnomalyDetail.test.tsx (append)
describe("AnomalyDetail — recommendation stub (Fase 8 scope boundary)", () => {
  it("renders a permanently disabled 'criar recomendação' button with no API call wired to it", async () => {
    vi.spyOn(anomaliesApi, "getAnomaly").mockResolvedValue(mockAnomaly());
    render(<AnomalyDetail anomalyId="a1" />);
    await waitFor(() => expect(screen.getByText("open")).toBeInTheDocument());

    const button = screen.getByRole("button", { name: /criar recomendação/i });
    expect(button).toBeDisabled();
    expect(button).toHaveAttribute("title", expect.stringMatching(/fase 8/i));
  });
});
```

**Step 2: Run test to verify it fails**
Run: `cd frontend && npx vitest run components/AnomalyDetail.test.tsx`
Expected: FAIL — no such button exists yet.

**Step 3: Write minimal implementation**
```tsx
// frontend/components/AnomalyDetail.tsx (append, just before the closing `</div>`)
      <button type="button" disabled title="Disponível na Fase 8 — Gestão de eficiência (Módulo 5)">
        Criar recomendação (em breve)
      </button>
```
No new import, no new handler, no new route call — per this plan's Assumption 8, this button is
intentionally inert. Nothing in `lib/anomalies.ts` or `routes_anomalies.py` references a
"recommendation" at all.

**Step 4: Run test to verify it passes**
Run: `cd frontend && npx vitest run components/AnomalyDetail.test.tsx`
Expected: PASS (run the whole file to confirm nothing in Tasks 32–34 regressed)

**Step 5: Commit**
`git commit -m "feat: add disabled 'criar recomendacao' stub button (Fase 8 scope boundary)"`

---

### Task 36: `/anomalies/[id]` page — tela 14 assembled

**Files:**
- Create: `frontend/app/anomalies/[id]/page.tsx`
- Test: `frontend/app/anomalies/[id]/page.test.tsx`

**Step 1: Write the failing test**
```tsx
// frontend/app/anomalies/[id]/page.test.tsx
import { describe, it, expect, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import * as anomaliesApi from "../../../lib/anomalies";
import AnomalyDetailPage from "./page";

describe("AnomalyDetailPage", () => {
  it("renders the AnomalyDetail component (tela 14) for the given id", async () => {
    vi.spyOn(anomaliesApi, "getAnomaly").mockResolvedValue({
      id: "a1", organization_id: "o1", site_id: "s1", meter_id: null,
      detected_at: "2026-01-10T00:00:00Z", period_start: "2026-01-10", period_end: "2026-01-10",
      anomaly_type: "spike", severity: "high", estimated_impact_amount: null,
      confidence: "0.75", methodology_version: "spike.v1",
      assumptions: { notes: [], expected_value: "100", actual_value: "250",
                     deviation_pct: "150.00", chart_points: [] },
      data_source_ids: [], status: "open", explanation_text: "Pico de consumo...",
    });

    render(<AnomalyDetailPage params={{ id: "a1" }} />);

    expect(await screen.findByText(/anomalia — spike/i)).toBeInTheDocument();
    expect(anomaliesApi.getAnomaly).toHaveBeenCalledWith("a1");
  });
});
```

**Step 2: Run test to verify it fails**
Run: `cd frontend && npx vitest run "app/anomalies/[id]/page.test.tsx"`
Expected: FAIL with `Cannot find module './page'`

**Step 3: Write minimal implementation**
```tsx
// frontend/app/anomalies/[id]/page.tsx
import { AnomalyDetail } from "../../../components/AnomalyDetail";

export default function AnomalyDetailPage({ params }: { params: { id: string } }) {
  return (
    <main>
      <h1>Detalhamento da anomalia</h1>
      <AnomalyDetail anomalyId={params.id} />
    </main>
  );
}
```

**Step 4: Run test to verify it passes**
Run: `cd frontend && npx vitest run "app/anomalies/[id]/page.test.tsx"`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add /anomalies/[id] page (tela 14)"`

---

# Part E — Wrap-up

### Task 37: Extend the tenancy isolation checklist for Fase 6

**Files:**
- Modify: `backend/tests/TENANCY_ISOLATION_CHECKLIST.md`

**Step 1-4:** N/A (documentation task).

**Step 5: Write the update**
```markdown
# backend/tests/TENANCY_ISOLATION_CHECKLIST.md (append)

## Fase 6 (Módulo 3 anomaly detection) coverage

Fase 6 adds one new table, `anomalies`, following the exact same pattern as every prior phase:
- `anomalies` — `tests/integration/test_rls_anomalies.py` (two-org `tenant_scoped_session`
  isolation test, added alongside the RLS-enabling migration `0036_rls_anomalies`), plus
  HTTP-level 404 tests across all four routes in
  `tests/integration/test_anomalies_route_cross_org_isolation.py` (list/detail/investigate/
  resolve, not just detail — this phase's mutation routes are covered by the same single test,
  since a single org-B actor with its own `anomalies.resolve`-granted role attempts all four).
- `tests/integration/test_anomalies_route_enforces_rls.py` — the GET-route RLS-wiring regression
  test, following the precedent `test_dashboard_route_enforces_rls.py` set in Fase 5.

Also note (specific to this phase, not a general rule change): `anomalies` rows are also created
by a DB-touching job function (`app/jobs/anomaly_detection.py::run_anomaly_detection_for_organization`,
not an HTTP route), and it is *also* RLS-isolated — it runs through `tenant_scoped_session`, the
exact same mechanism every route uses, proven directly in
`tests/integration/test_run_anomaly_detection_job.py` by scoping each assertion to the specific
organization/site the test itself just created (never an org-wide count on the shared demo org,
per this plan's own conventions note).

Fase 7 and beyond must follow the exact same pattern for any new table (one two-org
`tenant_scoped_session` isolation test per new table, added in the same task as its RLS-enabling
migration, plus at least one HTTP-level 403/404 test for its primary read/write routes), the
GET-route RLS-wiring pattern for any new read-only aggregation route Fase 5 established, and this
phase's reminder: if a new DB-touching job/script function is introduced (not just an HTTP
route), it still needs its own isolation proof — `tenant_scoped_session` usage is not implied by
"it's not a route," it must be verified the same way.
```

**Step 6: Commit**
`git commit -m "docs: extend tenancy isolation checklist with Fase 6 table and job coverage"`

---

### Task 38: Final phase-advance verification pass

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
Expected: all tests pass, including every pure `test_analytics_anomaly_*` test (no DB touched),
the synthetic precision/recall suite, the job-function integration tests, and every new
`test_anomalies_*` route test, with the migration chain ending at `0036` (criterion #1: every
acceptance criterion backed by an automated test in CI; criterion #2: no multi-tenant isolation
test fails — see Task 37's checklist entry for how this phase satisfies it for both its new table
and its new job function).

**Step 2: Run the full frontend suite**
```bash
cd frontend && npm ci && npm test
```
Expected: all tests pass, including `AnomalyDetail`'s "marcar como investigando" and "resolver"
action tests (criterion #3: no screen has a non-functional button — the one deliberate exception,
the disabled "criar recomendação" stub, is asserted `disabled` by its own test, not silently
inert).

**Step 3: Confirm ADR coverage**
Run: `ls docs/decisions/` — expect `ADR-0001` through `ADR-0011` present, with `ADR-0009`
(detection engine + execution model), `ADR-0010` (severity + impact formula) and `ADR-0011`
(deterministic-only explanation) covering this phase's three new technical decisions; the
permission-grant split (Assumption 7) and the disabled-stub scope boundary (Assumption 8) are
documented in this plan's own Assumptions section rather than needing a separate ADR, per
`data-model.md` §1's no-reapproval-needed rule for additive, non-breaking judgment calls.

**Step 4: Confirm the migration chain**
Run: `cd backend && VOLTAI_DATABASE_URL=postgresql+asyncpg://voltai:voltai@localhost:5432/voltai alembic history`
Expected: the chain ends at `0036_rls_anomalies`, immediately after `0035_create_anomalies`,
immediately after `0034_rls_bill_line_items` (Fase 4's final migration) — exactly two new
migrations added by this phase, as stated in Assumption 1.

**Step 5: Confirm M3-1 through M3-4's acceptance criteria each have a direct automated test**
Run:
```bash
cd backend
pytest tests/test_anomaly_detection_precision_recall.py -q -v
pytest tests/test_analytics_anomaly_impact.py::test_estimate_financial_impact_is_none_without_a_registered_tariff -q -v
pytest tests/integration/test_anomalies_resolve_route.py::test_resolve_requires_a_non_blank_cause_note -q -v
pytest tests/test_analytics_anomaly_explanation.py -q -v
```
Expected: all pass, directly proving — respectively — M3-1's "testado contra casos sinteticos
conhecidos (precisao/recall... documentado)", M3-2's "usa tarifa vigente do site, nao um valor
fixo", M3-3/Jornada 3's "nenhuma anomalia pode ser resolvida sem nota de causa registrada
(auditavel)" (paired with Task 26's audit-log assertion), and M3-4's "explicacao textual
deterministica (template) a partir dos campos calculados."

**Step 6:** No commit (verification-only task). If any check above fails, fix the specific task
it traces back to and re-run this task's steps — do not patch around it here.
