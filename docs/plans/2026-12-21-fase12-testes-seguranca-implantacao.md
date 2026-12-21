# Fase 12 — Testes, Segurança e Implantação Comercial Implementation Plan

**Goal:** Close the two real security gaps `architecture.md` §9 still has open (data-retention
enforcement, LGPD personal-data export/deletion) and the one gap that silently blocks any real
browser use of this app (no CORS policy at all), ship a Playwright E2E suite that drives the real
frontend+backend together across the 7 critical journeys, extend CI to run it plus two automated
security checks (dependency audits, a migration-level RLS-coverage gate), and write the two
documents Fase 12 is actually graded on: `docs/security-review.md` (the formal cross-check against
§9) and `docs/deployment.md` (go-live runbook + checklist).

**Architecture:** Same two-layer split every phase has used. (1) Pure, DB-free logic:
`app/analytics/retention_policy.py` (resolves an org's `retention_policy` JSONB into concrete
cutoff datetimes). (2) DB-touching code: a new job (`app/jobs/data_retention.py`, mirrors
`action_plan_overdue.py`'s own shape exactly) + its CLI wrapper, and a new route module
(`app/api/routes_users.py`, self-service "me" endpoints, no new permission). CORS is pure wiring
(`CORSMiddleware` in `app/main.py`, one new `Settings` field). Nothing in Part A needs a new table
or a migration — this phase's own documented "adds zero new tables" instance, the same shape
Fase 5 and Fase 10's additive-FK task used. The E2E suite is a new `frontend/e2e/` tree driven by
`@playwright/test`, authenticating the one way this codebase actually supports today (a real
Keycloak password-grant + `POST /auth/session`, exactly mirroring the already-existing but
CI-skipped `test_login_keycloak_live.py`) against a brand-new, dedicated "VoltAI E2E Org" (never
the shared "VoltAI Demo Org" every backend integration test also uses). CI gets one new job
(`e2e-test`, with a Keycloak container started via a plain `docker run` step, since GitHub
Actions' `services:` block cannot override a container's command and Keycloak's image needs
`start-dev --import-realm` passed explicitly) and two new steps on the two existing jobs
(`pip-audit`, `npm audit`); the RLS-coverage gate is a plain pytest test added to the existing
`test` job, no CI change needed for it at all.

**Tech Stack:** Same as Fases 2–11 for the backend (Python 3.13, FastAPI, SQLAlchemy 2.0
async/asyncpg, PostgreSQL 16, pytest + pytest-asyncio + httpx + fakeredis) and frontend (Next.js
15, Vitest). One new dev-only dependency: `@playwright/test` (frontend). No new backend runtime
dependency — CORS uses Starlette's own bundled `CORSMiddleware`, already a FastAPI transitive
dependency.

## Conventions note (read this before writing any task in this plan)

Carried forward unchanged from every prior phase's own conventions note:

- A test that asserts `"is_empty"`/an exact row count/"zero X for this org" creates its **own
  freshly-created, uniquely-named organization** (`Organization(name=f"... {uuid.uuid4()}")`),
  never `"VoltAI Demo Org"`. Extended in this phase to the E2E layer: every Playwright spec that
  creates data uses a name suffixed with a run-unique token (`Date.now()`), and every assertion is
  scoped to that specific created entity, never a whole-org count — the same remedy
  `TENANCY_ISOLATION_CHECKLIST.md`'s own "Known issue" section already documented for the backend,
  applied one layer up, because E2E has no raw-SQL fixture/teardown access the way pytest does.
- A DB-touching job/script, even when it writes to tables RLS already protects, still needs its
  own isolation proof — `tenant_scoped_session` usage is never implied by "it's not a route."
  `app/jobs/data_retention.py` gets this exact treatment in Task 5.
- asyncpg fixtures use real `date()`/`datetime()`/`Decimal()` objects, never ISO strings, wherever
  a Python-side value (not raw SQL `text()`) is bound.
- `git add` uses explicit file paths in every task's commit, never `-A`/`.`/`-a`.
- Never mutate `"VoltAI Demo Org"` without a `try`/`finally` — this phase's own backend tests avoid
  the question entirely by always creating their own organization (per the first bullet above), and
  the E2E suite uses a *different*, dedicated org (`"VoltAI E2E Org"`, Task 15) specifically so it
  never touches `"VoltAI Demo Org"` at all.
- Every commit message ends with this plan's own attribution lines (given at the end of this
  document), exactly as every commit in this repository already does.

## Assumptions

1. **Repo state (verified live):** migrations top out at `0059_create_platform_role.py`,
   `docs/decisions/` tops out at `ADR-0026-reports-and-benchmarking-v1-scope.md`. This plan adds
   **zero new migrations** (every Part A gap is closed with existing columns/tables) and four new
   ADRs, `0027`–`0030`.
2. **CORS has never been configured anywhere in this codebase** (`grep -r CORSMiddleware
   backend/app` returns zero hits, confirmed live) — meaning a real browser running the frontend
   on `:3000` against the backend on `:8000` as two separate origins (local dev via
   `docker-compose.yml`, or this plan's own E2E CI job) cannot complete the credentialed
   `fetch(..., {credentials:"include"})` every `lib/api.ts` call already makes; the browser blocks
   it before the request ever leaves the page. This is a pre-existing gap discovered while scoping
   the E2E suite (not something Fase 12 caused), it blocks the very acceptance criterion this phase
   must satisfy ("Suíte E2E completa... rodando contra o app real"), and it is small, well-bounded,
   and squarely about this phase's own charter (testing the real app end-to-end) — so it is closed
   here, documented in **ADR-0027**, rather than deferred.
3. **`architecture.md` §9's own two open items get a V1 scope boundary, documented exactly like
   every prior phase's own narrowing decision (ADR-0020's `integrations.type`, ADR-0026's
   comparability rule):**
   - *Retention enforcement* (**ADR-0028**) applies to exactly two tables: `meter_readings` (the
     highest-volume raw telemetry table) and `notifications` (ephemeral in-app alerts).
     `audit_logs` and `baselines` are **not** candidates — both are append-only at the database
     level (`REVOKE DELETE` + a rejecting trigger, migrations `0011`/`0047`), so a retention job
     could not delete from them even if it tried; their own retention is a legal/archival question
     for infra, documented as out of scope in the same ADR, not silently worked around. A missing
     or non-positive day-count in `retention_policy` means "keep forever" (fail-open — every
     organization created before this phase has `retention_policy = {}` and must keep working
     unchanged), the same fail-open discipline `feature_flags`/ADR-0022 already established.
   - *LGPD export/deletion* (**ADR-0029**) is **self-service only** (`GET /users/me/...`,
     `POST /users/me/...`, no new permission — any authenticated user acts on their own row only).
     Deletion **anonymizes** (`users.email` → `deleted-user-<id>@voltai.invalid`,
     `users.full_name` → `NULL`, `users.status`/every current-org `memberships.status` →
     `'inactive'`) rather than hard-deleting the `users` row — a hard delete would cascade-break
     `audit_logs.user_id`/`action_plans.owner_user_id`/`notifications.user_id` FKs and would
     conflict with `audit_logs`' own append-only legal-trail guarantee this codebase already
     enforces at the database level. This is the standard LGPD "right to erasure via
     anonymization" reading (Art. 16's own legal-obligation/audit-trail carve-out), not a weaker
     substitute. Export/deletion only ever covers data visible in the **session's current
     organization** — this codebase has no "choose organization" step anywhere yet (a pre-existing
     Fase 2 gap ADR-0023's own Assumption 19 already named), so a user with memberships in more
     than one organization must request export/deletion once per organization, documented as a V1
     limitation, not a new one this phase introduces.
4. **Telas 1/2 ("Login", "Seleção de organização") were never built in any of Fases 2–11** —
   verified live: `frontend/app/page.tsx` is still its original Fase-2 placeholder text ("Fase 2
   em construção — autenticação e multi-tenancy. Nenhuma tela de produto ainda"), and no
   `app/login`/`app/select-organization` route exists anywhere in `frontend/app`. `user-journeys.md`
   budgets both telas explicitly. This is a real, material finding for the go-live report, but
   **building two new product screens is out of Fase 12's own charter** (testing/security/
   deployment, not new frontend work from a prior phase) — it is documented prominently in both
   `docs/security-review.md` (Task 13) and `docs/deployment.md`'s go-live checklist (Task 30) as a
   **blocking item for real commercial go-live**, and the E2E suite's own "login" flow (Task 19)
   authenticates via the real Keycloak+`/auth/session` API path instead of a UI the product does
   not have — documented explicitly in **ADR-0030**, never silently worked around.
5. **`scripts/run_integration_polling.py`'s own `_connector_factory` deliberately raises
   `NotImplementedError` for any `active` integration** (verified live, and stated in its own
   docstring) — ADR-0020 scoped real Modbus/MQTT hardware access and vault-resolved credentials
   out of this codebase entirely, so there is no connector this script could actually drive against
   a live integration. Running it as-is against the E2E org's own integration (Task 23) would
   crash the E2E run, not prove anything. This plan adds one dedicated, clearly-labeled, **never
   used in production**, CI/E2E-only script (`scripts/run_integration_polling_for_e2e.py`, Task
   22) that drives the exact same production function,
   `poll_integrations_for_organization`, with a fake connector returning zero readings — the one
   piece of infrastructure ADR-0020 never built, never the heartbeat/notification logic itself,
   which is exercised for real. Documented in **ADR-0030**; `docs/deployment.md` states plainly
   that Module 8 (IoT & Integration Hub) cannot actually poll a live integration in production yet
   for this same reason — another go-live-blocking item surfaced, not silently fixed, since fixing
   it means picking real hardware/vault infrastructure, a client decision ADR-0020 already deferred.
6. **E2E auth is one dedicated Keycloak user (`e2e@voltai.local`) + one dedicated organization
   (`"VoltAI E2E Org"`, seeded by a new `seed_e2e_org`), one role (`org_admin`).** The E2E suite's
   own job is end-to-end *smoke* confidence that the real app's critical paths work together, not
   exhaustive RBAC permutation — that is already the backend integration suite's job (Fase 11's
   own consolidated `test_fase11_rbac_direct_api_calls.py` sweep). Documented as a deliberate scope
   boundary in **ADR-0030**, the same "one reference role, not a matrix" shape ADR-0022 used for
   feature-flag enforcement.
7. **The E2E suite is a single serial critical-path spec** (`frontend/e2e/tests/critical-path.spec.ts`)
   covering 6 of the 7 required journeys as one connected story (unidade → medidor → fatura →
   dashboard → integração → notificação → relatório, in that order, each step depending on state
   the previous one created — a real facility manager's own workflow), plus one standalone spec
   for the 7th (login/session boundary, `auth.spec.ts`, which needs no prior state). This mirrors
   how the journeys actually chain in `user-journeys.md` more faithfully than 7 independent specs
   would, and avoids re-deriving setup state (a site, a utility account) in every file.
8. **CI's new `e2e-test` job runs the frontend as a real production build** (`npm run build` +
   `npm run start`, not `next dev`) against a real `uvicorn` process (no `--reload`) — proving the
   same artifact a real deployment would run, not the dev server. `frontend/Dockerfile` (used by
   `docker-compose.yml`'s own dev loop, bind-mounted source + `next dev`) is left untouched; a new
   `frontend/Dockerfile.prod` (Task 24) is added for `docs/deployment.md`'s own production guidance
   instead, so this phase never risks breaking the existing local dev workflow.
9. **The RLS-coverage checker (Task 20) is a plain pytest test in the existing `test` CI job**,
   not a new CI step — it only reads migration source files (no DB needed), so it runs on every
   push/PR exactly where `TENANCY_ISOLATION_CHECKLIST.md`'s own discipline matters most: the moment
   a new migration is added, before review even starts.

---

## Part A — Close the two documented security gaps + one newly-found one (backend)

### Task 1: ADR-0027 — CORS configuration for browser-based frontend/backend communication

**Files:**
- Create: `docs/decisions/ADR-0027-cors-configuration.md`

**Step 1–4: N/A (a decision record, not code).**

**Step 5: Write the ADR**

```markdown
# ADR-0027: CORS is explicitly configured, never wildcard, never implicit

**Status:** Accepted
**Context:** `app/main.py` has never added `CORSMiddleware` (verified live: zero hits for
`CORSMiddleware`/`allow_origins` anywhere in `backend/app`). `frontend/lib/api.ts` calls the API
with `credentials: "include"` on every request, and `docker-compose.yml`'s own topology serves the
frontend on `:3000` and the API on `:8000` as two separate browser origins. A browser refuses a
credentialed cross-origin `fetch` with no `Access-Control-Allow-Origin`/
`Access-Control-Allow-Credentials` response headers before the request body is ever sent — meaning
no real browser session has ever been able to complete a single API call against this stack's own
documented dev topology, discovered while scoping Fase 12's own E2E suite (this phase's own
acceptance criterion: "rodando contra o app real").
**Decision:**
1. `app/main.py` adds Starlette's bundled `CORSMiddleware` (no new dependency) with
   `allow_credentials=True` and an explicit, configurable origin allowlist —
   `Settings.cors_allowed_origins` (comma-separated, env var `VOLTAI_CORS_ALLOWED_ORIGINS`,
   defaulting to `"http://localhost:3000"`, the dev/E2E topology). **Never**
   `allow_origins=["*"]`: browsers reject a wildcard origin combined with credentials outright
   (CORS spec), so that combination would not even work, let alone be a meaningful "fix."
2. Production deploys set `VOLTAI_CORS_ALLOWED_ORIGINS` to the real frontend origin(s)
   (`docs/deployment.md`). A reverse proxy that serves both frontend and backend under one origin
   (no CORS needed at all) remains a valid, even preferable, production topology this ADR does not
   rule out — the middleware is a no-op in that case since the browser never treats the request as
   cross-origin.
**Consequences:** Every existing test that drives the app via an in-process `httpx.AsyncClient`
(every backend integration test) is unaffected — CORS is a browser-enforced policy, never applied
to server-to-server or in-process ASGI calls. Only a real browser (this phase's own new E2E suite)
is affected, and only for the better.
**Revisit when:** a second frontend origin (e.g. a staging domain) needs to be added — extend the
comma-separated list, never switch to a wildcard.
```

**Step 5: Commit**
`git add docs/decisions/ADR-0027-cors-configuration.md && git commit -m "docs: add ADR-0027 (CORS configuration)"`

---

### Task 2: Wire `CORSMiddleware` + add `Settings.cors_allowed_origins`

**Files:**
- Modify: `backend/app/config.py`
- Modify: `backend/app/main.py`
- Test: `backend/tests/integration/test_cors_configuration.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_cors_configuration.py
import pytest
from httpx import ASGITransport, AsyncClient
from app.main import app


@pytest.mark.asyncio
async def test_allowed_origin_gets_cors_headers_on_a_real_request():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/healthz", headers={"Origin": "http://localhost:3000"})
    assert resp.headers.get("access-control-allow-origin") == "http://localhost:3000"
    assert resp.headers.get("access-control-allow-credentials") == "true"


@pytest.mark.asyncio
async def test_an_unlisted_origin_gets_no_cors_header_at_all():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/healthz", headers={"Origin": "http://evil.example.com"})
    assert "access-control-allow-origin" not in resp.headers
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_cors_configuration.py -x`
Expected: FAIL — no `access-control-allow-origin` header present for either request (no
`CORSMiddleware` registered yet).

**Step 3: Write minimal implementation**

In `backend/app/config.py`, add one field to `Settings`:
```python
    cors_allowed_origins: str = "http://localhost:3000"
```

In `backend/app/main.py`, add the middleware (right after `create_app` constructs `application`,
before any router is included):
```python
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.config import settings
from app.api.routes_health import router as health_router
# ... (every existing import stays unchanged)


def create_app() -> FastAPI:
    application = FastAPI(title="VoltAI Enterprise API")
    application.add_middleware(
        CORSMiddleware,
        allow_origins=[o.strip() for o in settings.cors_allowed_origins.split(",") if o.strip()],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    application.include_router(health_router)
    # ... (every existing include_router call stays unchanged)
```

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/integration/test_cors_configuration.py -x`
Expected: PASS

**Step 5: Commit**
`git add backend/app/config.py backend/app/main.py backend/tests/integration/test_cors_configuration.py && git commit -m "fix: configure CORS explicitly (ADR-0027) -- no browser session could call the API cross-origin before this"`

---

### Task 3: ADR-0028 — Data retention enforcement V1 scope

**Files:**
- Create: `docs/decisions/ADR-0028-data-retention-enforcement.md`

**Step 5: Write the ADR**

```markdown
# ADR-0028: Retention enforcement V1 covers exactly `meter_readings`/`notifications`, fail-open

**Status:** Accepted
**Context:** `organizations.retention_policy jsonb` has existed since Fase 11 (migration `0058`)
but nothing has ever read it to actually delete anything (`architecture.md` §9's own "política de
retenção... configurável" was schema-only). `audit_logs` (migration `0011`) and `baselines`
(migration `0047`) are both append-only at the database level (`REVOKE UPDATE, DELETE` + a
rejecting trigger) — a retention job could not delete from either even if asked to.
**Decision:**
1. `retention_policy`'s shape is fixed as of this ADR:
   `{"meter_readings_days": <int>|null, "notifications_days": <int>|null}`. A missing key, `null`,
   or a non-positive value means **keep forever** (fail-open — every organization predating this
   phase has `retention_policy = {}` and is completely unaffected). `app/analytics/
   retention_policy.py::resolve_retention_cutoffs` is the one pure function that performs this
   resolution; `app/jobs/data_retention.py::enforce_retention_for_organization` is the one
   DB-touching caller, mirroring `action_plan_overdue.py`'s exact "pure resolver + job" split.
2. `meter_readings` rows older than `now() - meter_readings_days` and `notifications` rows older
   than `now() - notifications_days` (by `ts`/`created_at` respectively) are hard-deleted, scoped
   to one organization per run via `tenant_scoped_session` (RLS-enforced, the same mechanism every
   other write path in this codebase uses).
3. `audit_logs` and `baselines` are explicitly **out of scope** — not a gap, a database-enforced
   impossibility this ADR documents rather than works around. Their own retention (archival, not
   deletion) is an infra/legal decision for the client, same as backups (§9's own "backup
   automatizado").
**Consequences:** An organization with `retention_policy = {}` (every pre-existing one) is
completely unaffected — nothing is ever deleted for it until an admin explicitly opts in via
`PATCH /organizations/me`. There is no UI for setting `retention_policy` yet (`organizations.
manage`'s existing `PATCH /organizations/me` already accepts it as an opaque dict per Fase 11's own
Assumption 20 — this ADR gives that opaque dict its first real meaning, nothing more); a
dedicated settings screen is a reasonable, non-blocking follow-up, not required for enforcement to
work via direct API call today.
**Revisit when:** a third table needs retention coverage, or the client needs per-table retention
finer than two keys — extend `RETENTION_POLICY_KEYS`, never add a third ad-hoc mechanism.
```

**Step 5: Commit**
`git add docs/decisions/ADR-0028-data-retention-enforcement.md && git commit -m "docs: add ADR-0028 (data retention enforcement V1 scope)"`

---

### Task 4: `resolve_retention_cutoffs` pure function

**Files:**
- Create: `backend/app/analytics/retention_policy.py`
- Test: `backend/tests/test_retention_policy.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_retention_policy.py
from datetime import datetime, timedelta, timezone
from app.analytics.retention_policy import resolve_retention_cutoffs


def test_resolves_a_configured_day_count_to_a_cutoff_datetime():
    now = datetime(2027, 1, 1, tzinfo=timezone.utc)
    cutoffs = resolve_retention_cutoffs({"meter_readings_days": 30}, now)
    assert cutoffs["meter_readings_days"] == now - timedelta(days=30)


def test_missing_key_means_keep_forever():
    now = datetime(2027, 1, 1, tzinfo=timezone.utc)
    cutoffs = resolve_retention_cutoffs({}, now)
    assert cutoffs["meter_readings_days"] is None
    assert cutoffs["notifications_days"] is None


def test_zero_or_negative_days_also_means_keep_forever_not_delete_everything():
    now = datetime(2027, 1, 1, tzinfo=timezone.utc)
    assert resolve_retention_cutoffs({"notifications_days": 0}, now)["notifications_days"] is None
    assert resolve_retention_cutoffs({"notifications_days": -5}, now)["notifications_days"] is None


def test_a_non_integer_value_is_ignored_defensively_rather_than_crashing():
    now = datetime(2027, 1, 1, tzinfo=timezone.utc)
    cutoffs = resolve_retention_cutoffs({"meter_readings_days": "thirty"}, now)
    assert cutoffs["meter_readings_days"] is None
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/test_retention_policy.py -x`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.analytics.retention_policy'`

**Step 3: Write minimal implementation**
```python
# backend/app/analytics/retention_policy.py
"""ADR-0028: resolves an organization's retention_policy JSONB into concrete cutoff datetimes
for the one job that enforces it, app/jobs/data_retention.py. Pure, DB-free -- the job is the
only caller that touches Postgres."""
from datetime import datetime, timedelta

RETENTION_POLICY_KEYS = ("meter_readings_days", "notifications_days")


def resolve_retention_cutoffs(policy: dict, now: datetime) -> dict[str, datetime | None]:
    """Missing/null/non-positive values mean "keep forever" (fail-open, ADR-0028) -- every
    organization created before this phase has retention_policy == {} and must keep working
    exactly as before (nothing is ever deleted for it)."""
    cutoffs: dict[str, datetime | None] = {}
    for key in RETENTION_POLICY_KEYS:
        days = policy.get(key)
        if not isinstance(days, int) or isinstance(days, bool) or days <= 0:
            cutoffs[key] = None
        else:
            cutoffs[key] = now - timedelta(days=days)
    return cutoffs
```

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/test_retention_policy.py -x`
Expected: PASS

**Step 5: Commit**
`git add backend/app/analytics/retention_policy.py backend/tests/test_retention_policy.py && git commit -m "feat: add resolve_retention_cutoffs pure function (ADR-0028)"`

---

### Task 5: `enforce_retention_for_organization` job + two-org isolation proof

**Files:**
- Create: `backend/app/jobs/data_retention.py`
- Test: `backend/tests/integration/test_run_data_retention_job.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_run_data_retention_job.py
import uuid
from datetime import datetime, timedelta, timezone
import pytest
from sqlalchemy import text
from app.db import tenant_scoped_session
from app.jobs.data_retention import enforce_retention_for_organization


async def _make_org_with_policy(policy: dict) -> str:
    async for session in tenant_scoped_session(None):
        org_id = (await session.execute(text(
            "INSERT INTO organizations (name, retention_policy) VALUES (:n, :p) RETURNING id"),
            {"n": f"Retention Org {uuid.uuid4()}", "p": policy})).scalar()
        await session.commit()
    return str(org_id)


async def _seed_meter_reading(org_id: str, ts: datetime) -> str:
    async for session in tenant_scoped_session(org_id):
        site_id = (await session.execute(text(
            "INSERT INTO sites (organization_id, name, area_m2) VALUES (:o, 'Ret Site', 10) "
            "RETURNING id"), {"o": org_id})).scalar()
        meter_id = (await session.execute(text(
            "INSERT INTO meters (organization_id, site_id, serial_number, meter_type, unit) "
            "VALUES (:o, :s, :sn, 'submeter', 'kWh') RETURNING id"),
            {"o": org_id, "s": site_id, "sn": f"SN-{uuid.uuid4()}"})).scalar()
        reading_id = (await session.execute(text(
            "INSERT INTO meter_readings (organization_id, meter_id, ts, value, unit, "
            "reading_type) VALUES (:o, :m, :ts, 1.0, 'kWh', 'interval') RETURNING id"),
            {"o": org_id, "m": meter_id, "ts": ts})).scalar()
        await session.commit()
    return str(reading_id)


@pytest.mark.asyncio
async def test_job_deletes_meter_readings_older_than_the_configured_cutoff_only():
    org_id = await _make_org_with_policy({"meter_readings_days": 30})
    now = datetime.now(timezone.utc)
    await _seed_meter_reading(org_id, now - timedelta(days=60))
    new_reading = await _seed_meter_reading(org_id, now - timedelta(days=1))

    deleted = await enforce_retention_for_organization(org_id)
    assert deleted == {"meter_readings": 1, "notifications": 0}

    async for session in tenant_scoped_session(org_id):
        remaining = (await session.execute(text("SELECT id FROM meter_readings"))).scalars().all()
    assert [str(r) for r in remaining] == [new_reading]


@pytest.mark.asyncio
async def test_running_for_org_a_never_deletes_org_bs_old_rows():
    org_a = await _make_org_with_policy({"meter_readings_days": 30})
    org_b = await _make_org_with_policy({"meter_readings_days": 30})
    now = datetime.now(timezone.utc)
    await _seed_meter_reading(org_a, now - timedelta(days=60))
    old_reading_b = await _seed_meter_reading(org_b, now - timedelta(days=60))

    await enforce_retention_for_organization(org_a)

    async for session in tenant_scoped_session(org_b):
        still_there = (await session.execute(
            text("SELECT id FROM meter_readings WHERE id = :r"), {"r": old_reading_b})).first()
    assert still_there is not None
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_run_data_retention_job.py -x`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.jobs.data_retention'`

**Step 3: Write minimal implementation**
```python
# backend/app/jobs/data_retention.py
"""ADR-0028: deletes meter_readings/notifications rows older than the organization's own
retention_policy. audit_logs/baselines are never touched here -- both are append-only at the
database level (REVOKE DELETE + a rejecting trigger), so a DELETE against either would raise, not
silently no-op; this job's own scope boundary matches what the database would even allow."""
from datetime import datetime, timezone
from sqlalchemy import delete, select
from app.analytics.retention_policy import resolve_retention_cutoffs
from app.db import tenant_scoped_session
from app.models.meter_reading import MeterReading
from app.models.notification import Notification
from app.models.organization import Organization


async def enforce_retention_for_organization(organization_id: str) -> dict[str, int]:
    deleted = {"meter_readings": 0, "notifications": 0}
    now = datetime.now(timezone.utc)
    async for session in tenant_scoped_session(organization_id):
        org = (await session.execute(
            select(Organization).where(Organization.id == organization_id))).scalar_one()
        cutoffs = resolve_retention_cutoffs(org.retention_policy or {}, now)

        if cutoffs["meter_readings_days"] is not None:
            result = await session.execute(
                delete(MeterReading).where(
                    MeterReading.organization_id == organization_id,
                    MeterReading.ts < cutoffs["meter_readings_days"],
                )
            )
            deleted["meter_readings"] = result.rowcount or 0

        if cutoffs["notifications_days"] is not None:
            result = await session.execute(
                delete(Notification).where(
                    Notification.organization_id == organization_id,
                    Notification.created_at < cutoffs["notifications_days"],
                )
            )
            deleted["notifications"] = result.rowcount or 0

        await session.commit()
    return deleted
```

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/integration/test_run_data_retention_job.py -x`
Expected: PASS

**Step 5: Commit**
`git add backend/app/jobs/data_retention.py backend/tests/integration/test_run_data_retention_job.py && git commit -m "feat: add data retention enforcement job (ADR-0028)"`

---

### Task 6: Retention job idempotency + fail-open regression tests

**Files:**
- Modify: `backend/tests/integration/test_run_data_retention_job.py`

**Step 1: Write the failing tests**

Append to the file created in Task 5:
```python
@pytest.mark.asyncio
async def test_job_is_idempotent_a_second_run_deletes_nothing_more():
    org_id = await _make_org_with_policy({"meter_readings_days": 30})
    now = datetime.now(timezone.utc)
    await _seed_meter_reading(org_id, now - timedelta(days=60))

    first = await enforce_retention_for_organization(org_id)
    second = await enforce_retention_for_organization(org_id)
    assert first == {"meter_readings": 1, "notifications": 0}
    assert second == {"meter_readings": 0, "notifications": 0}


@pytest.mark.asyncio
async def test_default_empty_policy_never_deletes_anything_fail_open():
    org_id = await _make_org_with_policy({})
    now = datetime.now(timezone.utc)
    await _seed_meter_reading(org_id, now - timedelta(days=3650))

    deleted = await enforce_retention_for_organization(org_id)
    assert deleted == {"meter_readings": 0, "notifications": 0}
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_run_data_retention_job.py -x`
Expected: both new tests FAIL only if Task 5's implementation were wrong — run this to confirm
they currently PASS already (Task 5's implementation already satisfies them); this task exists to
make the idempotency/fail-open guarantees explicit, permanent regression tests, not to fix a bug.

**Step 3: N/A — no implementation change needed.**

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/integration/test_run_data_retention_job.py -x`
Expected: PASS (6 tests total in this file)

**Step 5: Commit**
`git add backend/tests/integration/test_run_data_retention_job.py && git commit -m "test: add idempotency and fail-open regression tests for the retention job"`

---

### Task 7: `scripts/run_data_retention.py` CLI wrapper

**Files:**
- Create: `backend/scripts/run_data_retention.py`

**Step 1–4: N/A (no dedicated test — mirrors `scripts/run_action_plan_overdue_check.py`'s own
precedent of leaving the thin CLI wrapper untested, only the job function itself).**

**Step 5: Write the implementation and commit**
```python
# backend/scripts/run_data_retention.py
import argparse
import asyncio
from sqlalchemy import select
from app.db import AsyncSessionLocal
from app.jobs.data_retention import enforce_retention_for_organization
from app.models.organization import Organization


async def main(organization_id: str | None) -> None:
    if organization_id is not None:
        org_ids = [organization_id]
    else:
        async with AsyncSessionLocal() as session:
            org_ids = [str(o.id) for o in (await session.execute(select(Organization))).scalars().all()]

    totals = {"meter_readings": 0, "notifications": 0}
    for org_id in org_ids:
        deleted = await enforce_retention_for_organization(org_id)
        totals["meter_readings"] += deleted["meter_readings"]
        totals["notifications"] += deleted["notifications"]
    print(f"Retention enforcement complete: {totals['meter_readings']} meter reading(s), "
          f"{totals['notifications']} notification(s) deleted across {len(org_ids)} organization(s).")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run the Fase 12 data-retention enforcement job.")
    parser.add_argument("--organization-id", default=None,
                         help="Run for a single organization; omit to run for every organization.")
    args = parser.parse_args()
    asyncio.run(main(args.organization_id))
```
`git add backend/scripts/run_data_retention.py && git commit -m "feat: add scripts/run_data_retention.py CLI wrapper"`

---

### Task 8: ADR-0029 — LGPD personal-data export/deletion V1 scope

**Files:**
- Create: `docs/decisions/ADR-0029-lgpd-personal-data-export-deletion.md`

**Step 5: Write the ADR**
```markdown
# ADR-0029: LGPD export/deletion V1 is self-service, anonymization-based, current-org-scoped

**Status:** Accepted
**Context:** `architecture.md` §9 names "processo de exportação/exclusão de dados pessoais sob
pedido do titular" as a requirement; nothing in this codebase implements it yet (verified live:
no `personal-data` route exists anywhere). The data subject (`users` row) has personal data spread
across `users`, `memberships`, `notifications.user_id`, `action_plans.owner_user_id`, and
`audit_logs.user_id` — the last of which is append-only by design (migration `0011`) and is this
codebase's own legal audit trail.
**Decision:**
1. **Export** (`GET /users/me/personal-data-export`) returns the requesting user's own profile,
   their membership in the session's current organization, their notifications, and the action
   plans they own — plus an explicit note that `audit_logs` entries mentioning them are retained
   under LGPD Art. 16's own legal-obligation/audit-trail exception and are neither exported nor
   deletable. **Self-service only** — no `require_permission(...)` beyond being authenticated,
   since a user is always entitled to their own data regardless of their organization's role grants
   (an `executive_viewer` with zero admin permissions can still export/delete their own data).
2. **Deletion** (`POST /users/me/personal-data-deletion`) anonymizes rather than hard-deletes:
   `users.email` → `deleted-user-<id>@voltai.invalid`, `users.full_name` → `NULL`,
   `users.status`/the current-org `memberships.status` → `'inactive'`, and the calling session is
   immediately invalidated (logged out) as part of the same request. The `users.id` row itself is
   never deleted — doing so would cascade-break `audit_logs`'s own immutable FK references, the
   exact conflict `audit_logs`' append-only guarantee (migration `0011`) exists to prevent being
   silently bypassed.
3. **Scope is the session's current organization only** — this codebase has no multi-organization
   switcher anywhere yet (Fase 2's own pre-existing gap, already named in ADR-0023's Assumption
   19); a user belonging to more than one organization repeats the request once per organization.
**Consequences:** `audit_logs` rows attributing an action to an anonymized user still show the
*old* `user_id` (a FK, unaffected by the email/name change) — this is correct and intended: the
audit trail must keep proving who did what, even after that person's PII is scrubbed from their own
profile row. No dedicated frontend screen ships in V1 — the process requirement is satisfied by a
real, working API a support/compliance workflow can call directly; a self-service UI is a
reasonable, non-blocking follow-up.
**Revisit when:** the client needs an admin-initiated deletion on behalf of someone who can no
longer authenticate themselves (e.g. a departed employee) — a new, permission-gated admin route,
never a relaxation of this ADR's anonymization approach.
```

**Step 5: Commit**
`git add docs/decisions/ADR-0029-lgpd-personal-data-export-deletion.md && git commit -m "docs: add ADR-0029 (LGPD personal-data export/deletion V1 scope)"`

---

### Task 9: `GET /users/me/personal-data-export`

**Files:**
- Create: `backend/app/api/routes_users.py`
- Modify: `backend/app/main.py`
- Test: `backend/tests/integration/test_personal_data_export_route.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_personal_data_export_route.py
import uuid
import pytest
from httpx import ASGITransport, AsyncClient
from fakeredis.aioredis import FakeRedis
from sqlalchemy import select, text
from app.main import app
from app.auth import dependencies
from app.auth.cookies import COOKIE_NAME, sign_session_id
from app.auth.session import SessionStore
from app.db import AsyncSessionLocal, tenant_scoped_session
from app.models.role import Role
from app.models.user import User
from app.models.membership import Membership


async def _cookie_for_new_user(monkeypatch, role_name: str) -> tuple[str, str, str]:
    suffix = uuid.uuid4()
    async for session in tenant_scoped_session(None):
        org_id = (await session.execute(text(
            "INSERT INTO organizations (name) VALUES (:n) RETURNING id"),
            {"n": f"PD Export Org {suffix}"})).scalar()
        await session.commit()
    async with AsyncSessionLocal() as session:
        role = (await session.execute(select(Role).where(
            Role.name == role_name, Role.organization_id.is_(None)))).scalar_one()
        user = User(email=f"pd-export-{suffix}@test.local", full_name="PD Export User")
        session.add(user)
        await session.flush()
        session.add(Membership(organization_id=org_id, user_id=user.id, role_id=role.id,
                                status="active"))
        await session.commit()
        user_id = user.id

    fake = FakeRedis()
    monkeypatch.setattr(dependencies, "get_redis", lambda: fake)
    store = SessionStore(fake)
    session_id = await store.create({"user_id": str(user_id), "organization_id": str(org_id)})
    return sign_session_id(session_id), str(user_id), str(org_id)


@pytest.mark.asyncio
async def test_export_returns_the_callers_own_profile_and_a_legal_retention_note(monkeypatch):
    cookie, user_id, _ = await _cookie_for_new_user(monkeypatch, "executive_viewer")
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test",
                            cookies={COOKIE_NAME: cookie}) as client:
        resp = await client.get("/users/me/personal-data-export")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["profile"]["id"] == user_id
    assert "audit_logs" in body["note"]


@pytest.mark.asyncio
async def test_export_never_includes_another_users_notifications(monkeypatch):
    cookie_a, user_a_id, org_id = await _cookie_for_new_user(monkeypatch, "org_admin")
    _, user_b_id, _ = await _cookie_for_new_user(monkeypatch, "org_admin")

    async for session in tenant_scoped_session(org_id):
        await session.execute(text(
            "INSERT INTO notifications (organization_id, user_id, type, severity, title, body, "
            "channel, status) VALUES (:o, :u, 'system', 'low', 'x', 'x', 'in_app', 'sent')"),
            {"o": org_id, "u": user_b_id})
        await session.commit()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test",
                            cookies={COOKIE_NAME: cookie_a}) as client:
        resp = await client.get("/users/me/personal-data-export")
    assert resp.json()["notifications"] == []
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_personal_data_export_route.py -x`
Expected: FAIL — `404 Not Found` (route does not exist yet).

**Step 3: Write minimal implementation**
```python
# backend/app/api/routes_users.py
import uuid
from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.auth.dependencies import get_current_session
from app.db import get_db_for_session
from app.models.action_plan import ActionPlan
from app.models.membership import Membership
from app.models.notification import Notification
from app.models.user import User

router = APIRouter(tags=["users"])

AUDIT_LOG_RETENTION_NOTE = (
    "Registros de auditoria (audit_logs) que mencionam este usuário são mantidos por obrigação "
    "legal/trilha de auditoria (LGPD art. 16) -- não são incluídos nesta exportação nem afetados "
    "pela exclusão de dados pessoais abaixo."
)
SCOPE_NOTE = (
    "Esta exportação cobre apenas dados visíveis na organização da sessão atual (limitação V1 -- "
    "não há seletor de organização nesta versão; ADR-0029)."
)


def _user_to_dict(user: User) -> dict:
    return {
        "id": str(user.id), "email": user.email, "full_name": user.full_name,
        "status": user.status, "mfa_enrolled": user.mfa_enrolled,
        "last_login_at": user.last_login_at.isoformat() if user.last_login_at else None,
        "created_at": user.created_at.isoformat(),
    }


@router.get("/users/me/personal-data-export")
async def export_my_personal_data(
    session: dict = Depends(get_current_session),
    db: AsyncSession = Depends(get_db_for_session),
):
    user_id = uuid.UUID(session["user_id"])
    organization_id = uuid.UUID(session["organization_id"])

    user = await db.get(User, user_id)
    membership = (await db.execute(select(Membership).where(
        Membership.user_id == user_id, Membership.organization_id == organization_id,
    ))).scalar_one_or_none()
    notifications = (await db.execute(select(Notification).where(
        Notification.user_id == user_id))).scalars().all()
    action_plans = (await db.execute(select(ActionPlan).where(
        ActionPlan.owner_user_id == user_id))).scalars().all()

    return {
        "profile": _user_to_dict(user),
        "membership": None if membership is None else {
            "organization_id": str(membership.organization_id),
            "status": membership.status,
            "joined_at": membership.joined_at.isoformat() if membership.joined_at else None,
        },
        "notifications": [
            {"id": str(n.id), "type": n.type, "severity": n.severity, "title": n.title,
             "status": n.status, "created_at": n.created_at.isoformat()}
            for n in notifications
        ],
        "action_plans_owned": [
            {"id": str(p.id), "title": p.title, "status": p.status,
             "due_date": p.due_date.isoformat()}
            for p in action_plans
        ],
        "note": AUDIT_LOG_RETENTION_NOTE,
        "scope_note": SCOPE_NOTE,
    }
```

In `backend/app/main.py`, add the import and the `include_router` call:
```python
from app.api.routes_users import router as users_router
# ...
    application.include_router(users_router)
```

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/integration/test_personal_data_export_route.py -x`
Expected: PASS

**Step 5: Commit**
`git add backend/app/api/routes_users.py backend/app/main.py backend/tests/integration/test_personal_data_export_route.py && git commit -m "feat: add GET /users/me/personal-data-export (ADR-0029)"`

---

### Task 10: `POST /users/me/personal-data-deletion`

**Files:**
- Modify: `backend/app/api/routes_users.py`
- Test: `backend/tests/integration/test_personal_data_deletion_route.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_personal_data_deletion_route.py
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, text
from app.main import app
from app.auth.cookies import COOKIE_NAME
from app.db import tenant_scoped_session
from app.models.audit_log import AuditLog
from app.models.user import User
from tests.integration.test_personal_data_export_route import _cookie_for_new_user


@pytest.mark.asyncio
async def test_deletion_anonymizes_profile_and_deactivates_the_current_membership(monkeypatch):
    cookie, user_id, org_id = await _cookie_for_new_user(monkeypatch, "org_admin")
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test",
                            cookies={COOKIE_NAME: cookie}) as client:
        resp = await client.post("/users/me/personal-data-deletion")
    assert resp.status_code == 200, resp.text

    async for session in tenant_scoped_session(org_id):
        row = (await session.execute(text(
            "SELECT email, full_name, status FROM users WHERE id = :u"), {"u": user_id})).one()
        membership_row = (await session.execute(text(
            "SELECT status FROM memberships WHERE user_id = :u AND organization_id = :o"),
            {"u": user_id, "o": org_id})).one()
    assert row.email == f"deleted-user-{user_id}@voltai.invalid"
    assert row.full_name is None
    assert row.status == "inactive"
    assert membership_row.status == "inactive"


@pytest.mark.asyncio
async def test_deletion_invalidates_the_current_session_immediately(monkeypatch):
    cookie, _, _ = await _cookie_for_new_user(monkeypatch, "org_admin")
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test",
                            cookies={COOKIE_NAME: cookie}) as client:
        await client.post("/users/me/personal-data-deletion")
        resp = await client.get("/users/me/personal-data-export")
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_deletion_writes_an_audit_log_entry_for_the_users_table(monkeypatch):
    cookie, user_id, org_id = await _cookie_for_new_user(monkeypatch, "org_admin")
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test",
                            cookies={COOKIE_NAME: cookie}) as client:
        await client.post("/users/me/personal-data-deletion")

    async for session in tenant_scoped_session(org_id):
        rows = (await session.execute(select(AuditLog).where(
            AuditLog.entity_type == "users", AuditLog.entity_id == user_id, AuditLog.action == "update"
        ))).scalars().all()
    assert len(rows) >= 1


@pytest.mark.asyncio
async def test_a_role_with_no_admin_permission_can_still_delete_their_own_data(monkeypatch):
    cookie, _, _ = await _cookie_for_new_user(monkeypatch, "executive_viewer")
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test",
                            cookies={COOKIE_NAME: cookie}) as client:
        resp = await client.post("/users/me/personal-data-deletion")
    assert resp.status_code == 200, resp.text
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_personal_data_deletion_route.py -x`
Expected: FAIL — `404 Not Found` (route does not exist yet).

**Step 3: Write minimal implementation**

Append to `backend/app/api/routes_users.py`:
```python
from fastapi import Cookie, Response
from app.auth.cookies import COOKIE_NAME, unsign_session_id
from app.auth.session import SessionStore
from app.core.redis import get_redis


@router.post("/users/me/personal-data-deletion")
async def delete_my_personal_data(
    response: Response,
    session: dict = Depends(get_current_session),
    voltai_session: str | None = Cookie(default=None, alias=COOKIE_NAME),
    db: AsyncSession = Depends(get_db_for_session),
):
    user_id = uuid.UUID(session["user_id"])
    organization_id = uuid.UUID(session["organization_id"])

    user = await db.get(User, user_id)
    user.email = f"deleted-user-{user.id}@voltai.invalid"
    user.full_name = None
    user.status = "inactive"

    memberships = (await db.execute(select(Membership).where(
        Membership.user_id == user_id, Membership.organization_id == organization_id,
    ))).scalars().all()
    for membership in memberships:
        membership.status = "inactive"
    await db.commit()

    session_id = unsign_session_id(voltai_session)
    store = SessionStore(get_redis())
    await store.delete(session_id)
    response.delete_cookie(COOKIE_NAME)

    return {"status": "anonymized", "user_id": str(user.id)}
```

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/integration/test_personal_data_deletion_route.py -x`
Expected: PASS

**Step 5: Commit**
`git add backend/app/api/routes_users.py backend/tests/integration/test_personal_data_deletion_route.py && git commit -m "feat: add POST /users/me/personal-data-deletion (ADR-0029)"`

---

### Task 11: Update `TENANCY_ISOLATION_CHECKLIST.md` for Fase 12

**Files:**
- Modify: `backend/tests/TENANCY_ISOLATION_CHECKLIST.md`

**Step 1–4: N/A (documentation only).**

**Step 5: Append the Fase 12 section and commit**
```markdown
## Fase 12 (testes, segurança, implantação) coverage

Fase 12 adds **zero new tables and zero new migrations** — both of Part A's gaps are closed with
code that reads/writes existing, already-RLS-protected tables:

- `app/jobs/data_retention.py::enforce_retention_for_organization` is this phase's own instance of
  "a job writes to an existing RLS-protected table through a new code path" (Fase 9/10/11's own
  precedent) — proven directly by `tests/integration/test_run_data_retention_job.py`'s own
  cross-org test (`test_running_for_org_a_never_deletes_org_bs_old_rows`), following the exact
  same shape every prior phase's own job isolation test used.
- `app/api/routes_users.py`'s two routes operate on `users`/`memberships`/`notifications`/
  `action_plans` scoped by the caller's own `user_id` (and, for `memberships`, the session's own
  `organization_id`) — never a new RLS policy, since both tables already had one; isolation here
  is an *ownership* check layered on top of RLS, the same shape `notifications`' own
  `user_id == session["user_id"]` scoping has used since Fase 8. Proven directly by
  `test_personal_data_export_route.py::test_export_never_includes_another_users_notifications`.

Fase 13 and beyond must follow the exact same pattern for any new table, and should additionally
note this phase's own "zero new tables, still needs its own isolation proof" instance as evidence
that the checklist applies to every DB-touching code path, not only ones that ship a migration.
```

`git add backend/tests/TENANCY_ISOLATION_CHECKLIST.md && git commit -m "docs: add Fase 12 coverage section to TENANCY_ISOLATION_CHECKLIST.md"`

---

## Part B — Formal security review document

### Task 12: Write `docs/security-review.md`

**Files:**
- Create: `docs/security-review.md`

**Step 1–4: N/A (a report, not code).**

**Step 5: Write the document**

```markdown
# VoltAI Enterprise — Revisão de Segurança (Fase 12)

Cruzamento item a item contra `docs/architecture.md` §9, com o teste/código que comprova cada
afirmação. Três categorias: **implementado e testado**, **implementado sem teste dedicado**, e
**lacuna** (fechada nesta fase ou documentada como decisão de escopo).

## 1. Criptografia em trânsito (TLS 1.2+) e em repouso

**Em trânsito:** responsabilidade de infraestrutura (terminação TLS no load balancer/reverse
proxy), não de código de aplicação — ver `docs/deployment.md` §"TLS" para o checklist de
implantação. Não há teste de aplicação possível para isto; é verificado no ambiente de produção,
não no código.

**Em repouso:** a extensão `pgcrypto` é criada desde a Fase 2 (migration `0001`), mas **nunca foi
aplicada a nenhuma coluna** (verificado ao vivo: `credential_ref` em `integrations` é `Text` puro).
Isto é uma decisão de escopo já documentada, não uma lacuna nova: ADR-0020 já registrou
explicitamente que a resolução real de um cofre de segredos é uma decisão de infraestrutura do
cliente ainda pendente, e que `pgcrypto`'s own encryption não seria "fiada" (stub) sem esse produto
escolhido. **Status: decisão de escopo documentada (ADR-0020), não uma lacuna desta fase.**

## 2. MFA via provedor OIDC

Implementado por desenho — este codebase nunca implementa MFA próprio; o Keycloak (`docker-
compose.yml`'s `keycloak` service) é o único provedor OIDC, e `app/auth/oidc.py::validate_id_token`
valida o `id_token` emitido por ele. **Status: implementado, testado** indiretamente via
`tests/integration/test_login_keycloak_live.py` (skipped em CI por padrão, requer Keycloak vivo —
ver `docs/deployment.md` para como rodá-lo manualmente antes de um go-live).

## 3. RBAC avaliado sempre no backend

Toda rota sensível depende de `require_permission(...)` (`app/auth/dependencies.py`), nunca apenas
de esconder um botão no frontend. **Status: implementado e testado** — além do teste dedicado de
cada rota desde a Fase 2, a Fase 11 adicionou uma varredura consolidada,
`backend/tests/integration/test_fase11_rbac_direct_api_calls.py`, que chama cada endpoint sensível
diretamente via API com uma sessão sem a permissão exigida e confirma 403 em todos eles.

## 4. Logs de auditoria imutáveis (append-only)

`audit_logs` tem `REVOKE UPDATE, DELETE` + um trigger de rejeição desde a migration `0011`.
**Status: implementado e testado** — `tests/integration/test_audit_logs_append_only.py` (dois
testes, um `UPDATE` e um `DELETE`, ambos esperando exceção).

## 5. Backup automatizado (point-in-time recovery) + versionamento de object storage

Responsabilidade de infraestrutura, não de código de aplicação (não há nenhum backup implementado
em nenhuma linha deste codebase, nem deveria haver — backup de banco é uma política operacional do
provedor de hospedagem/banco gerenciado). **Status: lacuna de infraestrutura, documentada no
checklist de go-live de `docs/deployment.md`, não fechável em código.**

## 6. Cofre de credenciais de integrações IoT

`integrations.credential_ref` é uma string opaca; nenhuma rota jamais aceita um valor de
credencial em texto puro em um campo de senha/token (ADR-0020). **Status: implementado e testado**
— `tests/integration/test_integrations_route_cross_org_isolation.py` e o próprio `ADR-0020`
documentam que a resolução real para um cofre de segredos de produção é uma decisão de
infraestrutura do cliente ainda pendente (mesma lacuna do item 1 acima — a mesma causa raiz, um
único item de ação para o cliente, não duas lacunas independentes).

## 7. Política de retenção de dados configurável por organização — LACUNA FECHADA NESTA FASE

Antes desta fase, `organizations.retention_policy` existia (migration `0058`, Fase 11) mas nunca
era lida por nenhum código. **Fechada nesta fase:** `app/jobs/data_retention.py` (Tasks 3–7 deste
plano, ADR-0028) agora aplica a política a `meter_readings`/`notifications`, com fail-open para
toda organização sem política configurada. **Status: lacuna real, fechada e testada** —
`tests/integration/test_run_data_retention_job.py` (6 testes: correção, isolamento entre
organizações, idempotência, fail-open).

## 8. Exportação/exclusão de dados pessoais sob pedido do titular (LGPD) — LACUNA FECHADA NESTA FASE

Não existia nenhuma rota para isto antes desta fase. **Fechada nesta fase:**
`GET /users/me/personal-data-export` e `POST /users/me/personal-data-deletion` (Tasks 8–10 deste
plano, ADR-0029) — auto-atendimento, sem necessidade de permissão administrativa, com exclusão por
anonimização (nunca hard-delete, para não quebrar a trilha de auditoria imutável do item 4 acima).
**Status: lacuna real, fechada e testada** — `tests/integration/test_personal_data_export_route.py`
e `test_personal_data_deletion_route.py` (7 testes no total).

## 9. Achado adicional fora de §9: CORS nunca foi configurado — LACUNA FECHADA NESTA FASE

Descoberta ao preparar a suíte E2E desta fase: `app/main.py` nunca registrou `CORSMiddleware`.
Nenhuma sessão de navegador real jamais conseguiu completar uma chamada autenticada
(`credentials: "include"`) contra a API a partir do frontend servido em uma origem diferente — a
topologia de desenvolvimento documentada em `docker-compose.yml` (frontend `:3000`, API `:8000`)
nunca funcionou de fato em um navegador real antes desta fase. **Fechada nesta fase** (ADR-0027,
Tasks 1–2 deste plano): `CORSMiddleware` com uma lista explícita de origens permitidas
(`VOLTAI_CORS_ALLOWED_ORIGINS`), nunca wildcard. **Status: lacuna real, fechada e testada** —
`tests/integration/test_cors_configuration.py`.

## 10. Achado adicional: telas 1/2 (Login, Seleção de organização) nunca foram construídas

`frontend/app/page.tsx` ainda é o placeholder original da Fase 2 ("Fase 2 em construção..."); não
existe nenhuma rota `/login` ou de seleção de organização em `frontend/app`, apesar de ambas as
telas estarem orçadas em `docs/user-journeys.md`. **Isto não é uma lacuna de segurança em si** (a
autenticação via Keycloak funciona corretamente via API, comprovado pelo item 2 acima) **mas é um
bloqueador real para o go-live comercial**: hoje não existe nenhuma forma de um usuário real
autenticar-se pela UI. Documentado como item bloqueante em `docs/deployment.md`'s checklist de
go-live — construir essas duas telas está fora do escopo desta fase (Fase 12 é testes/segurança/
implantação, não desenvolvimento de telas de produto pendentes de uma fase anterior), mas não pode
ser ignorado na decisão comercial de go-live.

## 11. Achado adicional: `scripts/run_integration_polling.py` não funciona contra uma integração ativa real

Por desenho (ADR-0020, confirmado no próprio docstring do script), este script lança
`NotImplementedError` para qualquer integração `active` — não há cliente Modbus/MQTT real nem
resolução de cofre de credenciais implementados. **Não é uma lacuna introduzida por esta fase**,
mas é um bloqueador real de go-live para o Módulo 8 (IoT & Integration Hub): hoje, ativar uma
integração real em produção faria o job de polling falhar a cada execução. Documentado como item
bloqueante em `docs/deployment.md`. A suíte E2E desta fase (ADR-0030) prova a lógica de
notificação/heartbeat com um conector fake dedicado a CI/E2E — nunca este script de produção.

## Resumo para a decisão de go-live

| Item | Status |
|---|---|
| TLS em trânsito | Responsabilidade de infra — ver checklist de implantação |
| Criptografia em repouso de `credential_ref` | Decisão de escopo documentada (ADR-0020) — pendente de escolha de cofre pelo cliente |
| MFA via OIDC | Implementado e testado |
| RBAC sempre no backend | Implementado e testado (varredura consolidada na Fase 11) |
| Logs de auditoria append-only | Implementado e testado |
| Backup automatizado | Responsabilidade de infra — ver checklist de implantação |
| Cofre de credenciais IoT | Implementado (referência opaca) e testado — mesma pendência do item de criptografia em repouso |
| Retenção de dados por organização | **Lacuna fechada nesta fase** |
| Exportação/exclusão LGPD | **Lacuna fechada nesta fase** |
| CORS | **Lacuna fechada nesta fase** (achado adicional) |
| Telas de login/seleção de organização | **Bloqueador de go-live, fora do escopo desta fase** |
| Polling de integração IoT real | **Bloqueador de go-live, fora do escopo desta fase** (decisão de infra pendente, ADR-0020) |

Nenhum item acima é um risco de isolamento multi-tenant — toda nova rota/job desta fase foi
verificada contra `backend/tests/TENANCY_ISOLATION_CHECKLIST.md` (Task 11).
```

**Step 5: Commit**
`git add docs/security-review.md && git commit -m "docs: add docs/security-review.md (Fase 12 formal security review)"`

---

## Part C — End-to-end Playwright suite

### Task 13: ADR-0030 — E2E suite scope & authentication strategy

**Files:**
- Create: `docs/decisions/ADR-0030-e2e-suite-scope.md`

**Step 5: Write the ADR**
```markdown
# ADR-0030: E2E auth via real Keycloak login, one dedicated org, one serial critical-path spec

**Status:** Accepted
**Context:** The frontend has no login UI (`app/page.tsx` is still the Fase-2 placeholder; no
`/login` route exists — a pre-existing gap, see `docs/security-review.md` §10). The only two
Keycloak-authenticated users this codebase has ever defined are `admin@demo.voltai.local`
(`"VoltAI Demo Org"`) and the platform-admin user — reusing either for E2E would either violate
this project's own "never mutate the shared demo org" convention or run E2E as a platform-staff
user with zero client permissions (ADR-0023's own deliberate restriction). Separately,
`scripts/run_integration_polling.py`'s default connector factory always raises
`NotImplementedError` for an active integration (ADR-0020) — it cannot be used to produce a real
`integration_down` notification in this environment.
**Decision:**
1. The E2E suite authenticates exactly the way `test_login_keycloak_live.py` already proves this
   backend supports: a real Keycloak password-grant token request, then a real
   `POST /auth/session` call, using Playwright's `APIRequestContext` + `storageState()` (the
   officially documented Playwright pattern for API-driven login) — never a fabricated cookie,
   never a backend-only test shortcut. The frontend's own missing login UI means this is an API
   step, not a browser step; this is named explicitly, not silently worked around.
2. A new, dedicated Keycloak user (`e2e@voltai.local`) and a new, dedicated organization
   (`"VoltAI E2E Org"`, seeded by `seed_e2e_org`, one `org_admin` membership) are used — never
   `"VoltAI Demo Org"`. Every spec that creates data suffixes entity names with a run-unique token
   and scopes its own assertions to that entity, mirroring `TENANCY_ISOLATION_CHECKLIST.md`'s own
   documented remedy for shared-org test pollution, applied at the E2E layer.
3. One role (`org_admin`) is used for every flow. E2E's job is smoke confidence across the 7
   critical journeys working together for real, not RBAC permutation — that remains the backend
   integration suite's job (Fase 11's own consolidated sweep).
4. The "notificação" journey step uses a new, clearly-labeled, **CI/E2E-only**,
   **never used in production**, script (`scripts/run_integration_polling_for_e2e.py`) that calls
   the real `poll_integrations_for_organization` with a fake connector returning zero readings —
   exercising 100% real heartbeat/notification logic, faking only the one piece of infrastructure
   (a live Modbus/MQTT client) ADR-0020 never built.
5. The suite is one serial spec (`critical-path.spec.ts`) for 6 of the 7 journeys (they chain
   naturally: site → meter → bill → dashboard → integration → notification → report) plus one
   standalone spec (`auth.spec.ts`) for the 7th (login/session-boundary), which needs no prior
   state.
**Consequences:** E2E CI runs need a real Keycloak container (a new `docker run` step, since
GitHub Actions' `services:` block cannot pass `start-dev --import-realm` to the image). A failure
in `auth.spec.ts`'s unauthenticated-request assertion would also catch a CORS regression (ADR-0027)
indirectly, since both exercise the same cross-origin request path.
**Revisit when:** the frontend ships telas 1/2 (a real login UI) — `auth.spec.ts`'s API-driven
login step is replaced with a real browser login flow at that point, not before.
```

**Step 5: Commit**
`git add docs/decisions/ADR-0030-e2e-suite-scope.md && git commit -m "docs: add ADR-0030 (E2E suite scope and auth strategy)"`

---

### Task 14: `seed_e2e_org` — dedicated E2E organization/user

**Files:**
- Modify: `backend/app/seed.py`
- Test: `backend/tests/integration/test_seed_e2e_org.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_seed_e2e_org.py
import pytest
from sqlalchemy import select
from app.db import AsyncSessionLocal
from app.models.membership import Membership
from app.models.organization import Organization
from app.models.user import User
from app.seed import E2E_USER_EMAIL, seed_all


@pytest.mark.asyncio
async def test_seed_creates_a_dedicated_e2e_org_with_an_active_org_admin_membership():
    async with AsyncSessionLocal() as session:
        await seed_all(session)
        await session.commit()
        org = (await session.execute(
            select(Organization).where(Organization.name == "VoltAI E2E Org"))).scalar_one()
        user = (await session.execute(
            select(User).where(User.email == E2E_USER_EMAIL))).scalar_one()
        membership = (await session.execute(select(Membership).where(
            Membership.organization_id == org.id, Membership.user_id == user.id
        ))).scalar_one()
        assert membership.status == "active"


@pytest.mark.asyncio
async def test_seed_is_idempotent_for_the_e2e_org():
    async with AsyncSessionLocal() as session:
        await seed_all(session)
        await seed_all(session)
        await session.commit()
        orgs = (await session.execute(
            select(Organization).where(Organization.name == "VoltAI E2E Org"))).scalars().all()
        assert len(orgs) == 1
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_seed_e2e_org.py -x`
Expected: FAIL — `ImportError: cannot import name 'E2E_USER_EMAIL'`

**Step 3: Write minimal implementation**

Append to `backend/app/seed.py`:
```python
E2E_USER_EMAIL = "e2e@voltai.local"


async def seed_e2e_org(session: AsyncSession) -> None:
    """Fase 12 (ADR-0030): a dedicated organization + user for the Playwright E2E suite, kept
    separate from 'VoltAI Demo Org' so E2E runs never mutate data a backend integration test also
    relies on."""
    org = (await session.execute(
        select(Organization).where(Organization.name == "VoltAI E2E Org"))).scalar_one_or_none()
    if org is None:
        org = Organization(name="VoltAI E2E Org", status="active")
        session.add(org)
        await session.flush()

    user = (await session.execute(
        select(User).where(User.email == E2E_USER_EMAIL))).scalar_one_or_none()
    if user is None:
        user = User(email=E2E_USER_EMAIL, full_name="E2E Test User", status="active")
        session.add(user)
        await session.flush()

    org_admin_role = (await session.execute(
        select(Role).where(Role.name == "org_admin", Role.organization_id.is_(None))
    )).scalar_one()

    membership = (await session.execute(
        select(Membership).where(Membership.organization_id == org.id, Membership.user_id == user.id)
    )).scalar_one_or_none()
    if membership is None:
        session.add(Membership(organization_id=org.id, user_id=user.id, role_id=org_admin_role.id,
                                status="active"))
    await session.flush()
```

And add the call to `seed_all`:
```python
async def seed_all(session: AsyncSession) -> None:
    await seed_permissions_and_system_roles(session)
    await seed_demo_org(session)
    await seed_platform_org(session)
    await seed_e2e_org(session)
```

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/integration/test_seed_e2e_org.py -x`
Expected: PASS

**Step 5: Commit**
`git add backend/app/seed.py backend/tests/integration/test_seed_e2e_org.py && git commit -m "feat: add seed_e2e_org, a dedicated organization for the Playwright E2E suite (ADR-0030)"`

---

### Task 15: Add the E2E Keycloak user to the dev realm

**Files:**
- Modify: `infra/keycloak/realm-voltai-dev.json`

**Step 1–4: N/A (static config, no automated test — mirrors how the existing demo user in this
same file has no dedicated test either; it is proven working by `test_login_keycloak_live.py`,
which Task 19 extends in spirit).**

**Step 5: Edit the file and commit**

Add a second entry to the `users` array:
```json
    {
      "username": "e2e@voltai.local",
      "email": "e2e@voltai.local",
      "emailVerified": true,
      "enabled": true,
      "credentials": [{ "type": "password", "value": "E2ePassw0rd!", "temporary": false }]
    }
```
`git add infra/keycloak/realm-voltai-dev.json && git commit -m "feat: add e2e@voltai.local Keycloak user for the E2E suite (ADR-0030)"`

---

### Task 16: `scripts/run_integration_polling_for_e2e.py` — CI/E2E-only fake-connector driver

**Files:**
- Create: `backend/scripts/run_integration_polling_for_e2e.py`

**Step 1–4: N/A (a thin CLI wrapper around an already-tested job function, mirrors Task 7's own
precedent of leaving CLI wrappers untested).**

**Step 5: Write the implementation and commit**
```python
# backend/scripts/run_integration_polling_for_e2e.py
"""CI/E2E-ONLY (ADR-0030). NEVER used in production, never referenced by docs/deployment.md's
production runbook. scripts/run_integration_polling.py's own default connector factory
deliberately raises NotImplementedError for any active integration (ADR-0020 -- no real Modbus/
MQTT hardware or vault-resolved credential exists in this environment). This script drives the
exact same production function, poll_integrations_for_organization, with a fake connector that
returns zero readings -- so the Playwright E2E suite can exercise 100% real heartbeat/notification
logic, faking only the one piece of infrastructure ADR-0020 never built."""
import argparse
import asyncio
from sqlalchemy import select
from app.db import AsyncSessionLocal
from app.integrations.base import ConnectorHealth
from app.jobs.integration_polling import poll_integrations_for_organization
from app.models.organization import Organization


class _NoReadingsFakeConnector:
    async def fetch_readings(self):
        return []

    async def health_check(self):
        return ConnectorHealth(status="healthy")


def _fake_connector_factory(integration):
    return _NoReadingsFakeConnector()


async def main(organization_id: str | None) -> None:
    if organization_id is None:
        async with AsyncSessionLocal() as session:
            org = (await session.execute(
                select(Organization).where(Organization.name == "VoltAI E2E Org"))).scalar_one()
            organization_id = str(org.id)
    result = await poll_integrations_for_organization(organization_id, _fake_connector_factory)
    print(f"[E2E-only] Integration polling complete: {result}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="CI/E2E-only: run integration polling with a fake connector. Never use in production.")
    parser.add_argument("--organization-id", default=None,
                         help="Defaults to the dedicated 'VoltAI E2E Org'.")
    args = parser.parse_args()
    asyncio.run(main(args.organization_id))
```
`git add backend/scripts/run_integration_polling_for_e2e.py && git commit -m "feat: add CI/E2E-only fake-connector polling script (ADR-0030) -- never used in production"`

---

### Task 17: `@playwright/test` dependency + `playwright.config.ts`

**Files:**
- Modify: `frontend/package.json`
- Create: `frontend/playwright.config.ts`

**Step 1–4: N/A (tooling config, proven by Task 19/20's own specs actually running).**

**Step 5: Edit `package.json` and create the config, then commit**

In `frontend/package.json`, add to `devDependencies` and add a script:
```json
  "scripts": {
    "dev": "next dev",
    "build": "next build",
    "start": "next start",
    "test": "vitest run",
    "test:e2e": "playwright test"
  },
  "devDependencies": {
    "typescript": "5.6.2",
    "@types/node": "20.16.5",
    "@types/react": "18.3.5",
    "vitest": "2.1.4",
    "@testing-library/react": "16.0.1",
    "@testing-library/jest-dom": "6.6.2",
    "jsdom": "25.0.1",
    "@playwright/test": "1.51.1"
  },
```

Create `frontend/playwright.config.ts`:
```ts
import { defineConfig, devices } from "@playwright/test";

const WEB_BASE_URL = process.env.E2E_WEB_BASE_URL ?? "http://localhost:3000";

export default defineConfig({
  testDir: "./e2e/tests",
  timeout: 30_000,
  fullyParallel: false,
  workers: 1,
  reporter: [["html", { outputFolder: "playwright-report", open: "never" }], ["list"]],
  globalSetup: "./e2e/global-setup.ts",
  use: {
    baseURL: WEB_BASE_URL,
    storageState: "./e2e/.auth/e2e-user.json",
    trace: "retain-on-failure",
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
});
```

Run: `cd frontend && npm install`
Expected: `package-lock.json` updates, `node_modules/@playwright/test` is installed.

`git add frontend/package.json frontend/package-lock.json frontend/playwright.config.ts && git commit -m "feat: add @playwright/test and playwright.config.ts"`

---

### Task 18: `e2e/global-setup.ts` — real Keycloak + `/auth/session` login

**Files:**
- Create: `frontend/e2e/global-setup.ts`

**Step 1–4: N/A (proven by every spec in Tasks 19–20 actually authenticating successfully).**

**Step 5: Write the implementation and commit**
```ts
// frontend/e2e/global-setup.ts
import { request } from "@playwright/test";
import fs from "fs";
import path from "path";

const KEYCLOAK_BASE_URL = process.env.E2E_KEYCLOAK_BASE_URL ?? "http://localhost:8080";
const API_BASE_URL = process.env.E2E_API_BASE_URL ?? "http://localhost:8000";
const AUTH_FILE = path.join(__dirname, ".auth", "e2e-user.json");

export default async function globalSetup() {
  const keycloakContext = await request.newContext();
  const tokenResponse = await keycloakContext.post(
    `${KEYCLOAK_BASE_URL}/realms/voltai/protocol/openid-connect/token`,
    {
      form: {
        grant_type: "password",
        client_id: "voltai-api",
        client_secret: "dev-only-not-a-real-secret",
        username: "e2e@voltai.local",
        password: "E2ePassw0rd!",
        scope: "openid",
      },
    },
  );
  if (!tokenResponse.ok()) {
    throw new Error(`Keycloak login failed: ${tokenResponse.status()} ${await tokenResponse.text()}`);
  }
  const { id_token: idToken } = await tokenResponse.json();
  await keycloakContext.dispose();

  const apiContext = await request.newContext({ baseURL: API_BASE_URL });
  const loginResponse = await apiContext.post("/auth/session", { data: { id_token: idToken } });
  if (!loginResponse.ok()) {
    throw new Error(`/auth/session failed: ${loginResponse.status()} ${await loginResponse.text()}`);
  }

  fs.mkdirSync(path.dirname(AUTH_FILE), { recursive: true });
  await apiContext.storageState({ path: AUTH_FILE });
  await apiContext.dispose();
}
```
`git add frontend/e2e/global-setup.ts && git commit -m "feat: add Playwright global-setup (real Keycloak login, ADR-0030)"`

---

### Task 19: `e2e/tests/auth.spec.ts` — journey 1 (login / session boundary)

**Files:**
- Create: `frontend/e2e/tests/auth.spec.ts`

**Step 1: Write the spec**
```ts
// frontend/e2e/tests/auth.spec.ts
import { test, expect, request } from "@playwright/test";

const API_BASE_URL = process.env.E2E_API_BASE_URL ?? "http://localhost:8000";

test.describe("autenticação (ver ADR-0030: sem UI de login nesta fase, ver tambem seção 10 de docs/security-review.md)", () => {
  test("uma chamada à API sem cookie de sessão é rejeitada", async () => {
    const anonymousContext = await request.newContext();
    const response = await anonymousContext.get(`${API_BASE_URL}/sites`);
    expect(response.status()).toBe(401);
    await anonymousContext.dispose();
  });

  test("uma sessão autenticada acessa uma tela protegida e carrega dados reais", async ({ page }) => {
    await page.goto("/sites");
    await expect(page.getByRole("heading", { name: "Unidades" })).toBeVisible();
  });
});
```

**Step 2: Run to verify behavior before the rest of the suite exists**
Run (with backend + frontend already running locally, see Task 25's README):
`cd frontend && PLAYWRIGHT_BROWSERS_PATH=/opt/pw-browsers npx playwright test e2e/tests/auth.spec.ts`
Expected: PASS (2 tests) — this proves ADR-0027's CORS fix and the real Keycloak login both work
together against the real running app.

**Step 3–4: N/A — this spec is itself the verification.**

**Step 5: Commit**
`git add frontend/e2e/tests/auth.spec.ts && git commit -m "test: add E2E auth.spec.ts (journey 1 -- login/session boundary)"`

---

### Task 20: `e2e/tests/critical-path.spec.ts` — part 1 (unidade + conta de concessionária + medidor)

**Files:**
- Create: `frontend/e2e/tests/critical-path.spec.ts`

**Step 1: Write the spec (first segment of the serial suite)**
```ts
// frontend/e2e/tests/critical-path.spec.ts
import { test, expect } from "@playwright/test";

test.describe.serial("fluxo crítico ponta a ponta", () => {
  const suffix = Date.now();
  let siteId = "";

  test("cadastro de unidade", async ({ page }) => {
    await page.goto("/sites/new");
    await page.getByLabel("Nome").fill(`E2E Site ${suffix}`);
    await page.getByLabel("Área (m²)").fill("500");
    await page.getByRole("button", { name: "Salvar unidade" }).click();
    await expect(page).toHaveURL(/\/sites\/[0-9a-f-]+$/);
    siteId = page.url().split("/sites/")[1];
    await expect(page.getByRole("heading", { name: `E2E Site ${suffix}` })).toBeVisible();
  });

  test("cadastro de conta de concessionária e medidor", async ({ page }) => {
    await page.goto(`/sites/${siteId}`);
    await page.getByLabel("Concessionária").fill(`E2E Energia ${suffix}`);
    await page.getByLabel("Número da conta").fill(`ACC-${suffix}`);
    await page.getByRole("button", { name: "Nova conta de concessionária" }).click();
    await expect(page.getByText(`E2E Energia ${suffix} — ACC-${suffix}`)).toBeVisible();

    await page.getByRole("link", { name: "Novo medidor" }).click();
    await expect(page).toHaveURL(new RegExp(`/meters/new\\?site_id=${siteId}`));
    await page.getByLabel("Número de série").fill(`SN-${suffix}`);
    await page.getByRole("button", { name: "Salvar medidor" }).click();
    await expect(page).toHaveURL(/\/meters$/);
    await expect(page.getByText(`SN-${suffix}`)).toBeVisible();
  });
});
```

**Step 2: Run to verify it passes**
Run: `cd frontend && PLAYWRIGHT_BROWSERS_PATH=/opt/pw-browsers npx playwright test e2e/tests/critical-path.spec.ts`
Expected: PASS (2 tests so far; more are appended in Tasks 21–23)

**Step 3–4: N/A.**

**Step 5: Commit**
`git add frontend/e2e/tests/critical-path.spec.ts && git commit -m "test: add critical-path.spec.ts part 1 (site/utility-account/meter)"`

---

### Task 21: `critical-path.spec.ts` — part 2 (importação e auditoria de fatura)

**Files:**
- Modify: `frontend/e2e/tests/critical-path.spec.ts`

**Step 1: Append the segment**
```ts
  test("importação e auditoria de fatura", async ({ page }) => {
    await page.goto("/bills/import");
    await page.getByLabel("Conta de concessionária").selectOption(new RegExp(`E2E Energia ${suffix}`));

    const csvContent =
      "reference_month,issue_date,due_date,total_amount,total_consumption,unit," +
      "declared_tariff_modality,line_description,line_category,line_quantity,line_unit," +
      "line_unit_price,line_amount\n" +
      "2027-06-01,2027-06-10,2027-06-20,1000.00,500,kWh,convencional,Consumo,energy,500,kWh,2.00,1000.00\n";
    await page.setInputFiles("#bill-file", {
      name: "bill.csv", mimeType: "text/csv", buffer: Buffer.from(csvContent),
    });
    await page.getByRole("button", { name: "Importar fatura" }).click();
    await expect(page.getByText(/Importação concluída/)).toBeVisible();

    await page.goto("/bills/review");
    await page.getByRole("link", { name: "Revisar" }).first().click();
    await page.getByRole("button", { name: "Confirmar fatura" }).click();
    await expect(page.getByText("audited")).toBeVisible();
  });
```

**Step 2: Run to verify it passes**
Run: `cd frontend && PLAYWRIGHT_BROWSERS_PATH=/opt/pw-browsers npx playwright test e2e/tests/critical-path.spec.ts`
Expected: PASS (3 tests)

**Step 3–4: N/A.**

**Step 5: Commit**
`git add frontend/e2e/tests/critical-path.spec.ts && git commit -m "test: add critical-path.spec.ts part 2 (bill import + audit)"`

---

### Task 22: `critical-path.spec.ts` — part 3 (visualização de dashboard)

**Files:**
- Modify: `frontend/e2e/tests/critical-path.spec.ts`

**Step 1: Append the segment**
```ts
  test("visualização de dashboard", async ({ page }) => {
    await page.goto(`/dashboard/${siteId}`);
    await expect(page.getByRole("heading", { name: "Dashboard de consumo" })).toBeVisible();
  });
```

Note: this step intentionally asserts only that the real backend-fed dashboard page renders
without erroring for a site that now has one audited bill — not specific KPI numbers. Deep
numeric correctness of the dashboard aggregation is already the backend integration suite's job
(`test_dashboard_route_cross_org_isolation.py` et al.); E2E's own job here is proving the page
loads with the real app wired together end to end.

**Step 2: Run to verify it passes**
Run: `cd frontend && PLAYWRIGHT_BROWSERS_PATH=/opt/pw-browsers npx playwright test e2e/tests/critical-path.spec.ts`
Expected: PASS (4 tests)

**Step 3–4: N/A.**

**Step 5: Commit**
`git add frontend/e2e/tests/critical-path.spec.ts && git commit -m "test: add critical-path.spec.ts part 3 (dashboard)"`

---

### Task 23: `critical-path.spec.ts` — part 4 (criação de integração IoT)

**Files:**
- Modify: `frontend/e2e/tests/critical-path.spec.ts`

**Step 1: Append the segment**
```ts
  test("criação de integração IoT", async ({ page }) => {
    await page.goto("/integrations");
    await page.getByLabel("Tipo de integração").selectOption("mqtt");
    await page.getByLabel("Nome").fill(`E2E Integration ${suffix}`);
    await page.getByRole("button", { name: "Cadastrar integração" }).click();
    await expect(page.getByText(`E2E Integration ${suffix}`)).toBeVisible();

    const row = page.getByRole("row", { name: new RegExp(`E2E Integration ${suffix}`) });
    await row.getByRole("button", { name: "Ativar" }).click();
    await expect(row.getByText("active", { exact: true })).toBeVisible();
  });
```

**Step 2: Run to verify it passes**
Run: `cd frontend && PLAYWRIGHT_BROWSERS_PATH=/opt/pw-browsers npx playwright test e2e/tests/critical-path.spec.ts`
Expected: PASS (5 tests)

**Step 3–4: N/A.**

**Step 5: Commit**
`git add frontend/e2e/tests/critical-path.spec.ts && git commit -m "test: add critical-path.spec.ts part 4 (IoT integration create+activate)"`

---

### Task 24: `critical-path.spec.ts` — part 5 (recebimento de notificação)

**Files:**
- Modify: `frontend/e2e/tests/critical-path.spec.ts`

**Step 1: Append the segment**
```ts
  test("recebimento de notificação (integração sem comunicação)", async ({ page }) => {
    const { execSync } = await import("child_process");
    const path = await import("path");
    execSync("python scripts/run_integration_polling_for_e2e.py", {
      cwd: path.join(__dirname, "..", "..", "..", "backend"),
      stdio: "inherit",
    });

    await page.goto("/notifications");
    await expect(page.getByText("Integração sem comunicação")).toBeVisible();
    await page.getByRole("button", { name: "Confirmar recebimento" }).first().click();
  });
```

**Step 2: Run to verify it passes**
Run: `cd frontend && PLAYWRIGHT_BROWSERS_PATH=/opt/pw-browsers npx playwright test e2e/tests/critical-path.spec.ts`
Expected: PASS (6 tests) — note this step shells out to the real Python backend process (Task 16's
CI/E2E-only script), which must be runnable from the same machine running Playwright (true in both
local dev and the new CI job, Task 28).

**Step 3–4: N/A.**

**Step 5: Commit**
`git add frontend/e2e/tests/critical-path.spec.ts && git commit -m "test: add critical-path.spec.ts part 5 (notification via fake-connector polling)"`

---

### Task 25: `critical-path.spec.ts` — part 6 (geração de relatório)

**Files:**
- Modify: `frontend/e2e/tests/critical-path.spec.ts`

**Step 1: Append the final segment**
```ts
  test("geração de relatório", async ({ page }) => {
    await page.goto("/reports");
    await expect(page.getByRole("heading", { name: "Relatórios executivos" })).toBeVisible();
    await page.getByRole("button", { name: "CSV" }).click();
    await expect(page.getByText(/Exportado: arquivo/)).toBeVisible();
  });
});
```
(the trailing `});` closes the `test.describe.serial` block opened in Task 20)

**Step 2: Run the full serial spec**
Run: `cd frontend && PLAYWRIGHT_BROWSERS_PATH=/opt/pw-browsers npx playwright test e2e/tests/critical-path.spec.ts`
Expected: PASS (7 tests, run in order)

**Step 3–4: N/A.**

**Step 5: Commit**
`git add frontend/e2e/tests/critical-path.spec.ts && git commit -m "test: add critical-path.spec.ts part 6 (report generation + CSV export) -- completes the 7-journey E2E suite"`

---

### Task 26: `.gitignore` + `frontend/e2e/README.md`

**Files:**
- Modify: `frontend/.gitignore` (create if it does not already exist as its own file; otherwise
  modify the root `.gitignore`)
- Create: `frontend/e2e/README.md`

**Step 1–4: N/A.**

**Step 5: Write both files and commit**

Add to `.gitignore` (whichever file already governs `frontend/`):
```
frontend/e2e/.auth/
frontend/playwright-report/
frontend/test-results/
```

Create `frontend/e2e/README.md`:
```markdown
# E2E suite (Playwright)

Runs the 7 critical journeys against the real app (backend + frontend together), never mocked.
See `docs/decisions/ADR-0030-e2e-suite-scope.md` for the full rationale.

## Running locally

Prerequisites: Postgres, Redis and Keycloak running (`docker-compose up -d db redis keycloak`),
migrations + seed applied (`cd backend && alembic upgrade head && python scripts/seed.py`), the
backend running (`cd backend && uvicorn app.main:app --reload`), and the frontend running
(`cd frontend && npm run dev`).

```
cd frontend
npm ci
# This sandbox has Chromium pre-installed at /opt/pw-browsers -- skip the download:
PLAYWRIGHT_BROWSERS_PATH=/opt/pw-browsers npx playwright test
# On a machine without a pre-installed browser, install once first:
#   npx playwright install --with-deps chromium
```

## What each spec covers

- `auth.spec.ts` — journey 1 (login/session boundary). Authenticates via a real Keycloak
  password-grant + `POST /auth/session` (there is no frontend login UI yet — ADR-0030).
- `critical-path.spec.ts` — journeys 2–7 as one connected story: cadastro de unidade/medidor,
  importação e auditoria de fatura, dashboard, criação de integração IoT, recebimento de
  notificação, geração de relatório.

## Known, documented limitations (see `docs/security-review.md` for the full list)

- No real browser login UI exists yet (telas 1/2) — this suite authenticates via API.
- The "notificação" step uses `scripts/run_integration_polling_for_e2e.py`, a CI/E2E-only script
  — the real `scripts/run_integration_polling.py` cannot drive a live integration in this
  environment (ADR-0020).
```

`git add frontend/.gitignore frontend/e2e/README.md && git commit -m "docs: add E2E suite README and gitignore entries"`

---

## Part D — CI/CD extension + automated security checks

### Task 27: RLS-coverage checker (migration-level security gate)

**Files:**
- Create: `backend/scripts/check_rls_coverage.py`
- Test: `backend/tests/test_migrations_rls_coverage.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_migrations_rls_coverage.py
from scripts.check_rls_coverage import find_tables_missing_rls


def test_every_organization_scoped_table_has_a_corresponding_rls_migration():
    missing = find_tables_missing_rls()
    assert missing == [], (
        f"Table(s) with an organization_id column but no 'ENABLE ROW LEVEL SECURITY' migration: "
        f"{missing} -- see backend/tests/TENANCY_ISOLATION_CHECKLIST.md"
    )
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/test_migrations_rls_coverage.py -x`
Expected: FAIL — `ModuleNotFoundError: No module named 'scripts.check_rls_coverage'`

**Step 3: Write minimal implementation**
```python
# backend/scripts/check_rls_coverage.py
"""A plain pytest test (tests/test_migrations_rls_coverage.py) runs this on every push/PR,
encoding TENANCY_ISOLATION_CHECKLIST.md's own discipline as an automated gate: every table whose
CREATE TABLE/ADD COLUMN migration adds an organization_id column must have a sibling migration
that enables row-level security on that same table. Reads migration source files only -- no
database connection needed, so this runs in the same fast job as every other pytest test."""
import re
from pathlib import Path

MIGRATIONS_DIR = Path(__file__).resolve().parent.parent / "migrations" / "versions"

_CREATE_TABLE_RE = re.compile(r'op\.create_table\(\s*"(\w+)"', re.MULTILINE)
_ADD_COLUMN_ORG_RE = re.compile(
    r'op\.add_column\(\s*"(\w+)"\s*,\s*sa\.Column\(\s*"organization_id"', re.MULTILINE)
_ENABLE_RLS_RE = re.compile(r'ALTER TABLE (\w+) ENABLE ROW LEVEL SECURITY', re.MULTILINE)

# organizations is the tenant root and is never itself organization_id-scoped, by design.
EXEMPT_TABLES = {"organizations"}


def find_tables_missing_rls() -> list[str]:
    tables_with_org_id: set[str] = set()
    tables_with_rls: set[str] = set()

    for path in sorted(MIGRATIONS_DIR.glob("*.py")):
        text = path.read_text()
        for match in _CREATE_TABLE_RE.finditer(text):
            table = match.group(1)
            # Only count it if this same CREATE TABLE block also mentions organization_id --
            # a cheap, deliberately permissive heuristic: scan the next ~4000 chars after the
            # match for the column name, which comfortably covers every table definition in
            # this codebase (the largest is well under that).
            window = text[match.start():match.start() + 4000]
            if '"organization_id"' in window and table not in EXEMPT_TABLES:
                tables_with_org_id.add(table)
        for match in _ADD_COLUMN_ORG_RE.finditer(text):
            if match.group(1) not in EXEMPT_TABLES:
                tables_with_org_id.add(match.group(1))
        for match in _ENABLE_RLS_RE.finditer(text):
            tables_with_rls.add(match.group(1))

    return sorted(tables_with_org_id - tables_with_rls)


if __name__ == "__main__":
    missing = find_tables_missing_rls()
    if missing:
        print(f"Tables missing an RLS-enabling migration: {missing}")
        raise SystemExit(1)
    print("Every organization-scoped table has a corresponding RLS-enabling migration.")
```

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/test_migrations_rls_coverage.py -x`
Expected: PASS — confirms every existing table (`regions`, `sites`, `utility_accounts`, `meters`,
`data_sources`, `files`, `ingestion_batches`, `meter_readings`, `tariffs`, `energy_bills`,
`bill_line_items`, `anomalies`, `forecasts`, `recommendations`, `action_plans`, `notifications`,
`baselines`, `savings_measurements`, `integrations`, `notification_preferences`,
`feature_flags`, `roles`, `memberships`, `audit_logs`) already has its RLS migration, and the
checker correctly ignores `organizations`/`users`/`permissions`/`role_permissions`.

**Step 5: Commit**
`git add backend/scripts/check_rls_coverage.py backend/tests/test_migrations_rls_coverage.py && git commit -m "feat: add automated RLS-coverage gate over migrations"`

---

### Task 28: `frontend/Dockerfile.prod` — production build

**Files:**
- Create: `frontend/Dockerfile.prod`

**Step 1–4: N/A (verified manually per Step 5's own commands below; `frontend/Dockerfile`, used by
`docker-compose.yml`'s dev loop, is left untouched per Assumption 8).**

**Step 5: Write the Dockerfile, verify it builds, and commit**
```dockerfile
# frontend/Dockerfile.prod
FROM node:20-slim AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
RUN npm run build

FROM node:20-slim
WORKDIR /app
ENV NODE_ENV=production
COPY --from=build /app ./
EXPOSE 3000
CMD ["npm", "run", "start"]
```

Run: `cd frontend && docker build -f Dockerfile.prod -t voltai-web-prod-test .`
Expected: build succeeds (runs the real `next build`).

`git add frontend/Dockerfile.prod && git commit -m "feat: add frontend/Dockerfile.prod for production builds (docs/deployment.md)"`

---

### Task 29: Extend `.github/workflows/ci.yml` — dependency audits + new `e2e-test` job

**Files:**
- Modify: `.github/workflows/ci.yml`

**Step 1–4: N/A (CI config; verified by the workflow actually running green on the next push —
this is the one task in this plan whose "test" is the CI system itself).**

**Step 5: Rewrite the file and commit**

Replace `.github/workflows/ci.yml` in full with:
```yaml
name: CI
on: [push, pull_request]
jobs:
  test:
    runs-on: ubuntu-latest
    services:
      postgres:
        image: postgres:16
        env:
          POSTGRES_USER: voltai
          POSTGRES_PASSWORD: voltai
          POSTGRES_DB: voltai
        ports: ["5432:5432"]
        options: >-
          --health-cmd "pg_isready -U voltai" --health-interval 5s --health-timeout 5s --health-retries 10
      redis:
        image: redis:7
        ports: ["6379:6379"]
        options: >-
          --health-cmd "redis-cli ping" --health-interval 5s --health-timeout 5s --health-retries 10
    env:
      VOLTAI_DATABASE_URL: postgresql+asyncpg://voltai:voltai@localhost:5432/voltai
      VOLTAI_REDIS_URL: redis://localhost:6379/0
      PYTHONPATH: .
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.13"
      - name: Install dependencies
        working-directory: backend
        run: pip install -r requirements-dev.txt
      - name: Audit Python dependencies for known vulnerabilities
        working-directory: backend
        run: |
          pip install pip-audit==2.7.3
          pip-audit -r requirements.txt --strict
      - name: Create pgcrypto extension and voltai_app role
        run: |
          PGPASSWORD=voltai psql -h localhost -U voltai -d voltai -c "CREATE EXTENSION IF NOT EXISTS pgcrypto;"
      - name: Run migrations
        working-directory: backend
        run: alembic upgrade head
      - name: Seed
        working-directory: backend
        run: python scripts/seed.py
      - name: Run unit + integration tests (excluding live-Keycloak test)
        working-directory: backend
        run: pytest -q --ignore=tests/integration/test_login_keycloak_live.py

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
      - name: Audit npm dependencies for known vulnerabilities
        working-directory: frontend
        run: npm audit --audit-level=high
      - name: Run frontend tests
        working-directory: frontend
        run: npm test

  e2e-test:
    runs-on: ubuntu-latest
    services:
      postgres:
        image: postgres:16
        env:
          POSTGRES_USER: voltai
          POSTGRES_PASSWORD: voltai
          POSTGRES_DB: voltai
        ports: ["5432:5432"]
        options: >-
          --health-cmd "pg_isready -U voltai" --health-interval 5s --health-timeout 5s --health-retries 10
      redis:
        image: redis:7
        ports: ["6379:6379"]
        options: >-
          --health-cmd "redis-cli ping" --health-interval 5s --health-timeout 5s --health-retries 10
    env:
      VOLTAI_DATABASE_URL: postgresql+asyncpg://voltai:voltai@localhost:5432/voltai
      VOLTAI_REDIS_URL: redis://localhost:6379/0
      VOLTAI_CORS_ALLOWED_ORIGINS: http://localhost:3000
      PYTHONPATH: .
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.13"
      - uses: actions/setup-node@v4
        with:
          node-version: "20"

      - name: Start Keycloak (GitHub Actions services: cannot override the image's command)
        run: |
          docker run -d --name keycloak -p 8080:8080 \
            -e KEYCLOAK_ADMIN=admin -e KEYCLOAK_ADMIN_PASSWORD=admin \
            -v ${{ github.workspace }}/infra/keycloak/realm-voltai-dev.json:/opt/keycloak/data/import/realm-voltai-dev.json \
            quay.io/keycloak/keycloak:25.0 start-dev --import-realm

      - name: Install backend dependencies
        working-directory: backend
        run: pip install -r requirements-dev.txt
      - name: Create pgcrypto extension
        run: PGPASSWORD=voltai psql -h localhost -U voltai -d voltai -c "CREATE EXTENSION IF NOT EXISTS pgcrypto;"
      - name: Run migrations
        working-directory: backend
        run: alembic upgrade head
      - name: Seed (includes the dedicated E2E organization and user)
        working-directory: backend
        run: python scripts/seed.py

      - name: Wait for Keycloak realm to be ready
        run: |
          for i in $(seq 1 30); do
            curl -sf http://localhost:8080/realms/voltai/.well-known/openid-configuration && exit 0
            sleep 2
          done
          echo "Keycloak never became ready" && exit 1

      - name: Start backend API
        working-directory: backend
        run: nohup uvicorn app.main:app --host 0.0.0.0 --port 8000 > /tmp/backend.log 2>&1 &

      - name: Install frontend dependencies
        working-directory: frontend
        run: npm ci
      - name: Install Playwright browsers
        working-directory: frontend
        run: npx playwright install --with-deps chromium
      - name: Build frontend
        working-directory: frontend
        run: npm run build
      - name: Start frontend
        working-directory: frontend
        run: nohup npm run start > /tmp/frontend.log 2>&1 &

      - name: Wait for backend and frontend to be ready
        run: npx --yes wait-on http://localhost:8000/docs http://localhost:3000

      - name: Run E2E suite
        working-directory: frontend
        run: npm run test:e2e

      - name: Show backend/frontend logs on failure
        if: failure()
        run: |
          echo "--- backend log ---"; cat /tmp/backend.log || true
          echo "--- frontend log ---"; cat /tmp/frontend.log || true

      - name: Upload Playwright report on failure
        if: failure()
        uses: actions/upload-artifact@v4
        with:
          name: playwright-report
          path: frontend/playwright-report/
          retention-days: 7
```

Run locally to sanity-check YAML syntax before pushing: `python -c "import yaml, sys; yaml.safe_load(open('.github/workflows/ci.yml'))"`
Expected: no exception.

`git add .github/workflows/ci.yml && git commit -m "ci: add pip-audit/npm audit steps and a new e2e-test job running the Playwright suite"`

---

## Part E — Deployment documentation

### Task 30: Write `docs/deployment.md`

**Files:**
- Create: `docs/deployment.md`

**Step 1–4: N/A (a runbook, not code).**

**Step 5: Write the document**

```markdown
# VoltAI Enterprise — Guia de Implantação

## 1. Topologia de produção

Cinco processos (mesma topologia de `docker-compose.yml`, adaptada para produção):
PostgreSQL 16, Redis 7, Keycloak (ou outro IdP OIDC equivalente), a API (`uvicorn`, sem
`--reload`), e o frontend Next.js **como build de produção** (`frontend/Dockerfile.prod` — nunca
o `frontend/Dockerfile` padrão, que roda `next dev` e nunca foi feito para produção). Um reverse
proxy (nginx/ALB/etc.) termina TLS e serve ambos sob um único domínio — se o frontend e a API
ficarem sob o mesmo domínio, a configuração de CORS (§4 abaixo) não chega a ser exercida pelo
navegador; se ficarem em domínios diferentes, configure `VOLTAI_CORS_ALLOWED_ORIGINS` com a origem
real do frontend.

## 2. Variáveis de ambiente (backend)

| Variável | Obrigatória | Exemplo em produção |
|---|---|---|
| `VOLTAI_DATABASE_URL` | sim | `postgresql+asyncpg://voltai_app:***@db-host:5432/voltai` |
| `VOLTAI_REDIS_URL` | sim | `redis://redis-host:6379/0` |
| `VOLTAI_SESSION_SECRET` | sim | gerar com `python -c "import secrets; print(secrets.token_urlsafe(32))"` — nunca o valor de desenvolvimento |
| `VOLTAI_SESSION_TTL_SECONDS` | não | `28800` (padrão, 8h) |
| `VOLTAI_KEYCLOAK_ISSUER` | sim | `https://auth.voltai.example.com/realms/voltai` |
| `VOLTAI_KEYCLOAK_CLIENT_ID` | sim | `voltai-api` |
| `VOLTAI_KEYCLOAK_CLIENT_SECRET` | sim | segredo real do client Keycloak, nunca o valor de dev |
| `VOLTAI_CORS_ALLOWED_ORIGINS` | sim | `https://app.voltai.example.com` (ADR-0027 — nunca `*`) |
| `VOLTAI_ENVIRONMENT` | não | `production` |
| `VOLTAI_FILE_STORAGE_DIR` | sim se usando `LocalFileStorage` (ADR-0006) | um volume persistente, nunca o filesystem efêmero do container |
| `VOLTAI_BILL_REVIEW_CONFIDENCE_THRESHOLD` | não | `0.8` (padrão) |

Variável de ambiente do frontend: `NEXT_PUBLIC_API_BASE_URL` (lida em tempo de **build**, já que é
`NEXT_PUBLIC_`) — aponte para a URL pública real da API antes de rodar `npm run build`.

## 3. Banco de dados: ordem de provisionamento

1. Crie o banco e os dois papéis de aplicação **antes** da primeira migration: `voltai_app`
   (least-privilege, `NOBYPASSRLS` — migration `0007`) e `voltai_platform` (`BYPASSRLS`, usado
   apenas por `routes_platform.py` — migration `0059`, ADR-0023). As migrations criam os papéis
   via `CREATE ROLE`; a URL de conexão da aplicação (`VOLTAI_DATABASE_URL`) deve autenticar como o
   usuário administrador apenas para rodar `alembic upgrade head` uma vez — a aplicação em si nunca
   roda com esse usuário (ver `app/db.py`'s próprios três engines: `engine`/`app_engine`/
   `platform_engine`).
2. `CREATE EXTENSION IF NOT EXISTS pgcrypto;` (migration `0001` tenta criar automaticamente, mas
   alguns provedores gerenciados exigem que uma extensão seja habilitada por um usuário com
   privilégio de superusuário antes — confirme com seu provedor).
3. `alembic upgrade head` (roda todas as 59+ migrations, incluindo cada `ENABLE ROW LEVEL
   SECURITY` — verificado automaticamente por `backend/tests/test_migrations_rls_coverage.py` em
   CI, nunca pule esse teste antes de um deploy).
4. `python scripts/seed.py` — cria o catálogo de permissões, os 5 papéis de sistema, a organização
   "VoltAI Demo Org" (**remova-a antes do go-live comercial real** — ela existe apenas para
   demonstração/QA) e a organização "VoltAI Platform" (mantenha — é onde reside o papel
   `platform_admin`, ADR-0023). **Nunca rode `seed_e2e_org` (incluída em `seed_all`) em produção**
   — ela cria um usuário Keycloak-dependente (`e2e@voltai.local`) que só existe no realm de
   desenvolvimento/CI; crie um realm de produção sem esse usuário.

## 4. Jobs em segundo plano (scheduling)

Nenhum destes jobs roda sozinho — cada um é um script de linha de comando que precisa ser
agendado pela infraestrutura (cron, um scheduler gerenciado, etc.). Nenhum deles existe hoje como
tarefa agendada dentro do próprio código:

| Script | Frequência sugerida | O que faz |
|---|---|---|
| `scripts/run_action_plan_overdue_check.py` | diária | M5-2: marca planos vencidos, notifica o responsável |
| `scripts/run_anomaly_detection.py` | diária | M3: detecta anomalias de consumo |
| `scripts/run_forecast_generation.py` | diária/semanal | M4: gera previsões |
| `scripts/run_savings_verification_check.py` | diária | M6: transiciona medições de `estimated` para `verified` |
| `scripts/run_notification_escalation.py` | a cada hora | M9-2: escalona notificações críticas não confirmadas após 4h |
| `scripts/run_integration_polling.py` | a cada 5–15 min | M8-3: **não funciona contra uma integração `active` real hoje** — ver §6 abaixo |
| `scripts/run_data_retention.py` | diária | **Novo nesta fase** (ADR-0028) — aplica `organizations.retention_policy` |

`worker.py` (RQ worker) consome a fila `default` para qualquer trabalho assíncrono enfileirado via
`rq` — nenhum dos jobs acima está atualmente enfileirado neles mesmos; são scripts standalone.

## 5. TLS e CORS

TLS é terminado no reverse proxy/load balancer, nunca no processo `uvicorn` diretamente em
produção. Configure `VOLTAI_CORS_ALLOWED_ORIGINS` com a origem pública real do frontend (ADR-0027)
— nunca `*` (o próprio navegador rejeitaria essa combinação com `credentials: include` de qualquer
forma). Se frontend e API ficarem atrás do mesmo domínio via proxy reverso, CORS não é exercido,
mas configure a variável mesmo assim (ela é inofensiva nesse caso).

## 6. Itens bloqueantes conhecidos antes do go-live comercial

Ver `docs/security-review.md` para a análise completa. Resumo executivo dos dois itens que
**bloqueiam** (não apenas "seria bom ter") um go-live comercial real:

1. **Não existe tela de login/seleção de organização** (telas 1/2 nunca foram construídas — ver
   `docs/security-review.md` §10). Hoje, a única forma de autenticar é via chamada direta à API
   (`POST /auth/session` com um `id_token` já obtido do IdP) — não há nenhum caminho de UI para um
   usuário real fazer login. **Ação necessária antes do go-live:** construir as duas telas (fluxo
   de redirecionamento OIDC real, não um formulário de senha próprio).
2. **O polling de integrações IoT reais não funciona** (`scripts/run_integration_polling.py`
   lança `NotImplementedError` para qualquer integração `active` — ADR-0020, confirmado no próprio
   docstring do script). **Ação necessária antes de habilitar o Módulo 8 para um cliente real:**
   escolher e contratar um produto de cofre de segredos (para resolver `credential_ref` a uma
   credencial real) e implementar um cliente Modbus/MQTT real — ambas decisões de infraestrutura
   do cliente, deliberadamente não tomadas unilateralmente por este time (mesmo raciocínio de
   ADR-0017/ADR-0018/ADR-0020).

Nenhum outro item de `docs/security-review.md` bloqueia o go-live — os demais são, ou já
implementados e testados, ou responsabilidades de infraestrutura padrão (backup, TLS) que qualquer
provedor de hospedagem respeitável já oferece, documentadas aqui apenas para o checklist abaixo.

## 7. Checklist de go-live

- [ ] Banco provisionado com os dois papéis de aplicação (`voltai_app`, `voltai_platform`) e
      `pgcrypto` habilitado, **antes** de rodar migrations (§3).
- [ ] `alembic upgrade head` executado e `pytest tests/test_migrations_rls_coverage.py` passando
      (prova automatizada de que toda tabela multi-tenant tem RLS habilitado).
- [ ] `scripts/seed.py` executado; "VoltAI Demo Org" removida do banco de produção real (ou nunca
      semeada — crie um realm Keycloak de produção sem o usuário de demo).
- [ ] `VOLTAI_SESSION_SECRET`, `VOLTAI_KEYCLOAK_CLIENT_SECRET` definidos com valores reais gerados
      para produção — nunca os valores de desenvolvimento deste repositório.
- [ ] `VOLTAI_CORS_ALLOWED_ORIGINS` aponta para a origem pública real do frontend (nunca `*`).
- [ ] TLS terminado no proxy/load balancer para ambos os domínios públicos (frontend e, se
      exposta diretamente, a API).
- [ ] Backup automatizado (PITR) do banco e versionamento do object storage configurados no
      provedor de hospedagem (fora do escopo de código deste repositório).
- [ ] Jobs agendados (cron ou equivalente) para cada script listado em §4, na frequência sugerida.
- [ ] CI verde na branch de release: `test`, `frontend-test` e `e2e-test` (inclui os audits de
      dependência e a suíte E2E completa) — ver `.github/workflows/ci.yml`.
- [ ] **Bloqueador:** telas de login/seleção de organização construídas (§6, item 1) antes de
      liberar acesso a qualquer usuário real fora da equipe técnica.
- [ ] **Bloqueador condicional:** se o Módulo 8 (IoT & Integration Hub) for parte do contrato do
      cliente, cofre de segredos e cliente Modbus/MQTT real escolhidos e implementados antes de
      ativar qualquer integração real (§6, item 2) — caso contrário, mantenha o Módulo 8 desabilitado
      via `feature_flags` (ADR-0022) para esse cliente.
```

**Step 5: Commit**
`git add docs/deployment.md && git commit -m "docs: add docs/deployment.md (deployment runbook + go-live checklist)"`

---

## Part F — Final verification

### Task 31: Final verification

**Files:** None (verification only).

**Step 1–4: N/A.**

**Step 5: Run the full suite and confirm every Fase 12 deliverable is covered**

Backend:
```
cd backend && alembic upgrade head && pytest -q
```
Expected: all tests pass, including every test added in Tasks 2, 4–6, 9–10, 14, 27 (Part A/D), and
every pre-existing test from Fases 2–11 (no regression).

Frontend unit tests:
```
cd frontend && npm test
```
Expected: all tests pass, no regression.

E2E suite (requires Postgres/Redis/Keycloak running, migrations+seed applied, backend and a
production frontend build both running — see `frontend/e2e/README.md`):
```
cd frontend && npm run build && npm run start &
cd backend && uvicorn app.main:app &
cd frontend && PLAYWRIGHT_BROWSERS_PATH=/opt/pw-browsers npx playwright test
```
Expected: all 9 E2E tests pass (2 in `auth.spec.ts`, 7 in `critical-path.spec.ts`).

Dependency audits (same commands CI now runs):
```
cd backend && pip install pip-audit==2.7.3 && pip-audit -r requirements.txt --strict
cd frontend && npm audit --audit-level=high
```
Expected: both pass (no known high-severity vulnerabilities at time of writing — re-run before
every release, since this is a point-in-time check, not a one-time gate).

Acceptance-criterion-to-implementation mapping (cross-check manually before calling the phase
done, per `docs/implementation-plan.md`'s own "Critério de avanço"):

| Entregável (Fase 12) | Satisfeito por |
|---|---|
| Suíte E2E completa | Tasks 13–26 (`auth.spec.ts` + `critical-path.spec.ts`, 7 journeys, CI job in Task 29) |
| Revisão de segurança (arquitetura §9) | Task 12 (`docs/security-review.md`), gaps closed in Tasks 1–11 |
| Pipeline CI/CD | Task 29 (`.github/workflows/ci.yml`: audits + `e2e-test` job); Task 27 (RLS-coverage gate) |
| Documentação de implantação | Task 30 (`docs/deployment.md`) |

Any row whose tasks do not all pass in the full-suite run above means the phase is **not** ready
to be marked complete — fix the specific failing task before proceeding, never relax the
acceptance criterion. Once all four rows are green, `docs/implementation-plan.md`'s own "Marcos de
aprovação do cliente" final milestone ("Fim da Fase 12: relatório de segurança e plano de evolução
entregues para decisão de go-live comercial") is satisfied by `docs/security-review.md` (the
report) together with `docs/deployment.md`'s §6/§7 (the evolution plan / go-live checklist, naming
the two real blocking items explicitly rather than hiding them).

---

Co-Authored-By: Claude Sonnet 5 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01U1hQi8DaKmeJ98uJ6c4Mze
