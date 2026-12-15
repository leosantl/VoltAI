# Fase 7 — Previsões e IA (M4-1 a M4-3; telas 15–16) Implementation Plan

**Goal:** Ship a deterministic forecast engine (monthly/annual consumption and cost projections
with an explicit, never-omitted confidence interval; a peak-demand variant; and a "what-if"
scenario simulator that never overwrites the base forecast) over audited billing/metering history,
exposed through a new `forecasts` table and two screens: Previsões (tela 15, forecast chart with
confidence band) and Simulação de cenários (tela 16, adjustable "reduzir consumo noturno em X%"
scenario compared side-by-side against the base forecast).

**Architecture:** Same two-layer "motor" split as every prior phase. (1) Pure, DB-free functions
in `app/analytics/forecast_engine.py` (linear-trend + month-of-year seasonal decomposition +
confidence interval from in-sample residual standard error, plus annual aggregation) and
`app/analytics/forecast_scenario.py` (the night-consumption-reduction adjustment, reusing Fase 6's
`night_hours_from_operating_hours`) — each independently unit-tested with plain Python/Decimal
values, no Postgres. (2) A DB-touching job function,
`app/jobs/forecast_generation.py::run_forecast_generation_for_organization`, that loads real
`sites`/`energy_bills`/`meter_readings` through `tenant_scoped_session` (RLS-enforced, mirroring
every other job/route in this codebase) and persists base (`scenario_id IS NULL`) `forecasts`
rows — with a thin `scripts/run_forecast_generation.py` CLI wrapper, exactly mirroring Fase 6's
`scripts/run_anomaly_detection.py` → `app/jobs/anomaly_detection.py` split. A new
`app/api/routes_forecasts.py` exposes `GET /forecasts` (read, gated by `forecasts.read`) and
`POST /forecasts/simulate` (M4-2's user-triggered "what-if" action, gated by `forecasts.simulate`,
computed synchronously in the request — no job/queue, mirroring ADR-0007's reasoning — producing a
brand-new `scenario_id` and its own `forecasts` rows without touching any base row). Two new
frontend screens (`/forecasts/[siteId]`, `/forecasts/[siteId]/scenarios`) consume these routes,
following the `AnomalyCentral`/`AnomalyDetail` component precedents exactly.

**Tech Stack:** Same as Fases 2–6 (Python 3.12, FastAPI, SQLAlchemy 2.0 async/asyncpg,
PostgreSQL 16, pytest + pytest-asyncio + httpx + fakeredis, Next.js 15, Vitest +
`@testing-library/react` + jsdom). No new runtime dependency — the forecast engine is plain Python
(`math`/`calendar` from the standard library for the one `sqrt` and month-end calculation; no
numpy/scikit-learn/statsmodels anywhere in `backend/requirements.txt`, confirmed empirically before
writing this plan — see Assumption 4/ADR-0012 for why).

## Conventions note (read this before writing any test in this plan)

Carried forward unchanged from Fase 6's own conventions note (`docs/plans/2026-12-15-fase6-
deteccao-anomalias.md`):

- Every test in this plan that asserts `"is_empty": true`, an exact forecast count, or "zero
  forecasts for this org" creates its **own freshly-created, uniquely-named organization** first
  (`Organization(name=f"... {uuid.uuid4()}")`), never the shared `"VoltAI Demo Org"`, for that
  specific assertion. Task 18 below is this phase's instance (an empty-state test), following
  Fase 6 Task 23's exact pattern.
- Every other test (happy-path, filters, job runs, simulate) is free to use the shared demo org via
  `seed_all`/`_admin_cookie` as every prior phase's tests do, **as long as its assertion is scoped
  to a specific row/site it just created/returned by id**, never to an org-wide count or "the list
  has exactly N items."

**AUDITED-only discipline (carried forward from Fase 4/5, re-confirmed for this phase):** every
historical read this phase's engine performs against `energy_bills` MUST filter
`EnergyBill.status == "audited"`, exactly mirroring `routes_dashboard.py::_audited_consumption_by_
month`'s own filter — never `imported`/`under_review`/`disputed`/`paid`-only rows, and never a bill
that hasn't been human-confirmed. Task 13 builds this filter directly into
`audited_monthly_history`. Task 2 below also adds a regression test confirming
`app/api/routes_dashboard.py` (Fase 5's dashboard, which performs its own independent audited-bill
aggregation) never imports or references the new `Forecast` model — the two motors must never be
silently mixed into one aggregation.

## Assumptions

Every judgment call below is a deliberate, reversible default — flag any of these to the client/
architect if it turns out wrong; none of them are load-bearing for later phases to work around.

1. **Repo state (verified live, not assumed):** `git log -1` shows `HEAD` at `422ffa2` ("docs:
   extend tenancy isolation checklist with Fase 6 table and job coverage"), `git status --short`
   is empty (clean tree), `backend/migrations/versions/` tops out at `0036_rls_anomalies.py`, and
   `docs/decisions/` tops out at `ADR-0011-anomaly-explanation-deterministic-only.md`. Fase 6 is
   fully implemented exactly as its own plan describes (spot-checked against the live
   `backend/app/models/anomaly.py`, `backend/app/seed.py` and `backend/app/api/
   routes_anomalies.py` — byte-identical to that plan's own code blocks). This plan adds
   migrations `0037` and `0038`, and ADRs `0012`–`0014`.
2. **`forecasts` schema is exactly `data-model.md`'s own spec, unchanged.** `id, organization_id,
   site_id, metric (consumption|cost|demand), horizon (monthly|annual), period_start, period_end,
   predicted_value numeric(14,3), confidence_low numeric(14,3), confidence_high numeric(14,3),
   methodology_version, scenario_id (nullable — para simulações), generated_at`. No new column is
   added anywhere in this plan — unlike `anomalies`, this table has **no** `assumptions`/jsonb
   column to pack extra structure into, which directly shapes Assumption 8 below (the scenario
   parameter-persistence limitation). `scenario_id` is a plain nullable UUID column with **no**
   foreign key (there is no `scenarios` table — a "scenario" is simply the set of `forecasts` rows
   sharing one non-null `scenario_id`, exactly as `data-model.md` line 162 states) and **no**
   partial-unique constraint (many rows legitimately share one `scenario_id`: one row per
   `period_start`/metric/horizon combination produced by a single simulation run).
3. **`forecasts` has a single `id` primary key, so it needs no `AUDITED_EXCLUDE` entry** in
   `app/audit/interceptor.py` — every `INSERT` on it is automatically captured in `audit_logs` by
   the existing interceptor with no new code, the same situation `Anomaly` was in (Fase 6
   Assumption 3). Task 2 is this phase's instance of that regression check, plus a second,
   unrelated regression check in the same task confirming Fase 5's `routes_dashboard.py` never
   imports `Forecast` (the "AUDITED-only discipline" note above).
4. **Forecast engine is deterministic linear-trend + seasonal regression in pure Decimal/Python,
   not SARIMA/scikit-learn, in this phase.** `architecture.md` §7 lists "regressão/sazonal — ex.:
   SARIMA ou regressão com features de calendário" as the V1 Forecast Engine description, and
   `backend/requirements.txt` (checked live before writing this plan) has no numpy, scikit-learn,
   or statsmodels — only `fastapi`/`sqlalchemy`/`alembic`/`redis`/`rq`/etc. This phase does not add
   any of those. Every organization's actual audited-bill history at this stage is, at best, a
   handful of early-customer/demo months — not the multi-year, validated series a SARIMA model
   needs to have its out-of-sample error meaningfully checked, the exact same situation Fase 6's
   ADR-0009 faced for isolation forest. `forecast_monthly_series` (Task 8) is an ordinary-least-
   squares trend over month index plus an additive month-of-year seasonal offset (average
   residual per calendar month), with a confidence band derived from the in-sample residual
   standard error — fully auditable arithmetic, no fitted model whose coefficients aren't directly
   inspectable. Documented in **ADR-0012** (Task 10), including the explicit "revisit when" trigger
   (enough real multi-year audited history to validate a statistical model's out-of-sample error
   against this simple baseline).
5. **Historical basis is `energy_bills` (status='audited') for consumption/cost, and
   `meter_readings` (reading_type='demand') for peak demand — never mixed.** M4-1's consumption/
   cost forecasts are fit on monthly sums of audited bills (`total_consumption`/`total_amount`),
   mirroring `routes_dashboard.py::_audited_consumption_by_month` exactly (same `to_char(...)`-
   built-once pattern, to avoid the exact GROUP BY bug that file's own comment documents). M4-3's
   peak-demand forecast is fit on the monthly **maximum** of `meter_readings` rows with
   `reading_type = 'demand'` (kW) — `energy_bills` carries no per-period peak-kW figure in this
   schema, so it is never used for the demand metric. A site with no audited bills yet, or no
   demand-type meter readings yet (bill-only sites, per M8-4's "V1 nunca assume que IoT existe"),
   simply produces zero forecast rows for that metric — not an error, not a guess (same "no
   opinion without enough real data" discipline `kpi.py`/`period_series.py`/Fase 6's detectors
   already established).
6. **Execution model: a synchronous job/CLI script for base forecasts (M4-1/M4-3), a synchronous
   in-request route handler for scenario simulation (M4-2) — mirroring ADR-0007's exact reasoning,
   split two ways because the two have different triggers.** There is no tela for "rodar previsão
   agora" (telas 15 only *displays* already-generated base forecasts), so
   `run_forecast_generation_for_organization` (Task 13) is a plain async function invoked by
   `scripts/run_forecast_generation.py` (Task 14), exactly mirroring Fase 6's anomaly-detection
   job/CLI split — no RQ worker is wired to anything in this codebase (confirmed: `rq==1.16.2` in
   `requirements.txt` has never been wired per ADR-0007, still true). Scenario simulation, by
   contrast, *is* user-triggered (tela 16's "simular" button), but its computation cost is a single
   cheap OLS refit over at most a couple dozen monthly points — the same cost profile as every
   other synchronous-in-route mutation this codebase already has (`POST /anomalies/{id}/resolve`,
   `POST /meters/import-readings`) — so `POST /forecasts/simulate` (Task 19) computes and persists
   its result directly in the request, no job/queue involved.
7. **Two new permissions, reasoned the same way Fase 6's `anomalies.read`/`anomalies.resolve`
   split was.** `forecasts.read` is granted to all four system roles (the established `*.read`-
   goes-to-everyone precedent). `forecasts.simulate` is granted only to `org_admin` and
   `facility_manager` — Jornada 5's "Executivo" role only *consumes* forecasts (dashboards), never
   runs a what-if simulation, and `auditor`'s own differentiated permission (`bills.audit`) is
   about bill confirmation, not forward-looking planning, so neither `executive_viewer` nor
   `auditor` gets `forecasts.simulate` — exactly mirroring why `auditor`/`executive_viewer` never
   got `anomalies.resolve`.
8. **Scenario adjustment parameters are not persisted in `forecasts` beyond a fixed
   `methodology_version` tag — an explicit, documented limitation, not an oversight.** Because
   `forecasts` has no jsonb/notes column (Assumption 2) to pack "what was simulated" into (the way
   `anomalies.assumptions` absorbs extra structure), the human-readable scenario description (e.g.
   "reduzir consumo noturno em 15%") is returned exactly once, in `POST /forecasts/simulate`'s own
   response body, and is **not** independently retrievable later from `GET /forecasts?
   scenario_id=...` alone — that endpoint returns only the numeric rows plus
   `methodology_version="night_consumption_reduction.v1"` (identifying the *algorithm*, not the
   specific `reduction_pct` used). Documented in **ADR-0013** (Task 12), with an explicit "revisit
   when" (a tela needs to re-display "what was this scenario" from a stored `scenario_id` alone —
   at that point, add a nullable jsonb column via a new migration, the same additive style
   `anomalies.assumptions` already established).
9. **M4-3's "usado por Energy Monitor e por alertas de ultrapassagem de demanda contratada" is
   satisfied by exposing the route and data this phase, with both consumers explicitly deferred as
   a documented scope boundary — verified, not assumed, to be the right call.** `grep -rn
   "notification\|alert" backend/app` (run live before writing this plan) returns zero hits: no
   notification/alert infrastructure exists anywhere in this codebase yet — Módulo 9/Notification
   Center is Fase 11, which hasn't run. Energy Monitor (tela 12) already exists from Fase 5
   (`/dashboard/[siteId]` + `ConsumptionChart`/`SiteKpiPanel`/`EquipmentConsumptionList`); this
   phase does not modify any of those files, and does not add a demand-forecast widget to that
   screen. Unlike Fase 6 Task 35's disabled "criar recomendação" button (which stubs a link
   *from* an existing tela *to* a not-yet-built one), there is no tela here asking for a widget at
   all yet, so there is nothing to stub — M4-3's criterion is satisfied by `GET /forecasts?
   metric=demand` existing and returning real, confidence-bounded numbers for any future consumer
   to wire up. Documented in **ADR-0014** (Task 15), with the explicit "revisit when" (Fase 11's
   Notification Center exists — add a rule comparing each new demand forecast's `confidence_high`
   against `sites.authorized_demand_kw`, already present in the schema since Fase 3).
10. **Decimal-via-string-parsing in every new integration test**, exactly like every prior phase's
    money/kWh fields: every numeric field these routes return (`predicted_value`,
    `confidence_low`, `confidence_high`) is serialized as a string; every new integration test
    parses it back into `Decimal(...)` or compares it as a string, never asserting an exact
    trailing-zero rendering beyond what the code actually produces.
11. **Base forecasts are recomputed outputs, not append-only events — each job run *replaces* the
    previous base rows for a given (site, metric, horizon), unlike `anomalies`' append-only
    detection events.** `_replace_base_forecast` (Task 13) deletes existing `scenario_id IS NULL`
    rows for the exact `(site_id, metric, horizon)` before inserting the freshly computed set —
    and this delete is always scoped to `scenario_id IS NULL`, so it can never touch a scenario's
    own rows. Task 20 adds a dedicated test proving this directly (M4-2's "não sobrescreve a
    previsão base" acceptance criterion, read literally in both directions: a scenario run must
    not alter the base, *and* this task additionally proves the base-regenerating job must not
    alter a scenario — see that task for the exact assertion).
12. **Migration/ADR numbering:** two new migrations, `0037_create_forecasts` and
    `0038_rls_forecasts`; three new ADRs, `ADR-0012` (forecast engine methodology + execution
    model), `ADR-0013` (scenario simulation model + parameter-persistence limitation), `ADR-0014`
    (peak-demand variant + Energy Monitor/alerting scope boundary).
13. Numbering in this document restarts at Task 1 (new plan file).

---

# Part A — Permission + `forecasts` table (migrations + RLS)

### Task 1: Extend permission catalog + role grants for Módulo 4

**Files:**
- Modify: `backend/app/seed.py`
- Test: `backend/tests/integration/test_seed_forecasts_permissions.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_seed_forecasts_permissions.py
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
async def test_forecasts_read_is_granted_to_every_system_role():
    async with AsyncSessionLocal() as session:
        await seed_permissions_and_system_roles(session)
        await session.commit()

        permission = (await session.execute(
            select(Permission).where(Permission.code == "forecasts.read")
        )).scalar_one_or_none()
        assert permission is not None

        for role_name in ("org_admin", "facility_manager", "auditor", "executive_viewer"):
            codes = await _granted_codes(session, role_name)
            assert "forecasts.read" in codes, f"{role_name} must have forecasts.read"


@pytest.mark.asyncio
async def test_forecasts_simulate_is_granted_only_to_org_admin_and_facility_manager():
    async with AsyncSessionLocal() as session:
        await seed_permissions_and_system_roles(session)
        await session.commit()

        permission = (await session.execute(
            select(Permission).where(Permission.code == "forecasts.simulate")
        )).scalar_one_or_none()
        assert permission is not None

        for role_name in ("org_admin", "facility_manager"):
            codes = await _granted_codes(session, role_name)
            assert "forecasts.simulate" in codes, f"{role_name} must have forecasts.simulate"
        for role_name in ("auditor", "executive_viewer"):
            codes = await _granted_codes(session, role_name)
            assert "forecasts.simulate" not in codes, f"{role_name} must NOT have forecasts.simulate"
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_seed_forecasts_permissions.py -q`
Expected: FAIL — `forecasts.read`/`forecasts.simulate` don't exist in `PERMISSION_CATALOG` yet.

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
    ("forecasts.read", "View consumption/cost/demand forecasts and scenario simulations"),
    ("forecasts.simulate", "Run a what-if scenario simulation against a site's base forecast"),
]

SYSTEM_ROLES = {
    "org_admin": ["users.manage", "users.view", "memberships.manage",
                  "sites.write", "sites.read", "meters.write", "meters.read",
                  "readings.write", "readings.read",
                  "bills.write", "bills.read", "bills.audit", "tariffs.write", "tariffs.read",
                  "dashboard.read", "anomalies.read", "anomalies.resolve",
                  "forecasts.read", "forecasts.simulate"],
    "facility_manager": ["users.view", "sites.write", "sites.read",
                          "meters.write", "meters.read",
                          "readings.write", "readings.read",
                          "bills.write", "bills.read", "tariffs.read",
                          "dashboard.read", "anomalies.read", "anomalies.resolve",
                          "forecasts.read", "forecasts.simulate"],
    "auditor": ["users.view", "sites.read", "meters.read", "readings.read",
                "bills.write", "bills.read", "bills.audit", "tariffs.read",
                "dashboard.read", "anomalies.read", "forecasts.read"],
    "executive_viewer": ["sites.read", "meters.read", "readings.read",
                          "bills.read", "tariffs.read",
                          "dashboard.read", "anomalies.read", "forecasts.read"],
}
```

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/integration/test_seed_forecasts_permissions.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add forecasts.read/forecasts.simulate permissions and role grants"`

---

### Task 2: Confirm `Forecast` needs no `AUDITED_EXCLUDE` entry, and that dashboard routes never mix in forecast rows

**Files:**
- Create: `backend/tests/test_audit_exclude_coverage_m4.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_audit_exclude_coverage_m4.py
def test_forecast_model_has_a_single_id_primary_key_and_is_not_excluded_from_audit():
    # Imported lazily: this module doesn't exist until Task 3 lands.
    from app.models.forecast import Forecast
    from app.audit.interceptor import AUDITED_EXCLUDE

    pk_cols = list(Forecast.__table__.primary_key.columns)
    assert len(pk_cols) == 1 and pk_cols[0].name == "id", (
        "Forecast has a non-single-id primary key and must be added to AUDITED_EXCLUDE "
        "(see RolePermission's entry for why)"
    )
    assert Forecast not in AUDITED_EXCLUDE


def test_dashboard_routes_never_import_or_reference_forecast():
    # Fase 5's audited-bill dashboard aggregation and this phase's forecast engine must never be
    # silently mixed into one number — see this plan's "AUDITED-only discipline" conventions note.
    import app.api.routes_dashboard as routes_dashboard
    assert "Forecast" not in dir(routes_dashboard)
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/test_audit_exclude_coverage_m4.py -q`
Expected: the first test FAILs with `ModuleNotFoundError: No module named 'app.models.forecast'`;
the second test currently PASSes already (routes_dashboard.py has no reason to reference a model
that doesn't exist yet) — run both now to confirm the second one is wired correctly before Task 3.

**Step 3: No implementation yet** — this task only adds the regression tests; Task 3's model
creation is what makes the first test pass (same split Fase 6's Task 2 used for `Anomaly`).

**Step 4: Run test to verify it still fails for the documented reason**
Run: `cd backend && pytest tests/test_audit_exclude_coverage_m4.py -q`
Expected: first test FAILs with the same `ModuleNotFoundError`; second test still PASSes.

**Step 5: Commit**
`git commit -m "test: add audit-exclude and dashboard-isolation coverage regression tests for Forecast"`

---

### Task 3: `Forecast` model

**Files:**
- Create: `backend/app/models/forecast.py`
- Modify: `backend/app/models/__init__.py`
- Test: `backend/tests/test_models_forecast.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_models_forecast.py
def test_forecasts_table_has_expected_columns_and_constraints():
    from app.models.forecast import Forecast
    cols = {c.name for c in Forecast.__table__.columns}
    assert {"id", "organization_id", "site_id", "metric", "horizon", "period_start",
            "period_end", "predicted_value", "confidence_low", "confidence_high",
            "methodology_version", "scenario_id", "generated_at"} <= cols
    assert Forecast.__table__.c.organization_id.nullable is False
    assert Forecast.__table__.c.site_id.nullable is False
    assert Forecast.__table__.c.scenario_id.nullable is True
    assert Forecast.__table__.c.confidence_low.nullable is False
    assert Forecast.__table__.c.confidence_high.nullable is False
    constraint_names = {c.name for c in Forecast.__table__.constraints}
    assert "ck_forecasts_metric" in constraint_names
    assert "ck_forecasts_horizon" in constraint_names
    assert "ck_forecasts_period_range" in constraint_names
    assert "ck_forecasts_confidence_range" in constraint_names
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/test_models_forecast.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.models.forecast'`

**Step 3: Write minimal implementation**
```python
# backend/app/models/forecast.py
import uuid
from datetime import date, datetime
from decimal import Decimal
from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, Index, Numeric, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column
from app.models.base import Base


class Forecast(Base):
    __tablename__ = "forecasts"
    __table_args__ = (
        CheckConstraint("metric IN ('consumption','cost','demand')", name="ck_forecasts_metric"),
        CheckConstraint("horizon IN ('monthly','annual')", name="ck_forecasts_horizon"),
        CheckConstraint("period_end >= period_start", name="ck_forecasts_period_range"),
        CheckConstraint("confidence_high >= confidence_low", name="ck_forecasts_confidence_range"),
        Index("ix_forecasts_scenario_id", "scenario_id"),
        Index("ix_forecasts_site_metric_horizon_period", "site_id", "metric", "horizon",
              "period_start"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True,
                                           server_default=func.gen_random_uuid())
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False)
    site_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("sites.id"), nullable=False)
    metric: Mapped[str] = mapped_column(nullable=False)
    horizon: Mapped[str] = mapped_column(nullable=False)
    period_start: Mapped[date] = mapped_column(Date, nullable=False)
    period_end: Mapped[date] = mapped_column(Date, nullable=False)
    predicted_value: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    confidence_low: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    confidence_high: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    methodology_version: Mapped[str] = mapped_column(nullable=False)
    # No FK to a "scenarios" table: it doesn't exist. A scenario is just the set of rows sharing
    # one non-null scenario_id (data-model.md line 162). No partial-unique constraint either: many
    # rows legitimately share one scenario_id (one per period/metric from a single simulation run).
    scenario_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    generated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False,
                                                     server_default=func.now())
```
```python
# backend/app/models/__init__.py (append)
from app.models.forecast import Forecast  # noqa: F401
```

**Step 4: Run tests to verify they pass**
Run: `cd backend && pytest tests/test_models_forecast.py tests/test_audit_exclude_coverage_m4.py -q`
Expected: PASS for both.

**Step 5: Commit**
`git commit -m "feat: add Forecast model"`

---

### Task 4: Migration `0037_create_forecasts`

**Files:**
- Create: `backend/migrations/versions/0037_create_forecasts.py`
- Test: `backend/tests/integration/test_migration_forecasts.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_migration_forecasts.py
import uuid
import pytest
from sqlalchemy import text
from app.db import engine


async def _org_and_site(conn) -> tuple:
    org_id = (await conn.execute(text(
        f"INSERT INTO organizations (name) VALUES ('Forecast Migration Org {uuid.uuid4()}') "
        "RETURNING id"))).scalar()
    site_id = (await conn.execute(text(
        "INSERT INTO sites (organization_id, name, area_m2) VALUES (:o, 'Forecast Site', 100) "
        "RETURNING id"), {"o": org_id})).scalar()
    return org_id, site_id


@pytest.mark.asyncio
async def test_forecasts_table_rejects_period_end_before_period_start():
    async with engine.begin() as conn:
        org_id, site_id = await _org_and_site(conn)
        with pytest.raises(Exception):
            await conn.execute(text(
                "INSERT INTO forecasts (organization_id, site_id, metric, horizon, period_start, "
                "period_end, predicted_value, confidence_low, confidence_high, "
                "methodology_version) VALUES (:o, :s, 'consumption', 'monthly', '2026-02-01', "
                "'2026-01-01', 100, 90, 110, 'linear_seasonal.v1')"), {"o": org_id, "s": site_id})


@pytest.mark.asyncio
async def test_forecasts_table_rejects_confidence_high_below_confidence_low():
    async with engine.begin() as conn:
        org_id, site_id = await _org_and_site(conn)
        with pytest.raises(Exception):
            await conn.execute(text(
                "INSERT INTO forecasts (organization_id, site_id, metric, horizon, period_start, "
                "period_end, predicted_value, confidence_low, confidence_high, "
                "methodology_version) VALUES (:o, :s, 'consumption', 'monthly', '2026-01-01', "
                "'2026-01-31', 100, 110, 90, 'linear_seasonal.v1')"), {"o": org_id, "s": site_id})


@pytest.mark.asyncio
async def test_forecasts_table_rejects_a_null_confidence_bound():
    # M4-1's hard acceptance criterion ("intervalo nunca omitido") enforced at the database level,
    # not only by application code: a NULL confidence_low/confidence_high can never be stored.
    async with engine.begin() as conn:
        org_id, site_id = await _org_and_site(conn)
        with pytest.raises(Exception):
            await conn.execute(text(
                "INSERT INTO forecasts (organization_id, site_id, metric, horizon, period_start, "
                "period_end, predicted_value, confidence_low, confidence_high, "
                "methodology_version) VALUES (:o, :s, 'consumption', 'monthly', '2026-01-01', "
                "'2026-01-31', 100, NULL, 110, 'linear_seasonal.v1')"), {"o": org_id, "s": site_id})


@pytest.mark.asyncio
async def test_forecasts_table_accepts_a_valid_base_row_with_null_scenario_id():
    async with engine.begin() as conn:
        org_id, site_id = await _org_and_site(conn)
        row = (await conn.execute(text(
            "INSERT INTO forecasts (organization_id, site_id, metric, horizon, period_start, "
            "period_end, predicted_value, confidence_low, confidence_high, methodology_version) "
            "VALUES (:o, :s, 'consumption', 'monthly', '2026-01-01', '2026-01-31', 1000.000, "
            "900.000, 1100.000, 'linear_seasonal.v1') RETURNING id, scenario_id"),
            {"o": org_id, "s": site_id})).one()
        assert row.scenario_id is None
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_migration_forecasts.py -q`
Expected: FAIL with `UndefinedTable: relation "forecasts" does not exist`

**Step 3: Write minimal implementation**
```python
# backend/migrations/versions/0037_create_forecasts.py
"""create forecasts"""
from alembic import op
import sqlalchemy as sa

revision = "0037"
down_revision = "0036"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "forecasts",
        sa.Column("id", sa.dialects.postgresql.UUID(as_uuid=True), primary_key=True,
                   server_default=sa.text("gen_random_uuid()")),
        sa.Column("organization_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("site_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("sites.id"), nullable=False),
        sa.Column("metric", sa.Text, nullable=False),
        sa.Column("horizon", sa.Text, nullable=False),
        sa.Column("period_start", sa.Date, nullable=False),
        sa.Column("period_end", sa.Date, nullable=False),
        sa.Column("predicted_value", sa.Numeric(14, 3), nullable=False),
        sa.Column("confidence_low", sa.Numeric(14, 3), nullable=False),
        sa.Column("confidence_high", sa.Numeric(14, 3), nullable=False),
        sa.Column("methodology_version", sa.Text, nullable=False),
        sa.Column("scenario_id", sa.dialects.postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("generated_at", sa.DateTime(timezone=True), nullable=False,
                   server_default=sa.text("now()")),
        sa.CheckConstraint("metric IN ('consumption','cost','demand')", name="ck_forecasts_metric"),
        sa.CheckConstraint("horizon IN ('monthly','annual')", name="ck_forecasts_horizon"),
        sa.CheckConstraint("period_end >= period_start", name="ck_forecasts_period_range"),
        sa.CheckConstraint("confidence_high >= confidence_low",
                            name="ck_forecasts_confidence_range"),
    )
    op.create_index("ix_forecasts_scenario_id", "forecasts", ["scenario_id"])
    op.create_index("ix_forecasts_site_metric_horizon_period", "forecasts",
                     ["site_id", "metric", "horizon", "period_start"])


def downgrade() -> None:
    op.drop_index("ix_forecasts_site_metric_horizon_period", table_name="forecasts")
    op.drop_index("ix_forecasts_scenario_id", table_name="forecasts")
    op.drop_table("forecasts")
```

**Step 4: Run to verify it passes**
Run:
```bash
cd backend
VOLTAI_DATABASE_URL=postgresql+asyncpg://voltai:voltai@localhost:5432/voltai alembic upgrade head
pytest tests/integration/test_migration_forecasts.py -q
```
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add forecasts migration with metric/horizon/period/confidence CHECK constraints"`

---

### Task 5: Migration `0038_rls_forecasts`

**Files:**
- Create: `backend/migrations/versions/0038_rls_forecasts.py`
- Test: `backend/tests/integration/test_rls_forecasts.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_rls_forecasts.py
import uuid
import pytest
from sqlalchemy import text
from app.db import tenant_scoped_session


@pytest.mark.asyncio
async def test_org_a_cannot_read_org_b_forecast():
    suffix = uuid.uuid4()
    async for session in tenant_scoped_session(None):
        rows = (await session.execute(text(
            "INSERT INTO organizations (name) VALUES "
            f"('Forecast Iso A {suffix}'), ('Forecast Iso B {suffix}') RETURNING id, name"
        ))).all()
        await session.commit()
    by_name = {name: str(oid) for oid, name in rows}
    org_a_id = by_name[f"Forecast Iso A {suffix}"]
    org_b_id = by_name[f"Forecast Iso B {suffix}"]

    async for session in tenant_scoped_session(org_a_id):
        site_id = (await session.execute(text(
            "INSERT INTO sites (organization_id, name, area_m2) VALUES (:o, 'Iso Site', 100) "
            "RETURNING id"), {"o": org_a_id})).scalar()
        forecast_id = (await session.execute(text(
            "INSERT INTO forecasts (organization_id, site_id, metric, horizon, period_start, "
            "period_end, predicted_value, confidence_low, confidence_high, "
            "methodology_version) VALUES (:o, :s, 'consumption', 'monthly', '2026-01-01', "
            "'2026-01-31', 1000.000, 900.000, 1100.000, 'linear_seasonal.v1') RETURNING id"),
            {"o": org_a_id, "s": site_id})).scalar()
        await session.commit()

    async for session in tenant_scoped_session(org_b_id):
        result = await session.execute(text("SELECT id FROM forecasts WHERE id = :f"),
                                         {"f": forecast_id})
        assert result.first() is None
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_rls_forecasts.py -q`
Expected: FAIL — row is visible cross-org without RLS.

**Step 3: Write minimal implementation**
```python
# backend/migrations/versions/0038_rls_forecasts.py
"""enable row-level security on forecasts"""
from alembic import op

revision = "0038"
down_revision = "0037"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE forecasts ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE forecasts FORCE ROW LEVEL SECURITY")
    op.execute("""
        CREATE POLICY forecasts_isolation ON forecasts
        USING (organization_id = NULLIF(current_setting('app.current_org', true), '')::uuid)
    """)


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS forecasts_isolation ON forecasts")
    op.execute("ALTER TABLE forecasts DISABLE ROW LEVEL SECURITY")
```

**Step 4: Run to verify it passes**
Run:
```bash
cd backend
VOLTAI_DATABASE_URL=postgresql+asyncpg://voltai:voltai@localhost:5432/voltai alembic upgrade head
pytest tests/integration/test_rls_forecasts.py -q
```
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: enable RLS isolation policy on forecasts"`

---

# Part B — Pure forecast/regression/confidence-interval functions (DB-free, unit tested)

### Task 6: `MonthlyObservation`/`ForecastPoint` dataclasses + `_ols_trend`

**Files:**
- Create: `backend/app/analytics/forecast_engine.py`
- Test: `backend/tests/test_analytics_forecast_engine.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_analytics_forecast_engine.py
from decimal import Decimal
from app.analytics.forecast_engine import MonthlyObservation, ForecastPoint, _ols_trend


def test_ols_trend_recovers_slope_and_intercept_of_a_perfectly_linear_series():
    values = [Decimal(v) for v in ("100", "110", "120", "130", "140", "150")]
    slope, intercept = _ols_trend(values)
    assert slope == Decimal("10")
    assert intercept == Decimal("100")


def test_ols_trend_is_zero_slope_for_a_perfectly_flat_series():
    values = [Decimal("50")] * 6
    slope, intercept = _ols_trend(values)
    assert slope == Decimal("0")
    assert intercept == Decimal("50")
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/test_analytics_forecast_engine.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.analytics.forecast_engine'`

**Step 3: Write minimal implementation**
```python
# backend/app/analytics/forecast_engine.py
import calendar
import math
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, ROUND_HALF_UP

# Formulas documented in docs/decisions/ADR-0012-forecast-engine.md (M4-1's literal acceptance
# criterion: "intervalo nunca omitido na UI" — confidence_low/confidence_high are always computed
# and returned together with predicted_value, never independently; see the DB-level CHECK/NOT
# NULL constraints in migration 0037 for the enforcement that makes omitting them impossible).

_VALUE_SCALE = Decimal("0.001")


@dataclass
class MonthlyObservation:
    period: str  # "YYYY-MM"
    value: Decimal


@dataclass
class ForecastPoint:
    period_start: date
    period_end: date
    predicted_value: Decimal
    confidence_low: Decimal
    confidence_high: Decimal


def _ols_trend(values: list[Decimal]) -> tuple[Decimal, Decimal]:
    """Ordinary least squares slope/intercept of `values` against their own index (0, 1, 2, ...).
    Pure Decimal arithmetic — no numpy/scikit-learn dependency (see ADR-0012)."""
    n = len(values)
    xs = [Decimal(i) for i in range(n)]
    sum_x = sum(xs, Decimal("0"))
    sum_y = sum(values, Decimal("0"))
    sum_xy = sum((x * y for x, y in zip(xs, values)), Decimal("0"))
    sum_xx = sum((x * x for x in xs), Decimal("0"))
    denom = n * sum_xx - sum_x * sum_x
    slope = (n * sum_xy - sum_x * sum_y) / denom if denom != 0 else Decimal("0")
    intercept = (sum_y - slope * sum_x) / n
    return slope, intercept
```

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/test_analytics_forecast_engine.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add MonthlyObservation/ForecastPoint dataclasses and _ols_trend helper"`

---

### Task 7: `_seasonal_offsets`

**Files:**
- Modify: `backend/app/analytics/forecast_engine.py`
- Test: `backend/tests/test_analytics_forecast_engine.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_analytics_forecast_engine.py (append)
from app.analytics.forecast_engine import _seasonal_offsets


def test_seasonal_offsets_isolates_a_single_months_deviation_from_a_flat_trend():
    periods = [f"2025-{m:02d}" for m in range(1, 13)]
    trend_fitted = [Decimal("100")] * 12
    values = [Decimal("120") if m == 12 else Decimal("100") for m in range(1, 13)]
    offsets = _seasonal_offsets(periods, trend_fitted, values)
    assert offsets[12] == Decimal("20")
    assert offsets[1] == Decimal("0")


def test_seasonal_offsets_averages_multiple_occurrences_of_the_same_calendar_month():
    periods = ["2024-12", "2025-12"]
    trend_fitted = [Decimal("100"), Decimal("110")]
    values = [Decimal("130"), Decimal("120")]  # residuals: 30, 10 -> average 20
    offsets = _seasonal_offsets(periods, trend_fitted, values)
    assert offsets[12] == Decimal("20")
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/test_analytics_forecast_engine.py -q`
Expected: FAIL with `ImportError: cannot import name '_seasonal_offsets'`

**Step 3: Write minimal implementation**
```python
# backend/app/analytics/forecast_engine.py (append)
def _seasonal_offsets(
    periods: list[str], trend_fitted: list[Decimal], values: list[Decimal],
) -> dict[int, Decimal]:
    """Average residual (actual - trend) per calendar month-of-year (1-12) — the additive
    seasonal component. A calendar month with zero historical occurrences simply has no entry;
    callers treat a missing key as a zero seasonal effect, never a guessed one."""
    residuals_by_month: dict[int, list[Decimal]] = {}
    for period, fitted, actual in zip(periods, trend_fitted, values):
        month_num = int(period[5:7])
        residuals_by_month.setdefault(month_num, []).append(actual - fitted)
    return {
        month_num: sum(residuals, Decimal("0")) / len(residuals)
        for month_num, residuals in residuals_by_month.items()
    }
```

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/test_analytics_forecast_engine.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add _seasonal_offsets month-of-year decomposition helper"`

---

### Task 8: `forecast_monthly_series` (capstone: trend + seasonal + confidence interval)

**Files:**
- Modify: `backend/app/analytics/forecast_engine.py`
- Test: `backend/tests/test_analytics_forecast_engine.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_analytics_forecast_engine.py (append)
from app.analytics.forecast_engine import forecast_monthly_series


def test_forecast_monthly_series_extrapolates_a_perfect_linear_trend_with_zero_width_interval():
    periods = [f"2025-{m:02d}" for m in range(1, 7)]
    values = [Decimal(v) for v in ("100", "110", "120", "130", "140", "150")]
    history = [MonthlyObservation(period=p, value=v) for p, v in zip(periods, values)]

    points = forecast_monthly_series(history, 1)

    assert len(points) == 1
    point = points[0]
    assert point.period_start.isoformat() == "2025-07-01"
    assert point.predicted_value == Decimal("160.000")
    # Zero residual noise in a perfectly linear series -> a zero-width band, not an omitted one.
    assert point.confidence_low == Decimal("160.000")
    assert point.confidence_high == Decimal("160.000")


def test_forecast_monthly_series_returns_empty_list_below_minimum_history():
    periods = [f"2025-{m:02d}" for m in range(1, 6)]  # only 5 months
    history = [MonthlyObservation(period=p, value=Decimal("100")) for p in periods]
    assert forecast_monthly_series(history, 3) == []


def test_forecast_monthly_series_confidence_band_is_present_and_properly_ordered_for_noisy_history():
    periods = [f"2025-{m:02d}" for m in range(1, 7)]
    values = [Decimal(v) for v in ("100", "108", "99", "115", "104", "112")]
    history = [MonthlyObservation(period=p, value=v) for p, v in zip(periods, values)]

    points = forecast_monthly_series(history, 1)

    assert len(points) == 1
    point = points[0]
    assert point.confidence_low is not None and point.confidence_high is not None
    assert point.confidence_low < point.predicted_value < point.confidence_high


def test_forecast_monthly_series_projects_a_higher_value_for_a_historically_seasonal_month():
    periods, values = [], []
    for year in (2024, 2025):
        for month in range(1, 13):
            periods.append(f"{year}-{month:02d}")
            values.append(Decimal("120") if month == 12 else Decimal("100"))
    history = [MonthlyObservation(period=p, value=v) for p, v in zip(periods, values)]

    points = forecast_monthly_series(history, 12)  # 2026-01 .. 2026-12

    by_month = {p.period_start.month: p for p in points}
    assert by_month[12].predicted_value > by_month[1].predicted_value + Decimal("10")
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/test_analytics_forecast_engine.py -q`
Expected: FAIL with `ImportError: cannot import name 'forecast_monthly_series'`

**Step 3: Write minimal implementation**
```python
# backend/app/analytics/forecast_engine.py (append)
_MIN_HISTORY_MONTHS = 6
_CONFIDENCE_Z = Decimal("1.96")  # ~95% two-sided interval around the fitted trend+seasonal value
FORECAST_METHODOLOGY_VERSION = "linear_seasonal.v1"


def _month_end(period_start: date) -> date:
    last_day = calendar.monthrange(period_start.year, period_start.month)[1]
    return date(period_start.year, period_start.month, last_day)


def _period_bounds(label: str) -> tuple[date, date]:
    year, month = int(label[:4]), int(label[5:7])
    start = date(year, month, 1)
    return start, _month_end(start)


def _month_label_add(label: str, n: int) -> str:
    year, month = int(label[:4]), int(label[5:7])
    total = year * 12 + (month - 1) + n
    new_year, new_month = divmod(total, 12)
    return f"{new_year:04d}-{new_month + 1:02d}"


def forecast_monthly_series(
    history: list[MonthlyObservation], periods_ahead: int,
) -> list[ForecastPoint]:
    """M4-1: linear trend + additive month-of-year seasonal offset, with a ~95% confidence band
    from the in-sample residual standard error (ADR-0012). Never forecasts without at least
    `_MIN_HISTORY_MONTHS` of history — no opinion without enough data, the same discipline Fase 6's
    detectors established for their own trailing baselines. `confidence_low`/`confidence_high` are
    always computed together with `predicted_value` in the same return value — there is no code
    path that returns one without the other."""
    if len(history) < _MIN_HISTORY_MONTHS:
        return []

    ordered = sorted(history, key=lambda o: o.period)
    periods = [o.period for o in ordered]
    values = [o.value for o in ordered]
    n = len(values)

    slope, intercept = _ols_trend(values)
    trend_fitted = [intercept + slope * Decimal(i) for i in range(n)]
    seasonal = _seasonal_offsets(periods, trend_fitted, values)

    residuals = [
        values[i] - (trend_fitted[i] + seasonal.get(int(periods[i][5:7]), Decimal("0")))
        for i in range(n)
    ]
    variance = sum((r * r for r in residuals), Decimal("0")) / n
    rmse = Decimal(str(math.sqrt(float(variance)))) if variance > 0 else Decimal("0")
    half_width = (_CONFIDENCE_Z * rmse).quantize(_VALUE_SCALE, rounding=ROUND_HALF_UP)

    last_label = periods[-1]
    points: list[ForecastPoint] = []
    for step in range(1, periods_ahead + 1):
        label = _month_label_add(last_label, step)
        x = Decimal(n - 1 + step)
        month_num = int(label[5:7])
        predicted = (intercept + slope * x + seasonal.get(month_num, Decimal("0"))).quantize(
            _VALUE_SCALE, rounding=ROUND_HALF_UP)
        period_start, period_end = _period_bounds(label)
        points.append(ForecastPoint(
            period_start=period_start, period_end=period_end, predicted_value=predicted,
            confidence_low=(predicted - half_width).quantize(_VALUE_SCALE, rounding=ROUND_HALF_UP),
            confidence_high=(predicted + half_width).quantize(_VALUE_SCALE, rounding=ROUND_HALF_UP),
        ))
    return points
```

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/test_analytics_forecast_engine.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add forecast_monthly_series (trend + seasonal + confidence interval)"`

---

### Task 9: `aggregate_annual_forecast`

**Files:**
- Modify: `backend/app/analytics/forecast_engine.py`
- Test: `backend/tests/test_analytics_forecast_engine.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_analytics_forecast_engine.py (append)
import pytest
from datetime import date
from app.analytics.forecast_engine import aggregate_annual_forecast


def test_aggregate_annual_forecast_sums_values_and_propagates_confidence_as_root_sum_of_squares():
    monthly_points = [
        ForecastPoint(period_start=date(2026, m, 1), period_end=date(2026, m, 28),
                      predicted_value=Decimal("100"), confidence_low=Decimal("95"),
                      confidence_high=Decimal("105"))
        for m in range(1, 5)
    ]
    annual = aggregate_annual_forecast(monthly_points)
    assert annual.predicted_value == Decimal("400.000")
    assert annual.confidence_high == Decimal("410.000")
    assert annual.confidence_low == Decimal("390.000")
    assert annual.period_start == date(2026, 1, 1)
    assert annual.period_end == date(2026, 4, 28)


def test_aggregate_annual_forecast_rejects_an_empty_list():
    with pytest.raises(ValueError):
        aggregate_annual_forecast([])
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/test_analytics_forecast_engine.py -q`
Expected: FAIL with `ImportError: cannot import name 'aggregate_annual_forecast'`

**Step 3: Write minimal implementation**
```python
# backend/app/analytics/forecast_engine.py (append)
def aggregate_annual_forecast(monthly_points: list[ForecastPoint]) -> ForecastPoint:
    """M4-1's 'anual' horizon: sums the monthly predicted values, propagating the confidence band
    under a simplifying (documented in ADR-0012) independence assumption across months: the
    annual half-width is sqrt(sum of squared monthly half-widths), not a plain sum — this likely
    understates the true annual uncertainty if month-to-month errors are correlated (e.g. a
    persistent seasonal mis-estimate), a known, documented limitation, not an oversight. Never
    called with an empty list — callers only invoke it after `forecast_monthly_series` returned at
    least one point."""
    if not monthly_points:
        raise ValueError("cannot aggregate an empty list of monthly forecast points")
    predicted = sum((p.predicted_value for p in monthly_points), Decimal("0"))
    half_widths_sq = sum(
        ((p.confidence_high - p.predicted_value) ** 2 for p in monthly_points), Decimal("0")
    )
    half_width = Decimal(str(math.sqrt(float(half_widths_sq))))
    return ForecastPoint(
        period_start=monthly_points[0].period_start, period_end=monthly_points[-1].period_end,
        predicted_value=predicted.quantize(_VALUE_SCALE, rounding=ROUND_HALF_UP),
        confidence_low=(predicted - half_width).quantize(_VALUE_SCALE, rounding=ROUND_HALF_UP),
        confidence_high=(predicted + half_width).quantize(_VALUE_SCALE, rounding=ROUND_HALF_UP),
    )
```

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/test_analytics_forecast_engine.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add aggregate_annual_forecast"`

---

### Task 10: ADR-0012 — Forecast engine (deterministic trend+seasonal, not SARIMA/scikit-learn yet)

**Files:**
- Create: `docs/decisions/ADR-0012-forecast-engine.md`

**Step 1-4:** N/A (documentation task).

**Step 5: Write the ADR**
```markdown
# ADR-0012: Forecast engine is deterministic linear-trend + seasonal regression, not SARIMA/scikit-learn, in this phase

**Status:** Accepted
**Context:** `architecture.md` §7 lists "regressão/sazonal — ex.: SARIMA ou regressão com features
de calendário — com intervalo de confiança explícito" as the V1 Forecast Engine description, and
`backlog.md`'s M4-1 requires every forecast to carry an explicit confidence interval, never
omitted from the UI. `backend/requirements.txt` (checked live before this decision) has no numpy,
scikit-learn, or statsmodels — this codebase has never had a statistical-modeling dependency.
**Decision:** `forecast_monthly_series` (`app/analytics/forecast_engine.py`) is an ordinary least
squares linear trend over the month index, plus an additive month-of-year seasonal offset (the
average residual per calendar month), plus a confidence band of ±1.96×RMSE of the in-sample
residuals (~95%, a heuristic assuming roughly homoscedastic, normal-ish residuals — not a formally
validated prediction interval, and documented as such). It never forecasts with fewer than 6
months of history — no opinion without enough data, the same discipline Fase 6's anomaly
detectors established for their own trailing baselines. `aggregate_annual_forecast` sums the
monthly points and propagates their confidence bands as a root-sum-of-squares (an independence
assumption across months, also documented as a simplification, not a guarantee).
**Why not SARIMA/scikit-learn yet:** (1) it needs a new runtime dependency (statsmodels or
scikit-learn) this codebase has never carried; (2) a fitted ARIMA model's coefficients are
materially harder to audit "why this number" than a plain slope + a handful of seasonal offsets —
a regression from this codebase's own "regra de determinismo" (`architecture.md` §1); (3) most
importantly, no organization in this codebase yet has multi-year audited bill history to validate
a statistical model's actual out-of-sample error against — fitting SARIMA on a handful of
synthetic/early-customer months would overfit and produce a false sense of statistical rigor, the
exact same situation ADR-0009 faced for isolation forest in Fase 6.
**Consequences:** every `forecasts` row's `methodology_version` pins `"linear_seasonal.v1"`, so a
future `v2` (possibly SARIMA-based) can coexist with historical `v1` rows without silently
reinterpreting them. The confidence interval is honest about being a residual-based heuristic, not
a formally derived prediction interval — it should not be read as a calibrated probability.
**Revisit when:** enough real, multi-year audited `energy_bills` history exists per organization
to validate a SARIMA/scikit-learn model's out-of-sample error against this simple baseline — at
that point, add the dependency via its own ADR, run it alongside this engine, and only switch
`methodology_version` once it has been shown to actually be more accurate on live customer data,
not just in theory.
```

**Step 6: Commit**
`git commit -m "docs: add ADR-0012 for the forecast engine methodology and execution model"`

---

### Task 11: `forecast_scenario.py::apply_night_consumption_reduction`

**Files:**
- Create: `backend/app/analytics/forecast_scenario.py`
- Test: `backend/tests/test_analytics_forecast_scenario.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_analytics_forecast_scenario.py
from decimal import Decimal
from app.analytics.forecast_engine import MonthlyObservation
from app.analytics.forecast_scenario import apply_night_consumption_reduction


def test_apply_night_consumption_reduction_scales_down_months_with_a_known_night_share():
    history = [MonthlyObservation(period="2025-01", value=Decimal("1000.000"))]
    night_share = {"2025-01": Decimal("0.30")}
    adjusted = apply_night_consumption_reduction(history, night_share, Decimal("15"))
    assert adjusted[0].value == Decimal("955.000")  # 1000 * (1 - 0.30*0.15)


def test_apply_night_consumption_reduction_leaves_months_without_a_night_share_unchanged():
    history = [MonthlyObservation(period="2025-02", value=Decimal("500.000"))]
    adjusted = apply_night_consumption_reduction(history, {}, Decimal("15"))
    assert adjusted[0].value == Decimal("500.000")


def test_apply_night_consumption_reduction_is_a_no_op_at_zero_percent():
    history = [MonthlyObservation(period="2025-03", value=Decimal("200.000"))]
    adjusted = apply_night_consumption_reduction(
        history, {"2025-03": Decimal("0.50")}, Decimal("0"))
    assert adjusted[0].value == Decimal("200.000")


def test_apply_night_consumption_reduction_preserves_month_order_and_count():
    history = [
        MonthlyObservation(period="2025-01", value=Decimal("100.000")),
        MonthlyObservation(period="2025-02", value=Decimal("200.000")),
    ]
    adjusted = apply_night_consumption_reduction(history, {}, Decimal("10"))
    assert [o.period for o in adjusted] == ["2025-01", "2025-02"]
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/test_analytics_forecast_scenario.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.analytics.forecast_scenario'`

**Step 3: Write minimal implementation**
```python
# backend/app/analytics/forecast_scenario.py
from decimal import Decimal, ROUND_HALF_UP
from app.analytics.forecast_engine import MonthlyObservation

# M4-2: a scenario adjustment is applied to the BASE history before refitting, never to the
# fitted forecast points themselves — refitting on adjusted history keeps the seasonal/trend
# decomposition internally consistent with the adjusted numbers. Documented in
# docs/decisions/ADR-0013-scenario-simulation-model.md.

SCENARIO_NIGHT_REDUCTION_METHODOLOGY_VERSION = "night_consumption_reduction.v1"
_SCALE = Decimal("0.001")


def apply_night_consumption_reduction(
    history: list[MonthlyObservation],
    night_share_by_month: dict[str, Decimal],
    reduction_pct: Decimal,
) -> list[MonthlyObservation]:
    """Scales each historical month's total down by `night_share * reduction_pct`, where
    `night_share` is the fraction of that month's consumption that fell in night hours (reusing
    Fase 6's `night_hours_from_operating_hours` concept for what counts as "noturno", computed by
    the caller from real `meter_readings`). A month with no entry in `night_share_by_month` (no
    meter_readings available to compute it) is returned unchanged — no guessed adjustment, same
    discipline every other motor in this codebase applies to missing data."""
    adjusted: list[MonthlyObservation] = []
    for obs in history:
        share = night_share_by_month.get(obs.period)
        if share is None:
            adjusted.append(obs)
            continue
        factor = Decimal("1") - (share * reduction_pct / Decimal("100"))
        adjusted.append(MonthlyObservation(
            period=obs.period, value=(obs.value * factor).quantize(_SCALE, rounding=ROUND_HALF_UP)
        ))
    return adjusted
```

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/test_analytics_forecast_scenario.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add apply_night_consumption_reduction scenario adjustment"`

---

### Task 12: ADR-0013 — Scenario simulation model + parameter-persistence limitation

**Files:**
- Create: `docs/decisions/ADR-0013-scenario-simulation-model.md`

**Step 1-4:** N/A (documentation task).

**Step 5: Write the ADR**
```markdown
# ADR-0013: Scenario simulation model — scenario_id semantics, and why adjustment parameters aren't persisted

**Status:** Accepted
**Context:** M4-2 asks for a named scenario adjustment (backlog's own example: "e se a unidade X
reduzir consumo noturno em 15%?"), producing its own `forecasts` rows grouped by `scenario_id`,
never overwriting the base (`scenario_id IS NULL`). `data-model.md`'s `forecasts` schema
(unchanged by this plan, Assumption 2) has no jsonb/notes column to pack "what was simulated"
into, unlike `anomalies.assumptions`.
**Decision:** This phase ships exactly one adjustment type, `"night_consumption_reduction"`,
parameterized by `reduction_pct` (0-100). `POST /forecasts/simulate` (1) looks up the site's base
audited-bill history, exactly as the base-forecast job does; (2) computes each historical month's
night-hour consumption share from real `meter_readings`, reusing Fase 6's
`night_hours_from_operating_hours`; (3) calls `apply_night_consumption_reduction` to scale the
history down; (4) refits the exact same `forecast_monthly_series` engine over the adjusted
history; (5) persists the resulting points tagged with a freshly generated `scenario_id = uuid4()`
and `methodology_version = "night_consumption_reduction.v1"` — a fixed, algorithm-identifying
string, never parameterized with the actual `reduction_pct` used. That specific `reduction_pct`
is returned exactly once, in that same POST response, alongside the new rows.
**Why the parameter isn't persisted elsewhere:** the two honest options were (a) overload
`methodology_version` with structured data (e.g. embedding the percentage in the string),
defeating its purpose everywhere else in this codebase as a short algorithm-version tag, or (b)
add a new jsonb column to `forecasts` — a schema change beyond what this plan's own approved
`data-model.md` spec lists, which deserves its own explicit sign-off rather than being slipped in
silently inside this plan.
**Consequences:** `GET /forecasts?scenario_id=<uuid>` later returns that scenario's numeric rows
and its algorithm tag, but not the original `reduction_pct` — a user who navigates away from tela
16 without noting it down cannot recover "what exactly was simulated" from the stored data alone.
Tela 16 (`ScenarioSimulator`, Task 26) keeps the value in client-side component state for the
current session's display; it is not durable.
**Revisit when:** a tela needs to re-display "what was this scenario" from a stored `scenario_id`
alone, without the client having kept the original request — at that point, add a nullable jsonb
column to `forecasts` via a new migration (the same additive pattern `anomalies.assumptions`
already established), store `{"adjustment_type": ..., "reduction_pct": ...}` there, and update
this ADR.
```

**Step 6: Commit**
`git commit -m "docs: add ADR-0013 for the scenario simulation model"`

---

# Part C — Job function, CLI wrapper, and backend routes

### Task 13: `app/jobs/forecast_generation.py::run_forecast_generation_for_organization`

**Files:**
- Create: `backend/app/jobs/forecast_generation.py`
- Test: `backend/tests/integration/test_run_forecast_generation_job.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_run_forecast_generation_job.py
import uuid
import pytest
from sqlalchemy import select, text
from app.db import tenant_scoped_session
from app.jobs.forecast_generation import run_forecast_generation_for_organization
from app.models.forecast import Forecast


async def _seed_site_with_monthly_bills(org_id: str, months: list[tuple[str, str, str]]) -> str:
    """months: list of (reference_month 'YYYY-MM-01', total_amount, total_consumption)."""
    async for session in tenant_scoped_session(org_id):
        site_id = (await session.execute(text(
            "INSERT INTO sites (organization_id, name, area_m2) VALUES (:o, 'Forecast Site', 100) "
            "RETURNING id"), {"o": org_id})).scalar()
        ua_id = (await session.execute(text(
            "INSERT INTO utility_accounts (organization_id, site_id, utility_provider_name, "
            "account_number) VALUES (:o, :s, 'Prov', :a) RETURNING id"),
            {"o": org_id, "s": site_id, "a": f"ACC-{uuid.uuid4()}"})).scalar()
        ds_id = (await session.execute(text(
            "INSERT INTO data_sources (organization_id, type, name) VALUES "
            "(:o, 'spreadsheet', 'forecast-seed') RETURNING id"), {"o": org_id})).scalar()
        batch_id = (await session.execute(text(
            "INSERT INTO ingestion_batches (organization_id, data_source_id, status) "
            "VALUES (:o, :d, 'succeeded') RETURNING id"), {"o": org_id, "d": ds_id})).scalar()
        file_id = (await session.execute(text(
            "INSERT INTO files (organization_id, bucket_key, original_filename, mime_type, "
            "size_bytes, purpose) VALUES (:o, 'k', 'f.csv', 'text/csv', 10, 'bill_source') "
            "RETURNING id"), {"o": org_id})).scalar()
        for ref_month, amount, consumption in months:
            await session.execute(text(
                "INSERT INTO energy_bills (organization_id, utility_account_id, "
                "ingestion_batch_id, reference_month, issue_date, total_amount, "
                "total_consumption, source_file_id, status) VALUES "
                "(:o, :u, :b, :rm, :rm, :amt, :cons, :f, 'audited')"),
                {"o": org_id, "u": ua_id, "b": batch_id, "f": file_id, "rm": ref_month,
                 "amt": amount, "cons": consumption})
        await session.commit()
    return str(site_id)


@pytest.mark.asyncio
async def test_job_persists_monthly_and_annual_forecasts_for_a_fresh_organization():
    org_id = None
    async for session in tenant_scoped_session(None):
        org_id = str((await session.execute(text(
            f"INSERT INTO organizations (name) VALUES ('Forecast Job Org {uuid.uuid4()}') "
            "RETURNING id"))).scalar())
        await session.commit()

    months = [(f"2025-{m:02d}-01", str(100 + m * 10), str(1000 + m * 100)) for m in range(1, 7)]
    site_id = await _seed_site_with_monthly_bills(org_id, months)

    created = await run_forecast_generation_for_organization(org_id)
    assert created >= 1

    async for session in tenant_scoped_session(org_id):
        rows = (await session.execute(
            select(Forecast).where(Forecast.site_id == site_id)
        )).scalars().all()
    assert any(f.metric == "consumption" and f.horizon == "monthly" for f in rows)
    assert any(f.metric == "consumption" and f.horizon == "annual" for f in rows)
    assert any(f.metric == "cost" and f.horizon == "monthly" for f in rows)
    assert all(str(f.site_id) == site_id for f in rows)
    assert all(f.confidence_low is not None and f.confidence_high is not None for f in rows)
    assert all(f.scenario_id is None for f in rows)


@pytest.mark.asyncio
async def test_job_produces_no_demand_forecast_for_a_site_with_no_demand_readings():
    org_id = None
    async for session in tenant_scoped_session(None):
        org_id = str((await session.execute(text(
            f"INSERT INTO organizations (name) VALUES ('Forecast No Demand Org {uuid.uuid4()}') "
            "RETURNING id"))).scalar())
        await session.commit()
    months = [(f"2025-{m:02d}-01", str(100 + m * 10), str(1000 + m * 100)) for m in range(1, 7)]
    site_id = await _seed_site_with_monthly_bills(org_id, months)

    await run_forecast_generation_for_organization(org_id)

    async for session in tenant_scoped_session(org_id):
        rows = (await session.execute(
            select(Forecast).where(Forecast.site_id == site_id, Forecast.metric == "demand")
        )).scalars().all()
    assert rows == []  # no meter_readings with reading_type='demand' -> no opinion, not a guess


@pytest.mark.asyncio
async def test_job_replaces_base_rows_instead_of_duplicating_them_on_a_second_run():
    org_id = None
    async for session in tenant_scoped_session(None):
        org_id = str((await session.execute(text(
            f"INSERT INTO organizations (name) VALUES ('Forecast Job Replace Org {uuid.uuid4()}') "
            "RETURNING id"))).scalar())
        await session.commit()
    months = [(f"2025-{m:02d}-01", str(100 + m * 10), str(1000 + m * 100)) for m in range(1, 7)]
    site_id = await _seed_site_with_monthly_bills(org_id, months)

    first_count = await run_forecast_generation_for_organization(org_id)
    second_count = await run_forecast_generation_for_organization(org_id)
    assert first_count == second_count  # same inputs -> same number of rows recomputed, not doubled

    async for session in tenant_scoped_session(org_id):
        rows = (await session.execute(
            select(Forecast).where(Forecast.site_id == site_id, Forecast.metric == "consumption",
                                     Forecast.horizon == "monthly")
        )).scalars().all()
    assert len(rows) == 6  # FORECAST_HORIZON_MONTHS, not 12 (which would mean duplication)
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_run_forecast_generation_job.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.jobs.forecast_generation'`

**Step 3: Write minimal implementation**
```python
# backend/app/jobs/forecast_generation.py
import uuid
from sqlalchemy import delete, func, select
from app.analytics.forecast_engine import (
    FORECAST_METHODOLOGY_VERSION, MonthlyObservation, aggregate_annual_forecast,
    forecast_monthly_series,
)
from app.db import tenant_scoped_session
from app.models.energy_bill import EnergyBill
from app.models.forecast import Forecast
from app.models.meter import Meter
from app.models.meter_reading import MeterReading
from app.models.site import Site
from app.models.utility_account import UtilityAccount

FORECAST_HORIZON_MONTHS = 6


async def audited_monthly_history(session, organization_id, site_id, metric: str) -> list[MonthlyObservation]:
    """M4-1's historical basis: ONLY audited energy_bills (never 'imported'/'under_review'/
    'disputed'/'paid'), mirroring `routes_dashboard.py::_audited_consumption_by_month`'s own
    `EnergyBill.status == "audited"` filter exactly — the same AUDITED-only discipline Fase 4/5
    established. Public (no leading underscore): also reused directly by
    `routes_forecasts.py::simulate_forecast` (Task 19) to build the base history a scenario
    adjusts, so both the job and the route always agree on what "history" means."""
    column = EnergyBill.total_consumption if metric == "consumption" else EnergyBill.total_amount
    # NOTE: build the to_char() expression ONCE and reuse it in both SELECT and GROUP BY — building
    # it twice makes PostgreSQL treat them as two different expressions and reject the query with
    # "column ... must appear in the GROUP BY clause" (the exact bug routes_dashboard.py's own
    # comment documents for _audited_consumption_by_month).
    month_label = func.to_char(EnergyBill.reference_month, "YYYY-MM")
    rows = (await session.execute(
        select(month_label, func.sum(column))
        .join(UtilityAccount, UtilityAccount.id == EnergyBill.utility_account_id)
        .where(
            UtilityAccount.site_id == site_id,
            EnergyBill.organization_id == organization_id,
            EnergyBill.status == "audited",
        )
        .group_by(month_label)
    )).all()
    return [MonthlyObservation(period=label, value=total) for label, total in rows]


async def demand_monthly_history(session, site_id) -> list[MonthlyObservation]:
    """M4-3's historical basis: the monthly MAX of `meter_readings` rows with
    `reading_type = 'demand'` (kW) for this site's meters — never derived from `energy_bills`,
    which carries no per-period peak-kW figure in this schema. A site with zero demand-type
    readings yet (bill-only sites, per M8-4) simply has no demand history — no opinion, not a
    guess."""
    month_label = func.to_char(MeterReading.ts, "YYYY-MM")
    rows = (await session.execute(
        select(month_label, func.max(MeterReading.value))
        .join(Meter, Meter.id == MeterReading.meter_id)
        .where(Meter.site_id == site_id, MeterReading.reading_type == "demand")
        .group_by(month_label)
    )).all()
    return [MonthlyObservation(period=label, value=total) for label, total in rows]


async def _replace_base_forecast(
    session, organization_id: str, site_id, metric: str, horizon: str, points,
) -> int:
    """Base forecasts (scenario_id IS NULL) are recomputed outputs, not append-only events like
    anomalies: each run replaces the previous base rows for this exact (site, metric, horizon)
    with freshly computed ones. The `scenario_id.is_(None)` filter below is M4-2's 'não sobrescreve
    a previsão base' guarantee in its *other* direction: regenerating the base must never disturb
    a scenario's own rows for this site (see Task 20's test for the matching proof in the
    simulate-route direction)."""
    await session.execute(delete(Forecast).where(
        Forecast.site_id == site_id, Forecast.metric == metric, Forecast.horizon == horizon,
        Forecast.scenario_id.is_(None),
    ))
    for p in points:
        session.add(Forecast(
            organization_id=uuid.UUID(organization_id), site_id=site_id, metric=metric,
            horizon=horizon, period_start=p.period_start, period_end=p.period_end,
            predicted_value=p.predicted_value, confidence_low=p.confidence_low,
            confidence_high=p.confidence_high, methodology_version=FORECAST_METHODOLOGY_VERSION,
            scenario_id=None,
        ))
    return len(points)


async def run_forecast_generation_for_organization(organization_id: str) -> int:
    """M4-1/M4-3 end to end for one organization: for every site, (re)computes monthly+annual
    consumption/cost forecasts from audited bill history, and a monthly-only peak-demand forecast
    from meter_readings — persisting each as base (`scenario_id IS NULL`) `forecasts` rows through
    `tenant_scoped_session` (RLS-enforced, same as every other job/route in this codebase).
    Returns the number of rows written in this run."""
    created = 0
    async for session in tenant_scoped_session(organization_id):
        sites = (await session.execute(
            select(Site).where(Site.organization_id == organization_id)
        )).scalars().all()

        for site in sites:
            for metric in ("consumption", "cost"):
                history = await audited_monthly_history(session, organization_id, site.id, metric)
                monthly_points = forecast_monthly_series(history, FORECAST_HORIZON_MONTHS)
                if not monthly_points:
                    continue
                created += await _replace_base_forecast(
                    session, organization_id, site.id, metric, "monthly", monthly_points)
                annual_point = aggregate_annual_forecast(monthly_points)
                created += await _replace_base_forecast(
                    session, organization_id, site.id, metric, "annual", [annual_point])

            demand_history = await demand_monthly_history(session, site.id)
            demand_points = forecast_monthly_series(demand_history, FORECAST_HORIZON_MONTHS)
            if demand_points:
                # Monthly horizon only (ADR-0014): a peak kW is never summed across months, so
                # aggregate_annual_forecast (built for summable metrics) is never applied here.
                created += await _replace_base_forecast(
                    session, organization_id, site.id, "demand", "monthly", demand_points)

        await session.commit()
    return created
```

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/integration/test_run_forecast_generation_job.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add run_forecast_generation_for_organization job function"`

---

### Task 14: `scripts/run_forecast_generation.py` CLI wrapper

**Files:**
- Create: `backend/scripts/run_forecast_generation.py`

**Step 1-4:** No new logic to unit-test here — `run_forecast_generation_for_organization`
(Task 13) already has full integration-test coverage; this is a thin CLI wrapper with zero
branching of its own, exactly mirroring `scripts/run_anomaly_detection.py`'s relationship to
`app/jobs/anomaly_detection.py`. Verified by manual run instead of a dedicated test file.

**Step 5: Write the script**
```python
# backend/scripts/run_forecast_generation.py
import argparse
import asyncio
from sqlalchemy import select
from app.db import AsyncSessionLocal
from app.jobs.forecast_generation import run_forecast_generation_for_organization
from app.models.organization import Organization


async def main(organization_id: str | None) -> None:
    if organization_id is not None:
        org_ids = [organization_id]
    else:
        async with AsyncSessionLocal() as session:
            org_ids = [str(o.id) for o in (await session.execute(select(Organization))).scalars().all()]

    total = 0
    for org_id in org_ids:
        total += await run_forecast_generation_for_organization(org_id)
    print(f"Forecast generation complete: {total} forecast rows written across {len(org_ids)} organization(s).")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run the M4-1/M4-3 forecast generation engine.")
    parser.add_argument("--organization-id", default=None,
                         help="Run for a single organization; omit to run for every organization.")
    args = parser.parse_args()
    asyncio.run(main(args.organization_id))
```

**Manual verification:**
```bash
cd backend
VOLTAI_DATABASE_URL=postgresql+asyncpg://voltai:voltai@localhost:5432/voltai python scripts/seed.py
VOLTAI_DATABASE_URL=postgresql+asyncpg://voltai:voltai@localhost:5432/voltai python scripts/run_forecast_generation.py
```
Expected: prints `Forecast generation complete: 0 forecast rows written across 1 organization(s).`
for a freshly seeded demo org with no audited bills/meter readings yet — zero forecasts, no crash
(the empty-data case is a normal, expected outcome, not a failure).

**Step 6: Commit**
`git commit -m "feat: add scripts/run_forecast_generation.py CLI wrapper"`

---

### Task 15: ADR-0014 — Peak-demand variant + Energy Monitor/alerting scope boundary

**Files:**
- Create: `docs/decisions/ADR-0014-peak-demand-scope-boundary.md`

**Step 1-4:** N/A (documentation task).

**Step 5: Write the ADR**
```markdown
# ADR-0014: Peak-demand forecast variant — Energy Monitor wiring and contracted-demand alerts are out of scope this phase

**Status:** Accepted
**Context:** M4-3 asks for a peak-demand estimate "usado por Energy Monitor e por alertas de
ultrapassagem de demanda contratada." Energy Monitor (tela 12) already exists (Fase 5, as
`/dashboard/[siteId]` + `ConsumptionChart`/`SiteKpiPanel`/`EquipmentConsumptionList`). A live grep
of `backend/app` for `notification`/`alert` (run before writing this ADR) returns zero hits: no
notification/alert infrastructure exists anywhere in this codebase yet — Módulo 9/Notification
Center is Fase 11, which has not run. `sites.authorized_demand_kw` (the "demanda contratada") has
existed in the schema since Fase 3.
**Decision:** M4-3 ships a `metric='demand'` forecast variant — `forecast_monthly_series` run over
the monthly peak kW from `meter_readings` where `reading_type='demand'` — exposed via
`GET /forecasts?site_id=...&metric=demand`, monthly horizon only (an annual "peak" would be a max,
not a sum, so `aggregate_annual_forecast`, built for summable metrics, is never applied to this
metric; a future "annual peak" is `max(monthly_points, key=lambda p: p.predicted_value)`, not a
new aggregator). This phase does **not** modify any Energy Monitor file (`ConsumptionChart.tsx`,
`SiteKpiPanel.tsx`, `EquipmentConsumptionList.tsx`, `routes_dashboard.py`) and does **not** build
any alerting mechanism. Unlike Fase 6 Task 35's disabled "criar recomendação" stub (which stubs a
link *from* an existing tela *to* a module that will exist later), there is no tela here asking for
a widget yet, so there is nothing to stub: M4-3's criterion is satisfied by the route and its
confidence-bounded numbers being available for a future phase to wire up, not by a placeholder UI
element in this one.
**Consequences:** any caller of `GET /forecasts?metric=demand` can compare a site's
`confidence_high` against its own `sites.authorized_demand_kw` today, client-side, even though no
screen does this automatically yet.
**Revisit when:** Módulo 9 (Notification Center, Fase 11) exists — add a rule/job comparing each
new demand forecast's `confidence_high` against `sites.authorized_demand_kw` and raising a
notification when exceeded; and/or Energy Monitor's tela 12 gets a dedicated "demanda de pico
prevista" widget consuming this route directly.
```

**Step 6: Commit**
`git commit -m "docs: add ADR-0014 for the peak-demand scope boundary"`

---

### Task 16: `GET /forecasts` — happy path + router wiring (+ hard "bounds never null" test)

**Files:**
- Create: `backend/app/api/routes_forecasts.py`
- Modify: `backend/app/main.py`
- Test: `backend/tests/integration/test_forecasts_list_route.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_forecasts_list_route.py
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


async def _insert_forecast(org_id: str, **overrides) -> str:
    defaults = {
        "metric": "consumption", "horizon": "monthly", "period_start": "2026-01-01",
        "period_end": "2026-01-31", "predicted_value": "1000.000", "confidence_low": "900.000",
        "confidence_high": "1100.000", "methodology_version": "linear_seasonal.v1",
        "scenario_id": None,
    }
    defaults.update(overrides)
    async for session in tenant_scoped_session(org_id):
        site_id = (await session.execute(text(
            "INSERT INTO sites (organization_id, name, area_m2) VALUES "
            "(:o, 'Forecast List Site', 100) RETURNING id"), {"o": org_id})).scalar()
        forecast_id = (await session.execute(text(
            "INSERT INTO forecasts (organization_id, site_id, metric, horizon, period_start, "
            "period_end, predicted_value, confidence_low, confidence_high, methodology_version, "
            "scenario_id) VALUES (:o, :s, :metric, :horizon, :period_start, :period_end, "
            ":predicted_value, :confidence_low, :confidence_high, :methodology_version, "
            ":scenario_id) RETURNING id"), {"o": org_id, "s": site_id, **defaults})).scalar()
        await session.commit()
    return str(forecast_id)


@pytest.mark.asyncio
async def test_list_forecasts_returns_a_just_inserted_base_forecast(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    forecast_id = await _insert_forecast(org_id)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/forecasts", cookies={COOKIE_NAME: cookie})

    assert resp.status_code == 200
    body = resp.json()
    assert body["is_empty"] is False
    ids = {f["id"] for f in body["forecasts"]}
    assert forecast_id in ids  # scoped to this specific inserted row, not an org-wide count


@pytest.mark.asyncio
async def test_list_forecasts_never_returns_a_null_confidence_bound(monkeypatch):
    # M4-1's hard acceptance criterion, asserted again at the HTTP response layer (the DB-level
    # NOT NULL/CHECK constraints from migration 0037 are what actually makes this impossible to
    # violate; this test is the defense-in-depth proof at the boundary the UI actually consumes).
    cookie, org_id = await _admin_cookie(monkeypatch)
    forecast_id = await _insert_forecast(org_id)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/forecasts", cookies={COOKIE_NAME: cookie})

    matching = [f for f in resp.json()["forecasts"] if f["id"] == forecast_id][0]
    assert matching["confidence_low"] is not None
    assert matching["confidence_high"] is not None
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_forecasts_list_route.py -q`
Expected: FAIL with `404 Not Found` (route doesn't exist yet).

**Step 3: Write minimal implementation**
```python
# backend/app/api/routes_forecasts.py
import uuid
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.auth.dependencies import require_permission
from app.db import get_db_for_session
from app.models.forecast import Forecast
from app.models.site import Site

router = APIRouter(tags=["forecasts"])


def _forecast_to_dict(f: Forecast) -> dict:
    return {
        "id": str(f.id), "organization_id": str(f.organization_id), "site_id": str(f.site_id),
        "metric": f.metric, "horizon": f.horizon,
        "period_start": f.period_start.isoformat(), "period_end": f.period_end.isoformat(),
        "predicted_value": str(f.predicted_value),
        "confidence_low": str(f.confidence_low), "confidence_high": str(f.confidence_high),
        "methodology_version": f.methodology_version,
        "scenario_id": str(f.scenario_id) if f.scenario_id else None,
        "generated_at": f.generated_at.isoformat(),
    }


async def _get_site_or_404(db: AsyncSession, organization_id: uuid.UUID, site_id: uuid.UUID) -> Site:
    site = (await db.execute(
        select(Site).where(Site.id == site_id, Site.organization_id == organization_id)
    )).scalar_one_or_none()
    if site is None:
        raise HTTPException(status_code=404, detail="site not found")
    return site


@router.get("/forecasts")
async def list_forecasts(
    site_id: uuid.UUID | None = None, metric: str | None = None, horizon: str | None = None,
    scenario_id: uuid.UUID | None = None,
    session: dict = Depends(require_permission("forecasts.read")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    query = select(Forecast).where(Forecast.organization_id == organization_id)
    if site_id is not None:
        query = query.where(Forecast.site_id == site_id)
    if metric is not None:
        query = query.where(Forecast.metric == metric)
    if horizon is not None:
        query = query.where(Forecast.horizon == horizon)
    # No `scenario_id` given -> base forecasts only (scenario_id IS NULL). There is no "all
    # scenarios mixed with base" mode in this phase (ADR-0013): pass the exact scenario_id
    # returned once by POST /forecasts/simulate to retrieve that scenario's own rows.
    if scenario_id is not None:
        query = query.where(Forecast.scenario_id == scenario_id)
    else:
        query = query.where(Forecast.scenario_id.is_(None))
    rows = (await db.execute(query.order_by(Forecast.period_start))).scalars().all()
    if not rows:
        return {"is_empty": True, "forecasts": []}
    return {"is_empty": False, "forecasts": [_forecast_to_dict(f) for f in rows]}
```
```python
# backend/app/main.py (modify)
from app.api.routes_forecasts import router as forecasts_router
# ... (inside create_app, alongside the other application.include_router(...) calls)
application.include_router(forecasts_router)
```

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/integration/test_forecasts_list_route.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add GET /forecasts list route"`

---

### Task 17: `GET /forecasts` — filters (site_id/metric/horizon) + base-only default semantics

**Files:**
- Test: `backend/tests/integration/test_forecasts_list_route.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_forecasts_list_route.py (append)
import uuid


@pytest.mark.asyncio
async def test_list_forecasts_filters_by_metric_and_horizon(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    consumption_id = await _insert_forecast(org_id, metric="consumption")
    cost_id = await _insert_forecast(org_id, metric="cost")
    annual_id = await _insert_forecast(org_id, metric="consumption", horizon="annual",
                                        period_start="2026-01-01", period_end="2026-12-31")

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        by_metric = await client.get("/forecasts?metric=cost", cookies={COOKIE_NAME: cookie})
        by_horizon = await client.get("/forecasts?horizon=annual", cookies={COOKIE_NAME: cookie})

    metric_ids = {f["id"] for f in by_metric.json()["forecasts"]}
    assert cost_id in metric_ids and consumption_id not in metric_ids

    horizon_ids = {f["id"] for f in by_horizon.json()["forecasts"]}
    assert annual_id in horizon_ids and consumption_id not in horizon_ids


@pytest.mark.asyncio
async def test_list_forecasts_without_scenario_id_returns_only_base_rows(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    base_id = await _insert_forecast(org_id)
    scenario_id = str(uuid.uuid4())
    scenario_row_id = await _insert_forecast(
        org_id, scenario_id=scenario_id, methodology_version="night_consumption_reduction.v1")

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        default_resp = await client.get("/forecasts", cookies={COOKIE_NAME: cookie})
        scenario_resp = await client.get(
            f"/forecasts?scenario_id={scenario_id}", cookies={COOKIE_NAME: cookie})

    default_ids = {f["id"] for f in default_resp.json()["forecasts"]}
    assert base_id in default_ids and scenario_row_id not in default_ids

    scenario_ids = {f["id"] for f in scenario_resp.json()["forecasts"]}
    assert scenario_row_id in scenario_ids and base_id not in scenario_ids
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_forecasts_list_route.py -q`
Expected: this should already PASS, since Task 16's route already implements all these filters —
run it once to confirm; any failure here is a real route bug, not a missing feature.

**Step 3: No production code change** — Task 16's route already implements every filter exercised
here; this task only proves it with multi-row, multi-filter assertions.

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/integration/test_forecasts_list_route.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "test: cover GET /forecasts metric/horizon filters and base-only default semantics"`

---

### Task 18: `GET /forecasts` — empty-state (fresh organization)

**Files:**
- Test: `backend/tests/integration/test_forecasts_list_route.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_forecasts_list_route.py (append)
from app.models.organization import Organization
from app.models.role import Role
from app.models.permission import Permission
from app.models.role_permission import RolePermission


@pytest.mark.asyncio
async def test_list_forecasts_is_empty_for_a_fresh_organization_with_zero_forecasts(monkeypatch):
    # Deliberately NOT the shared demo org (see this plan's conventions note) — an is_empty
    # assertion must never depend on no other test having touched the shared org first.
    suffix = uuid.uuid4()
    async with AsyncSessionLocal() as session:
        org = Organization(name=f"Forecasts Empty Org {suffix}")
        session.add(org)
        await session.flush()
        role = Role(organization_id=org.id, name="forecasts_empty_role", is_system_role=False)
        session.add(role)
        await session.flush()
        forecasts_read = (await session.execute(
            select(Permission).where(Permission.code == "forecasts.read"))).scalar_one()
        session.add(RolePermission(role_id=role.id, permission_id=forecasts_read.id))
        user = User(email=f"forecasts-empty-{suffix}@test.local")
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
        resp = await client.get("/forecasts", cookies={COOKIE_NAME: cookie})

    assert resp.json() == {"is_empty": True, "forecasts": []}
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_forecasts_list_route.py -q`
Expected: this should already PASS, since Task 16's route already returns the empty-state shape —
run it once to confirm; if it fails, the bug is in fixture setup, not the route.

**Step 3: No production code change** — confirms the existing empty-state branch with a properly
isolated fresh org, per this plan's conventions note.

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/integration/test_forecasts_list_route.py -q`
Expected: PASS (all tests in this file)

**Step 5: Commit**
`git commit -m "test: cover GET /forecasts empty-state with a freshly-created organization"`

---

### Task 19: `POST /forecasts/simulate`

**Files:**
- Modify: `backend/app/api/routes_forecasts.py`
- Test: `backend/tests/integration/test_forecasts_simulate_route.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_forecasts_simulate_route.py
import uuid
from datetime import datetime, timezone
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from app.main import app
from app.auth.cookies import COOKIE_NAME
from app.db import tenant_scoped_session
from tests.integration.test_forecasts_list_route import _admin_cookie


async def _seed_site_with_bills_and_readings(org_id: str) -> str:
    async for session in tenant_scoped_session(org_id):
        site_id = (await session.execute(text(
            "INSERT INTO sites (organization_id, name, area_m2) VALUES (:o, 'Scenario Site', 100) "
            "RETURNING id"), {"o": org_id})).scalar()
        ua_id = (await session.execute(text(
            "INSERT INTO utility_accounts (organization_id, site_id, utility_provider_name, "
            "account_number) VALUES (:o, :s, 'Prov', :a) RETURNING id"),
            {"o": org_id, "s": site_id, "a": f"ACC-{uuid.uuid4()}"})).scalar()
        meter_id = (await session.execute(text(
            "INSERT INTO meters (organization_id, site_id, serial_number) VALUES "
            "(:o, :s, 'MTR-SCN') RETURNING id"), {"o": org_id, "s": site_id})).scalar()
        ds_id = (await session.execute(text(
            "INSERT INTO data_sources (organization_id, type, name) VALUES "
            "(:o, 'spreadsheet', 'scenario-seed') RETURNING id"), {"o": org_id})).scalar()
        batch_id = (await session.execute(text(
            "INSERT INTO ingestion_batches (organization_id, data_source_id, status) "
            "VALUES (:o, :d, 'succeeded') RETURNING id"), {"o": org_id, "d": ds_id})).scalar()
        file_id = (await session.execute(text(
            "INSERT INTO files (organization_id, bucket_key, original_filename, mime_type, "
            "size_bytes, purpose) VALUES (:o, 'k', 'f.csv', 'text/csv', 10, 'bill_source') "
            "RETURNING id"), {"o": org_id})).scalar()

        for m in range(1, 7):
            ref_month = f"2025-{m:02d}-01"
            await session.execute(text(
                "INSERT INTO energy_bills (organization_id, utility_account_id, "
                "ingestion_batch_id, reference_month, issue_date, total_amount, "
                "total_consumption, source_file_id, status) VALUES "
                "(:o, :u, :b, :rm, :rm, :amt, :cons, :f, 'audited')"),
                {"o": org_id, "u": ua_id, "b": batch_id, "f": file_id, "rm": ref_month,
                 "amt": str(100 + m * 10), "cons": str(1000 + m * 100)})
            # A day reading (hour 12) and a night reading (hour 2) per month, so a night_share
            # can be computed for every one of the 6 historical months.
            await session.execute(text(
                "INSERT INTO meter_readings (organization_id, meter_id, ts, value) VALUES "
                "(:o, :m, :ts, 80)"),
                {"o": org_id, "m": meter_id, "ts": datetime(2025, m, 15, 12, tzinfo=timezone.utc)})
            await session.execute(text(
                "INSERT INTO meter_readings (organization_id, meter_id, ts, value) VALUES "
                "(:o, :m, :ts, 20)"),
                {"o": org_id, "m": meter_id, "ts": datetime(2025, m, 15, 2, tzinfo=timezone.utc)})
        await session.commit()
    return str(site_id)


@pytest.mark.asyncio
async def test_simulate_creates_a_new_scenario_with_its_own_scenario_id(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    site_id = await _seed_site_with_bills_and_readings(org_id)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post("/forecasts/simulate", json={
            "site_id": site_id, "metric": "consumption", "horizon": "monthly",
            "adjustment_type": "night_consumption_reduction", "reduction_pct": "15",
        }, cookies={COOKIE_NAME: cookie})

    assert resp.status_code == 200
    body = resp.json()
    assert body["scenario_id"] is not None
    assert len(body["forecasts"]) >= 1
    assert all(f["scenario_id"] == body["scenario_id"] for f in body["forecasts"])
    assert all(f["confidence_low"] is not None and f["confidence_high"] is not None
               for f in body["forecasts"])


@pytest.mark.asyncio
async def test_simulate_rejects_a_site_with_no_meter_readings(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    async for session in tenant_scoped_session(org_id):
        bare_site_id = (await session.execute(text(
            "INSERT INTO sites (organization_id, name, area_m2) VALUES (:o, 'Bare Site', 100) "
            "RETURNING id"), {"o": org_id})).scalar()
        await session.commit()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post("/forecasts/simulate", json={
            "site_id": str(bare_site_id), "metric": "consumption", "horizon": "monthly",
            "adjustment_type": "night_consumption_reduction", "reduction_pct": "15",
        }, cookies={COOKIE_NAME: cookie})

    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_simulate_rejects_an_out_of_range_reduction_pct(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    site_id = await _seed_site_with_bills_and_readings(org_id)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post("/forecasts/simulate", json={
            "site_id": site_id, "metric": "consumption", "horizon": "monthly",
            "adjustment_type": "night_consumption_reduction", "reduction_pct": "150",
        }, cookies={COOKIE_NAME: cookie})

    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_simulate_rejects_an_unsupported_adjustment_type(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    site_id = await _seed_site_with_bills_and_readings(org_id)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post("/forecasts/simulate", json={
            "site_id": site_id, "metric": "consumption", "horizon": "monthly",
            "adjustment_type": "demand_charge_renegotiation", "reduction_pct": "15",
        }, cookies={COOKIE_NAME: cookie})

    assert resp.status_code == 422
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_forecasts_simulate_route.py -q`
Expected: FAIL with `404 Not Found` (route doesn't exist yet).

**Step 3: Write minimal implementation**
```python
# backend/app/api/routes_forecasts.py (append)
from decimal import Decimal
from pydantic import BaseModel, field_validator
from sqlalchemy import func
from app.analytics.anomaly_detection import night_hours_from_operating_hours
from app.analytics.forecast_engine import aggregate_annual_forecast, forecast_monthly_series
from app.analytics.forecast_scenario import (
    SCENARIO_NIGHT_REDUCTION_METHODOLOGY_VERSION, apply_night_consumption_reduction,
)
from app.jobs.forecast_generation import FORECAST_HORIZON_MONTHS, audited_monthly_history
from app.models.meter import Meter
from app.models.meter_reading import MeterReading


class SimulateForecastRequest(BaseModel):
    site_id: uuid.UUID
    metric: str
    horizon: str
    adjustment_type: str
    reduction_pct: Decimal

    @field_validator("metric")
    @classmethod
    def metric_must_be_supported(cls, v: str) -> str:
        if v not in ("consumption", "cost"):
            raise ValueError("metric must be 'consumption' or 'cost' for a scenario simulation")
        return v

    @field_validator("horizon")
    @classmethod
    def horizon_must_be_supported(cls, v: str) -> str:
        if v not in ("monthly", "annual"):
            raise ValueError("horizon must be 'monthly' or 'annual'")
        return v

    @field_validator("adjustment_type")
    @classmethod
    def adjustment_type_must_be_supported(cls, v: str) -> str:
        if v != "night_consumption_reduction":
            raise ValueError("only 'night_consumption_reduction' is supported in this phase")
        return v

    @field_validator("reduction_pct")
    @classmethod
    def reduction_pct_must_be_in_range(cls, v: Decimal) -> Decimal:
        if not (Decimal("0") <= v <= Decimal("100")):
            raise ValueError("reduction_pct must be between 0 and 100")
        return v


async def _night_share_by_month(db: AsyncSession, site: Site) -> dict[str, Decimal]:
    """Fraction of each historical month's total consumption that falls in this site's night
    hours (reusing Fase 6's `night_hours_from_operating_hours`) — the per-month weight
    `apply_night_consumption_reduction` scales down. A month with no `meter_readings` at all has
    no entry here, so it is left unadjusted by the pure function (no guessed share)."""
    night_hours = night_hours_from_operating_hours(site.operating_hours)
    month_label = func.to_char(MeterReading.ts, "YYYY-MM")
    hour_expr = func.extract("hour", MeterReading.ts)
    rows = (await db.execute(
        select(month_label, hour_expr, func.sum(MeterReading.value))
        .join(Meter, Meter.id == MeterReading.meter_id)
        .where(Meter.site_id == site.id)
        .group_by(month_label, hour_expr)
    )).all()
    totals: dict[str, Decimal] = {}
    night_totals: dict[str, Decimal] = {}
    for label, hour, total in rows:
        totals[label] = totals.get(label, Decimal("0")) + total
        if int(hour) in night_hours:
            night_totals[label] = night_totals.get(label, Decimal("0")) + total
    return {
        label: (night_totals.get(label, Decimal("0")) / totals[label])
        for label in totals if totals[label] > 0
    }


@router.post("/forecasts/simulate")
async def simulate_forecast(
    payload: SimulateForecastRequest,
    session: dict = Depends(require_permission("forecasts.simulate")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    site = await _get_site_or_404(db, organization_id, payload.site_id)

    base_history = await audited_monthly_history(db, organization_id, payload.site_id, payload.metric)
    night_share = await _night_share_by_month(db, site)
    if not night_share:
        raise HTTPException(
            status_code=422,
            detail="cannot simulate: no meter readings available to compute night-hour "
                   "consumption share for this site",
        )

    adjusted_history = apply_night_consumption_reduction(base_history, night_share, payload.reduction_pct)
    monthly_points = forecast_monthly_series(adjusted_history, FORECAST_HORIZON_MONTHS)
    if not monthly_points:
        raise HTTPException(
            status_code=422,
            detail="not enough audited bill history to simulate a forecast for this site/metric "
                   "(minimum 6 months)",
        )
    points = monthly_points if payload.horizon == "monthly" else [aggregate_annual_forecast(monthly_points)]

    scenario_id = uuid.uuid4()
    for p in points:
        db.add(Forecast(
            organization_id=organization_id, site_id=payload.site_id, metric=payload.metric,
            horizon=payload.horizon, period_start=p.period_start, period_end=p.period_end,
            predicted_value=p.predicted_value, confidence_low=p.confidence_low,
            confidence_high=p.confidence_high,
            methodology_version=SCENARIO_NIGHT_REDUCTION_METHODOLOGY_VERSION,
            scenario_id=scenario_id,
        ))
    await db.commit()

    rows = (await db.execute(select(Forecast).where(Forecast.scenario_id == scenario_id))).scalars().all()
    return {"scenario_id": str(scenario_id), "forecasts": [_forecast_to_dict(f) for f in rows]}
```

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/integration/test_forecasts_simulate_route.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add POST /forecasts/simulate route"`

---

### Task 20: Test — scenario simulation leaves the base forecast rows byte-identical

**Files:**
- Test: `backend/tests/integration/test_forecasts_simulate_does_not_overwrite_base.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_forecasts_simulate_does_not_overwrite_base.py
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from app.main import app
from app.auth.cookies import COOKIE_NAME
from app.db import tenant_scoped_session
from app.jobs.forecast_generation import run_forecast_generation_for_organization
from app.models.forecast import Forecast
from tests.integration.test_forecasts_list_route import _admin_cookie
from tests.integration.test_forecasts_simulate_route import _seed_site_with_bills_and_readings


def _snapshot(rows):
    return sorted(
        (str(r.id), str(r.site_id), r.metric, r.horizon, r.period_start, r.period_end,
         r.predicted_value, r.confidence_low, r.confidence_high, r.methodology_version,
         r.scenario_id)
        for r in rows
    )


@pytest.mark.asyncio
async def test_running_a_scenario_leaves_the_base_forecast_rows_byte_identical(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    site_id = await _seed_site_with_bills_and_readings(org_id)
    await run_forecast_generation_for_organization(org_id)

    async for session in tenant_scoped_session(org_id):
        before = (await session.execute(
            select(Forecast).where(Forecast.site_id == site_id, Forecast.scenario_id.is_(None))
        )).scalars().all()
    before_snapshot = _snapshot(before)
    assert before_snapshot, "the job must have produced at least one base forecast row to compare"

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post("/forecasts/simulate", json={
            "site_id": site_id, "metric": "consumption", "horizon": "monthly",
            "adjustment_type": "night_consumption_reduction", "reduction_pct": "20",
        }, cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 200

    async for session in tenant_scoped_session(org_id):
        after = (await session.execute(
            select(Forecast).where(Forecast.site_id == site_id, Forecast.scenario_id.is_(None))
        )).scalars().all()
    after_snapshot = _snapshot(after)

    assert after_snapshot == before_snapshot, (
        "running a scenario simulation must never alter the base (scenario_id IS NULL) "
        "forecast rows"
    )
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_forecasts_simulate_does_not_overwrite_base.py -q`
Expected: this should already PASS, since `POST /forecasts/simulate` (Task 19) only ever inserts
rows tagged with a brand-new `scenario_id` and never touches `scenario_id IS NULL` rows — run it
once to confirm; any failure here is a real base-overwrite bug, the exact regression M4-2 forbids.

**Step 3: No production code change** — this task only adds the explicit byte-identical proof
M4-2's "não sobrescreve a previsão base" acceptance criterion literally asks for.

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/integration/test_forecasts_simulate_does_not_overwrite_base.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "test: prove a scenario simulation never alters the base forecast rows"`

---

### Task 21: RLS-wiring regression test for `GET /forecasts`

**Files:**
- Test: `backend/tests/integration/test_forecasts_route_enforces_rls.py`

Note (carried forward verbatim from Fase 5/6): this test patches `app.db.get_db_for_session` and
`app.db.get_db` at the module level and spies on calls; because FastAPI's `Depends()` binds its
callable reference at router-decoration time (import time), there is a known, previously-flagged
risk that this spy observes zero calls to either function not because the route is wired
correctly, but because the patch never reaches the reference FastAPI already captured. Every prior
phase has implemented this exact test anyway (it does correctly catch a route that is written to
use `get_db` instead of `get_db_for_session`, since both spies still wrap the *real* underlying
generator functions and the assertion is on `calls["plain"] == 0`, not on which object identity
was called) — implement it per the established pattern below; do not attempt to "fix" the
vacuity risk in this task, flag it to the architect if it ever needs real resolving.

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_forecasts_route_enforces_rls.py
import pytest
from httpx import ASGITransport, AsyncClient
from app.main import app
from app.auth.cookies import COOKIE_NAME
import app.db as db_module
from tests.integration.test_forecasts_list_route import _admin_cookie


@pytest.mark.asyncio
async def test_get_forecasts_uses_get_db_for_session_not_plain_get_db(monkeypatch):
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
        resp = await client.get("/forecasts", cookies={COOKIE_NAME: cookie})

    assert resp.status_code == 200
    assert calls["plain"] == 0, "GET /forecasts must never use the plain (non-RLS) get_db"
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_forecasts_route_enforces_rls.py -q`
Expected: this should already PASS, since Task 16's route already depends on `get_db_for_session`.
Run it once to confirm the regression guard is wired correctly; if it fails, that is itself the
bug this test exists to catch — fix the route, not the test.

**Step 3: No production code change** — this task only adds the regression guard.

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/integration/test_forecasts_route_enforces_rls.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "test: add RLS-wiring regression test for GET /forecasts"`

---

### Task 22: Cross-org isolation HTTP test (list + simulate)

**Files:**
- Test: `backend/tests/integration/test_forecasts_route_cross_org_isolation.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_forecasts_route_cross_org_isolation.py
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
from tests.integration.test_forecasts_list_route import _admin_cookie, _insert_forecast


@pytest.mark.asyncio
async def test_org_b_cannot_read_or_simulate_against_org_a_forecast(monkeypatch):
    cookie_a, org_a_id = await _admin_cookie(monkeypatch)
    await _insert_forecast(org_a_id)

    suffix = uuid.uuid4()
    async with AsyncSessionLocal() as session:
        org_b = Organization(name=f"Forecast Iso Org B {suffix}")
        session.add(org_b)
        await session.flush()
        role_b = Role(organization_id=org_b.id, name="forecast_role_b", is_system_role=False)
        session.add(role_b)
        await session.flush()
        for code in ("forecasts.read", "forecasts.simulate"):
            perm = (await session.execute(select(Permission).where(Permission.code == code))).scalar_one()
            session.add(RolePermission(role_id=role_b.id, permission_id=perm.id))
        user_b = User(email=f"forecast-iso-b-{suffix}@test.local")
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
        list_resp = await client.get("/forecasts", cookies={COOKIE_NAME: cookie_b})
        simulate_resp = await client.post("/forecasts/simulate", json={
            "site_id": str(uuid.uuid4()), "metric": "consumption", "horizon": "monthly",
            "adjustment_type": "night_consumption_reduction", "reduction_pct": "10",
        }, cookies={COOKIE_NAME: cookie_b})

    assert list_resp.json() == {"is_empty": True, "forecasts": []}
    assert simulate_resp.status_code == 404  # org B has no site with this id at all
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_forecasts_route_cross_org_isolation.py -q`
Expected: this should already PASS given Tasks 16/19's `organization_id`-scoped queries — run it
once to confirm; any failure here is a real cross-tenant leak, fix the route before proceeding.

**Step 3: No production code change** — this task only adds the cross-org regression guard.

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/integration/test_forecasts_route_cross_org_isolation.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "test: add cross-org isolation test for the forecasts routes"`

---

# Part D — Frontend (telas 15–16)

### Task 23: `frontend/lib/forecasts.ts` — API client

**Files:**
- Create: `frontend/lib/forecasts.ts`
- Test: `frontend/lib/forecasts.test.ts`

**Step 1: Write the failing test**
```typescript
// frontend/lib/forecasts.test.ts
import { describe, it, expect, vi, afterEach } from "vitest";
import * as api from "./api";
import { listForecasts, simulateScenario } from "./forecasts";

afterEach(() => vi.restoreAllMocks());

describe("forecasts API client", () => {
  it("listForecasts fetches with no query string when no filters are given", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ is_empty: true, forecasts: [] });
    await listForecasts();
    expect(spy).toHaveBeenCalledWith("/forecasts");
  });

  it("listForecasts appends only the filters that are provided", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ is_empty: true, forecasts: [] });
    await listForecasts({ siteId: "s1", metric: "consumption", horizon: "monthly" });
    expect(spy).toHaveBeenCalledWith("/forecasts?site_id=s1&metric=consumption&horizon=monthly");
  });

  it("simulateScenario POSTs the adjustment request to the simulate sub-route", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ scenario_id: "sc1", forecasts: [] });
    await simulateScenario({ siteId: "s1", metric: "consumption", horizon: "monthly", reductionPct: "15" });
    expect(spy).toHaveBeenCalledWith("/forecasts/simulate", {
      method: "POST",
      json: {
        site_id: "s1", metric: "consumption", horizon: "monthly",
        adjustment_type: "night_consumption_reduction", reduction_pct: "15",
      },
    });
  });
});
```

**Step 2: Run test to verify it fails**
Run: `cd frontend && npx vitest run lib/forecasts.test.ts`
Expected: FAIL with `Cannot find module './forecasts'`

**Step 3: Write minimal implementation**
```typescript
// frontend/lib/forecasts.ts
import { apiFetch } from "./api";

export interface Forecast {
  id: string;
  organization_id: string;
  site_id: string;
  metric: "consumption" | "cost" | "demand";
  horizon: "monthly" | "annual";
  period_start: string;
  period_end: string;
  predicted_value: string;
  confidence_low: string;
  confidence_high: string;
  methodology_version: string;
  scenario_id: string | null;
  generated_at: string;
}

export interface ForecastListResult {
  is_empty: boolean;
  forecasts: Forecast[];
}

export interface ForecastFilters {
  siteId?: string;
  metric?: string;
  horizon?: string;
  scenarioId?: string;
}

export interface SimulateScenarioRequest {
  siteId: string;
  metric: "consumption" | "cost";
  horizon: "monthly" | "annual";
  reductionPct: string;
}

export interface SimulateScenarioResult {
  scenario_id: string;
  forecasts: Forecast[];
}

export function listForecasts(filters: ForecastFilters = {}): Promise<ForecastListResult> {
  const params = new URLSearchParams();
  if (filters.siteId) params.set("site_id", filters.siteId);
  if (filters.metric) params.set("metric", filters.metric);
  if (filters.horizon) params.set("horizon", filters.horizon);
  if (filters.scenarioId) params.set("scenario_id", filters.scenarioId);
  const qs = params.toString();
  return apiFetch<ForecastListResult>(qs ? `/forecasts?${qs}` : "/forecasts");
}

export function simulateScenario(request: SimulateScenarioRequest): Promise<SimulateScenarioResult> {
  return apiFetch<SimulateScenarioResult>("/forecasts/simulate", {
    method: "POST",
    json: {
      site_id: request.siteId, metric: request.metric, horizon: request.horizon,
      adjustment_type: "night_consumption_reduction", reduction_pct: request.reductionPct,
    },
  });
}
```

**Step 4: Run test to verify it passes**
Run: `cd frontend && npx vitest run lib/forecasts.test.ts`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add forecasts API client"`

---

### Task 24: `ForecastChart` component — tela 15

**Files:**
- Create: `frontend/components/ForecastChart.tsx`
- Test: `frontend/components/ForecastChart.test.tsx`

**Step 1: Write the failing test**
```tsx
// frontend/components/ForecastChart.test.tsx
import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import * as forecastsApi from "../lib/forecasts";
import { ForecastChart } from "./ForecastChart";

afterEach(() => vi.restoreAllMocks());

describe("ForecastChart", () => {
  it("always renders both confidence bounds alongside the predicted value, never just the point estimate", async () => {
    vi.spyOn(forecastsApi, "listForecasts").mockResolvedValue({
      is_empty: false,
      forecasts: [{
        id: "f1", organization_id: "o1", site_id: "s1", metric: "consumption", horizon: "monthly",
        period_start: "2026-07-01", period_end: "2026-07-31", predicted_value: "1200.000",
        confidence_low: "1100.000", confidence_high: "1300.000",
        methodology_version: "linear_seasonal.v1", scenario_id: null,
        generated_at: "2026-06-01T00:00:00Z",
      }],
    });

    render(<ForecastChart siteId="s1" metric="consumption" />);

    await waitFor(() => expect(screen.getByText("1200.000")).toBeInTheDocument());
    expect(screen.getByText(/1100\.000/)).toBeInTheDocument();
    expect(screen.getByText(/1300\.000/)).toBeInTheDocument();
  });

  it("shows an empty-state message when no forecast is available yet", async () => {
    vi.spyOn(forecastsApi, "listForecasts").mockResolvedValue({ is_empty: true, forecasts: [] });
    render(<ForecastChart siteId="s1" metric="consumption" />);
    expect(await screen.findByText(/previsão não disponível/i)).toBeInTheDocument();
  });

  it("re-fetches with the chosen horizon", async () => {
    const spy = vi.spyOn(forecastsApi, "listForecasts").mockResolvedValue({ is_empty: true, forecasts: [] });
    render(<ForecastChart siteId="s1" metric="consumption" />);
    await waitFor(() => expect(spy).toHaveBeenCalledWith({ siteId: "s1", metric: "consumption", horizon: "monthly" }));
  });
});
```

**Step 2: Run test to verify it fails**
Run: `cd frontend && npx vitest run components/ForecastChart.test.tsx`
Expected: FAIL with `Cannot find module './ForecastChart'`

**Step 3: Write minimal implementation**
```tsx
// frontend/components/ForecastChart.tsx
"use client";
import { useEffect, useState } from "react";
import { listForecasts, Forecast } from "../lib/forecasts";

const METRIC_LABELS: Record<string, string> = {
  consumption: "consumo", cost: "custo", demand: "demanda de pico",
};

export function ForecastChart({ siteId, metric }: { siteId: string; metric: "consumption" | "cost" | "demand" }) {
  const [forecasts, setForecasts] = useState<Forecast[]>([]);
  const [isEmpty, setIsEmpty] = useState(false);
  const [horizon, setHorizon] = useState<"monthly" | "annual">("monthly");

  useEffect(() => {
    listForecasts({ siteId, metric, horizon }).then((result) => {
      setForecasts(result.forecasts);
      setIsEmpty(result.is_empty);
    });
  }, [siteId, metric, horizon]);

  return (
    <div>
      <h3>Previsão de {METRIC_LABELS[metric]}</h3>
      <select aria-label="Horizonte" value={horizon}
              onChange={(e) => setHorizon(e.target.value as "monthly" | "annual")}>
        <option value="monthly">Mensal</option>
        <option value="annual">Anual</option>
      </select>
      {isEmpty && <p>Previsão não disponível ainda (histórico insuficiente de faturas auditadas).</p>}
      <table>
        <thead>
          <tr><th>Período</th><th>Previsto</th><th>Intervalo de confiança</th></tr>
        </thead>
        <tbody>
          {forecasts.map((f) => (
            <tr key={f.id}>
              <td>{f.period_start} a {f.period_end}</td>
              <td>{f.predicted_value}</td>
              <td>{f.confidence_low} – {f.confidence_high}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
```

**Step 4: Run test to verify it passes**
Run: `cd frontend && npx vitest run components/ForecastChart.test.tsx`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add ForecastChart component (tela 15)"`

---

### Task 25: `/forecasts/[siteId]` page — tela 15 assembled

**Files:**
- Create: `frontend/app/forecasts/[siteId]/page.tsx`
- Test: `frontend/app/forecasts/[siteId]/page.test.tsx`

**Step 1: Write the failing test**
```tsx
// frontend/app/forecasts/[siteId]/page.test.tsx
import { describe, it, expect, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import * as forecastsApi from "../../../lib/forecasts";
import ForecastsSitePage from "./page";

describe("ForecastsSitePage", () => {
  it("renders a ForecastChart for consumption, cost and demand", async () => {
    vi.spyOn(forecastsApi, "listForecasts").mockResolvedValue({ is_empty: true, forecasts: [] });

    render(<ForecastsSitePage params={{ siteId: "s1" }} />);

    expect(await screen.findByText(/previsão de consumo/i)).toBeInTheDocument();
    expect(screen.getByText(/previsão de custo/i)).toBeInTheDocument();
    expect(screen.getByText(/previsão de demanda de pico/i)).toBeInTheDocument();
  });
});
```

**Step 2: Run test to verify it fails**
Run: `cd frontend && npx vitest run "app/forecasts/[siteId]/page.test.tsx"`
Expected: FAIL with `Cannot find module './page'`

**Step 3: Write minimal implementation**
```tsx
// frontend/app/forecasts/[siteId]/page.tsx
import { ForecastChart } from "../../../components/ForecastChart";

export default function ForecastsSitePage({ params }: { params: { siteId: string } }) {
  return (
    <main>
      <h1>Previsões</h1>
      <ForecastChart siteId={params.siteId} metric="consumption" />
      <ForecastChart siteId={params.siteId} metric="cost" />
      <ForecastChart siteId={params.siteId} metric="demand" />
    </main>
  );
}
```

**Step 4: Run test to verify it passes**
Run: `cd frontend && npx vitest run "app/forecasts/[siteId]/page.test.tsx"`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add /forecasts/[siteId] page (tela 15)"`

---

### Task 26: `ScenarioSimulator` component — tela 16

**Files:**
- Create: `frontend/components/ScenarioSimulator.tsx`
- Test: `frontend/components/ScenarioSimulator.test.tsx`

**Step 1: Write the failing test**
```tsx
// frontend/components/ScenarioSimulator.test.tsx
import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import * as forecastsApi from "../lib/forecasts";
import { ScenarioSimulator } from "./ScenarioSimulator";

afterEach(() => vi.restoreAllMocks());

function baseForecast() {
  return {
    id: "base1", organization_id: "o1", site_id: "s1", metric: "consumption" as const,
    horizon: "monthly" as const, period_start: "2026-07-01", period_end: "2026-07-31",
    predicted_value: "1000.000", confidence_low: "900.000", confidence_high: "1100.000",
    methodology_version: "linear_seasonal.v1", scenario_id: null, generated_at: "2026-06-01T00:00:00Z",
  };
}

function scenarioForecast() {
  return {
    id: "scn1", organization_id: "o1", site_id: "s1", metric: "consumption" as const,
    horizon: "monthly" as const, period_start: "2026-07-01", period_end: "2026-07-31",
    predicted_value: "850.000", confidence_low: "780.000", confidence_high: "920.000",
    methodology_version: "night_consumption_reduction.v1", scenario_id: "sc1",
    generated_at: "2026-06-01T00:00:00Z",
  };
}

describe("ScenarioSimulator", () => {
  it("runs a simulation and renders the scenario forecast alongside the base forecast, bounds included", async () => {
    vi.spyOn(forecastsApi, "listForecasts").mockResolvedValue({ is_empty: false, forecasts: [baseForecast()] });
    vi.spyOn(forecastsApi, "simulateScenario").mockResolvedValue({
      scenario_id: "sc1", forecasts: [scenarioForecast()],
    });

    render(<ScenarioSimulator siteId="s1" />);
    fireEvent.change(screen.getByLabelText(/reduzir consumo noturno/i), { target: { value: "15" } });
    fireEvent.click(screen.getByRole("button", { name: /simular/i }));

    await waitFor(() => expect(screen.getByText(/850\.000/)).toBeInTheDocument());
    expect(screen.getByText(/780\.000/)).toBeInTheDocument();
    expect(screen.getByText(/920\.000/)).toBeInTheDocument();
    expect(screen.getByText(/1000\.000/)).toBeInTheDocument();
    expect(screen.getByText(/900\.000/)).toBeInTheDocument();
    expect(screen.getByText(/1100\.000/)).toBeInTheDocument();
  });

  it("shows the API error message when the simulation is rejected", async () => {
    vi.spyOn(forecastsApi, "listForecasts").mockResolvedValue({ is_empty: true, forecasts: [] });
    vi.spyOn(forecastsApi, "simulateScenario").mockRejectedValue(new Error("API request failed with 422"));

    render(<ScenarioSimulator siteId="s1" />);
    fireEvent.click(screen.getByRole("button", { name: /simular/i }));

    expect(await screen.findByRole("alert")).toHaveTextContent(/422/);
  });
});
```

**Step 2: Run test to verify it fails**
Run: `cd frontend && npx vitest run components/ScenarioSimulator.test.tsx`
Expected: FAIL with `Cannot find module './ScenarioSimulator'`

**Step 3: Write minimal implementation**
```tsx
// frontend/components/ScenarioSimulator.tsx
"use client";
import { useState } from "react";
import { listForecasts, simulateScenario, Forecast } from "../lib/forecasts";

export function ScenarioSimulator({ siteId }: { siteId: string }) {
  const [reductionPct, setReductionPct] = useState("15");
  const [metric, setMetric] = useState<"consumption" | "cost">("consumption");
  const [baseForecasts, setBaseForecasts] = useState<Forecast[]>([]);
  const [scenarioForecasts, setScenarioForecasts] = useState<Forecast[]>([]);
  const [error, setError] = useState<string | null>(null);

  async function handleSimulate() {
    setError(null);
    try {
      const base = await listForecasts({ siteId, metric, horizon: "monthly" });
      setBaseForecasts(base.forecasts);
      const result = await simulateScenario({ siteId, metric, horizon: "monthly", reductionPct });
      setScenarioForecasts(result.forecasts);
    } catch (err) {
      setError((err as Error).message);
    }
  }

  return (
    <div>
      <h2>Simulação de cenários</h2>
      <label htmlFor="scenario-metric">Métrica</label>
      <select id="scenario-metric" value={metric}
              onChange={(e) => setMetric(e.target.value as "consumption" | "cost")}>
        <option value="consumption">Consumo</option>
        <option value="cost">Custo</option>
      </select>
      <label htmlFor="scenario-reduction">Reduzir consumo noturno em (%)</label>
      <input id="scenario-reduction" type="number" min="0" max="100" value={reductionPct}
             onChange={(e) => setReductionPct(e.target.value)} />
      <button type="button" onClick={handleSimulate}>Simular</button>
      {error && <p role="alert">{error}</p>}

      {scenarioForecasts.length > 0 && (
        <div>
          <h3>Comparação: previsão base vs. cenário</h3>
          <table>
            <thead><tr><th>Período</th><th>Base</th><th>Cenário</th></tr></thead>
            <tbody>
              {scenarioForecasts.map((s) => {
                const base = baseForecasts.find((b) => b.period_start === s.period_start);
                return (
                  <tr key={s.id}>
                    <td>{s.period_start} a {s.period_end}</td>
                    <td>{base ? `${base.predicted_value} (${base.confidence_low}–${base.confidence_high})` : "—"}</td>
                    <td>{s.predicted_value} ({s.confidence_low}–{s.confidence_high})</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
```

**Step 4: Run test to verify it passes**
Run: `cd frontend && npx vitest run components/ScenarioSimulator.test.tsx`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add ScenarioSimulator component (tela 16)"`

---

### Task 27: `/forecasts/[siteId]/scenarios` page — tela 16 assembled

**Files:**
- Create: `frontend/app/forecasts/[siteId]/scenarios/page.tsx`
- Test: `frontend/app/forecasts/[siteId]/scenarios/page.test.tsx`

**Step 1: Write the failing test**
```tsx
// frontend/app/forecasts/[siteId]/scenarios/page.test.tsx
import { describe, it, expect, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import * as forecastsApi from "../../../../lib/forecasts";
import ForecastScenariosPage from "./page";

describe("ForecastScenariosPage", () => {
  it("renders the ScenarioSimulator component (tela 16)", async () => {
    vi.spyOn(forecastsApi, "listForecasts").mockResolvedValue({ is_empty: true, forecasts: [] });
    render(<ForecastScenariosPage params={{ siteId: "s1" }} />);
    expect(await screen.findByText(/simulação de cenários/i)).toBeInTheDocument();
  });
});
```

**Step 2: Run test to verify it fails**
Run: `cd frontend && npx vitest run "app/forecasts/[siteId]/scenarios/page.test.tsx"`
Expected: FAIL with `Cannot find module './page'`

**Step 3: Write minimal implementation**
```tsx
// frontend/app/forecasts/[siteId]/scenarios/page.tsx
import { ScenarioSimulator } from "../../../../components/ScenarioSimulator";

export default function ForecastScenariosPage({ params }: { params: { siteId: string } }) {
  return (
    <main>
      <h1>Simulação de cenários</h1>
      <ScenarioSimulator siteId={params.siteId} />
    </main>
  );
}
```

**Step 4: Run test to verify it passes**
Run: `cd frontend && npx vitest run "app/forecasts/[siteId]/scenarios/page.test.tsx"`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add /forecasts/[siteId]/scenarios page (tela 16)"`

---

# Part E — Wrap-up

### Task 28: Extend the tenancy isolation checklist for Fase 7

**Files:**
- Modify: `backend/tests/TENANCY_ISOLATION_CHECKLIST.md`

**Step 1-4:** N/A (documentation task).

**Step 5: Write the update**
```markdown
# backend/tests/TENANCY_ISOLATION_CHECKLIST.md (append)

## Fase 7 (Módulo 4 forecast engine) coverage

Fase 7 adds one new table, `forecasts`, following the exact same pattern as every prior phase:
- `forecasts` — `tests/integration/test_rls_forecasts.py` (two-org `tenant_scoped_session`
  isolation test, added alongside the RLS-enabling migration `0038_rls_forecasts`), plus an
  HTTP-level test in `tests/integration/test_forecasts_route_cross_org_isolation.py` covering both
  `GET /forecasts` (empty-state for an org with no rows of its own) and `POST /forecasts/simulate`
  (404 against a site id that doesn't exist in that org).
- `tests/integration/test_forecasts_route_enforces_rls.py` — the GET-route RLS-wiring regression
  test, following the precedent `test_dashboard_route_enforces_rls.py`/`test_anomalies_route_
  enforces_rls.py` set in Fases 5/6 (including that test's own carried-forward heads-up about the
  `Depends()`-binds-at-decoration-time vacuity risk — not re-litigated here, see Task 21).

Also note (specific to this phase, not a general rule change): `forecasts` rows are also created
by a DB-touching job function (`app/jobs/forecast_generation.py::run_forecast_generation_for_
organization`, not an HTTP route), and it is *also* RLS-isolated — it runs through
`tenant_scoped_session`, the exact same mechanism every route uses, proven directly in
`tests/integration/test_run_forecast_generation_job.py` by scoping each assertion to the specific
organization/site the test itself just created (never an org-wide count on the shared demo org,
per this plan's own conventions note, which repeats Fase 6's). Unlike Fase 6's `anomalies` (an
append-only event table), `forecasts`' base rows (`scenario_id IS NULL`) are *replaced* on every
job run for a given (site, metric, horizon) — Task 13's `_replace_base_forecast` always scopes its
`DELETE` to `scenario_id IS NULL` for that exact triple, so it can never touch another site's rows,
another organization's rows (enforced by RLS regardless), or a scenario's own rows for the *same*
site — the last of those three is additionally proven directly by
`tests/integration/test_forecasts_simulate_does_not_overwrite_base.py` (Task 20), which is this
phase's concrete instance of "a DB-touching job/route must never silently cross a boundary it
isn't scoped to," one level more specific than plain multi-tenant isolation.

Fase 8 and beyond must follow the exact same pattern for any new table (one two-org
`tenant_scoped_session` isolation test per new table, added in the same task as its RLS-enabling
migration, plus at least one HTTP-level 403/404 test for its primary read/write routes), the
GET-route RLS-wiring pattern Fase 5 established, and the reminder every prior phase has repeated:
if a new DB-touching job/script function is introduced (not just an HTTP route), it still needs
its own isolation proof — `tenant_scoped_session` usage is not implied by "it's not a route," it
must be verified the same way.
```

**Step 6: Commit**
`git commit -m "docs: extend tenancy isolation checklist with Fase 7 table and job coverage"`

---

### Task 29: Final phase-advance verification pass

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
Expected: all tests pass, including every pure `test_analytics_forecast_*` test (no DB touched),
the job-function integration tests, and every new `test_forecasts_*` route test, with the
migration chain ending at `0038` (criterion #1: every acceptance criterion backed by an automated
test in CI; criterion #2: no multi-tenant isolation test fails — see Task 28's checklist entry for
how this phase satisfies it for both its new table and its new job function).

**Step 2: Run the full frontend suite**
```bash
cd frontend && npm ci && npm test
```
Expected: all tests pass, including `ScenarioSimulator`'s "simular" action test and `ForecastChart`
's confidence-bound rendering test (criterion #3: no screen has a non-functional button — telas 15
and 16 have no disabled/stub buttons in this phase at all, unlike Fase 6's "criar recomendação").

**Step 3: Confirm ADR coverage**
Run: `ls docs/decisions/` — expect `ADR-0001` through `ADR-0014` present, with `ADR-0012` (forecast
engine methodology + execution model), `ADR-0013` (scenario simulation model + parameter-
persistence limitation) and `ADR-0014` (peak-demand variant + Energy Monitor/alerting scope
boundary) covering this phase's three new technical decisions; the permission-grant split
(Assumption 7) is documented in this plan's own Assumptions section rather than needing a separate
ADR, per `data-model.md` §1's no-reapproval-needed rule for additive, non-breaking judgment calls.

**Step 4: Confirm the migration chain**
Run: `cd backend && VOLTAI_DATABASE_URL=postgresql+asyncpg://voltai:voltai@localhost:5432/voltai alembic history`
Expected: the chain ends at `0038_rls_forecasts`, immediately after `0037_create_forecasts`,
immediately after `0036_rls_anomalies` (Fase 6's final migration) — exactly two new migrations
added by this phase, as stated in Assumption 1.

**Step 5: Confirm M4-1 through M4-3's acceptance criteria each have a direct automated test**
Run:
```bash
cd backend
pytest tests/integration/test_forecasts_list_route.py::test_list_forecasts_never_returns_a_null_confidence_bound -q -v
pytest tests/integration/test_migration_forecasts.py::test_forecasts_table_rejects_a_null_confidence_bound -q -v
pytest tests/integration/test_forecasts_simulate_does_not_overwrite_base.py -q -v
pytest tests/integration/test_run_forecast_generation_job.py::test_job_produces_no_demand_forecast_for_a_site_with_no_demand_readings -q -v
```
Expected: all pass, directly proving — respectively — M4-1's "intervalo nunca omitido na UI" at
both the HTTP response layer and the database-constraint layer, M4-2's "cenário é um registro
próprio, não sobrescreve a previsão base," and M4-3's demand-metric data discipline (no opinion
without real `meter_readings`, consistent with M8-4).

**Step 6:** No commit (verification-only task). If any check above fails, fix the specific task it
traces back to and re-run this task's steps — do not patch around it here.
