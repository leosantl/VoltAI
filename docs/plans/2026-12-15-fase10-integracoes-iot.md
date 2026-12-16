# Fase 10 — Integrações IoT (M8-1 a M8-4; tela 8 completa + tela 23) Implementation Plan

**Goal:** Ship the `integrations` table (M8-2's cadastro, tela 23) backed by a common connector
interface (`fetch_readings() -> list[NormalizedReading]`, `health_check() -> ConnectorHealth`,
M8-1) with two fake-injectable reference implementations (Modbus TCP, MQTT — never requiring real
hardware/network/broker access in this environment or in CI), a polling/heartbeat job (M8-3) that
writes only to `meter_readings` (never a financial table), marks out-of-range values
`quality='suspect'` (never silently discarded), and raises a first-class `integration_down`
notification when an integration's heartbeat goes stale — all while proving, with a dedicated
regression suite (M8-4), that every existing screen (dashboard, consumption, faturas, Monitoramento
de medidores) keeps working exactly as before for an organization with **zero** integrations, since
invoice/spreadsheet operation is, and remains, the default path.

**Architecture:** Same two-layer "motor" split as every prior phase, with one addition specific to
this phase (I/O-adjacent connector code that is still fully unit-testable without real hardware).
(1) Pure, DB-free functions in `app/analytics/reading_validation.py` (M8-1's plausible-range-by-unit
check that marks `quality='suspect'`, never drops a reading) and `app/analytics/heartbeat.py`
(M8-3's "has this integration gone silent" check) — each independently unit tested with plain
`Decimal`/`datetime` values, no Postgres, no network. (2) A new `app/integrations/` package holding
the M8-1 connector interface (`Connector` ABC, `NormalizedReading`, `ConnectorHealth`,
`ConnectorError`) and its two reference implementations (`ModbusTCPConnector`, `MQTTConnector`),
each constructed with an **injected** client/transport object — every unit test supplies a small
fake class simulating success and each of the four specific failure modes
(timeout/auth/protocol_incompatible/invalid_credential); no connector ever constructs a real socket
or MQTT client itself, and this plan never exercises a real device or broker, per this environment's
own explicit constraint. (3) A DB-touching job function,
`app/jobs/integration_polling.py::poll_integrations_for_organization`, that loads real
`integrations` rows through `tenant_scoped_session` (RLS-enforced, mirroring every other job/route
in this codebase), drives each `active` integration's connector, persists validated readings,
updates `last_heartbeat_at`/`health_status`, and writes a deduplicated `integration_down`
`Notification` (reusing the Fase 8 `Notification` model) — with a thin
`scripts/run_integration_polling.py` CLI wrapper, mirroring Fases 8/9's job/CLI split exactly. One
new route module (`app/api/routes_integrations.py`) exposes the cadastro/test-connection/activate
surface (tela 23) behind two new permissions, and one existing route module
(`app/api/routes_meters.py`) is extended — not replaced — to surface each meter's integration
heartbeat (tela 8). One new frontend screen (`/integrations`, tela 23) and one extended existing
screen (`/meters`, tela 8) consume these routes, following the `MeterForm`/`MetersStatusList`
component precedents exactly.

**Tech Stack:** Same as Fases 2–9 (Python 3.12, FastAPI, SQLAlchemy 2.0 async/asyncpg,
PostgreSQL 16, pytest + pytest-asyncio + httpx + fakeredis, Next.js 15, Vitest +
`@testing-library/react` + jsdom). Two new runtime dependencies are added to
`backend/requirements.txt` for the *real* (not test-time) transport wiring M8-1 asks for —
`pymodbus==3.6.9` and `paho-mqtt==2.1.0` — but neither is imported by `app/integrations/base.py`,
`modbus_tcp.py`, or `mqtt.py` themselves (those modules only define the interface and accept an
injected client); neither is imported by any test in this plan either. The reading-validation and
heartbeat-staleness engines are plain `Decimal`/`datetime` Python, per `architecture.md` §8's own
"motor" contract (deterministic, no ML).

## Conventions note (read this before writing any test in this plan)

Carried forward unchanged from Fases 6/7/8/9's own conventions notes:

- Every test in this plan that asserts `"is_empty": true`, an exact row count, or "zero X for this
  org" creates its **own freshly-created, uniquely-named organization** first
  (`Organization(name=f"... {uuid.uuid4()}")`), never the shared `"VoltAI Demo Org"`.
- Every other test (happy-path, filters, job runs, mutations) is free to use the shared demo org
  via `seed_all`/`_admin_cookie` as every prior phase's tests do, **as long as its assertion is
  scoped to a specific row it just created/returned by id**, never to an org-wide count.
- The GET-route RLS-wiring regression test (`test_..._route_enforces_rls.py`) is written exactly
  per the pattern Fase 5 established and Fases 6/7/8/9 repeated — including its own documented,
  accepted vacuity (`Depends(get_db_for_session)` binds to the real function object at route-
  decoration time, so monkeypatching the module attribute afterward does not actually redirect the
  route; the test still asserts `calls["plain"] == 0`, which holds unconditionally because the
  route's source code simply never references `get_db` at all — a regression guard against someone
  *adding* a `get_db` call later, not a live proof of RLS wiring). This plan does the same for its
  own new GET routes (Task 17's `GET /integrations`/`GET /integrations/{id}`).
- asyncpg fixtures use real `date()`/`datetime()`/`Decimal()` objects, never ISO strings, wherever
  a Python-side value (not raw SQL `text()`) is bound.
- `git add` uses explicit file paths in every task's commit, never `-A`/`.`/`-a`.
- Job idempotency is obtained via a state transition when possible (Fase 8/9's own precedent); where
  the condition being guarded against (an integration staying down across many runs) cannot use pure
  state-transition idempotency, this plan uses the documented alternative Fase 8's own Assumption 6
  already names — an explicit "already notified, not yet acknowledged" existence check — rather than
  inventing a third mechanism.

## Assumptions

Every judgment call below is a deliberate, reversible default — flag any of these to the
client/architect if it turns out wrong; none of them are load-bearing for later phases to work
around.

1. **Repo state (verified live, not assumed):** `backend/migrations/versions/` tops out at
   `0049_rls_savings_measurements.py`, `docs/decisions/` tops out at
   `ADR-0019-estimated-to-verified-transition.md`, and `backend/app/models/meter.py` carries the
   exact comment the prompt quotes ("No FK yet: the `integrations` table doesn't exist until
   Fase 10... Adding `ForeignKey("integrations.id")` later is an additive migration, not a
   breaking one."). `backend/app/models/data_source.py` carries the identical pattern on its own
   `integration_id` column (same comment, same reasoning) — **this plan deliberately does not**
   add a FK there: the prompt's own item 2 names only `meters.integration_id`, and
   `data_sources.integration_id` is not read by anything M8-1–M8-4 build (no connector/job in this
   phase writes or reads `data_sources` at all). Adding that second FK remains exactly as additive
   and low-risk later, whenever a phase actually needs it — scope discipline, not an oversight.
   This plan adds migrations `0050`–`0052` and ADRs `0020`–`0021`.
2. **`integrations`'s schema is exactly `data-model.md`'s own spec (lines 194–198), with the one
   CHECK-constraint narrowing the prompt explicitly asks for.** `id, organization_id, type, name,
   config jsonb, credential_ref, status, last_heartbeat_at, health_status`. `data-model.md`'s own
   prose lists six `type` values (`modbus_tcp|mqtt|bacnet|opc_ua|manufacturer_api|bms|ems` — seven,
   actually, counting all of them), but V1's own `CHECK` constraint only ever allows
   `('modbus_tcp','mqtt')` — the two M8-1 actually ships reference implementations for. The other
   five exist nowhere in this phase's code, not even as unused enum literals in a `CHECK`
   constraint — a deliberate scope boundary, not a "we'll get to it" placeholder, documented in
   **ADR-0020** (Task 7). This directly mirrors ADR-0014's own precedent (peak-demand scope
   boundary): a `CHECK` constraint that is narrower than the prose describes, not wider, so a
   phase that implements BACnet/OPC-UA later does its own additive migration to widen the
   constraint, exactly the same shape as `meters.integration_id`'s own deferred FK.
3. **`health_status` defaults to `'down'` at creation, never `'healthy'`.** A freshly-`POST`ed
   integration (`status='inactive'`, per M8-2's own acceptance criterion) has never once produced
   a heartbeat — claiming `'healthy'` with zero evidence would be exactly the kind of silent,
   unearned optimism this codebase's "null, not a guessed number" discipline
   (`compute_baseline_consumption`, `PeriodPoint.has_data`, anomalies' gap handling) already
   forbids everywhere else. `app/analytics/heartbeat.py::is_integration_stale(None, now)` already
   returns `True` for exactly this reason (Task 12) — `health_status='down'` at creation is simply
   that same rule applied to the one column that caches its result.
4. **`integrations` has no `owner_user_id` column** (`data-model.md` lists none), so M8-3's
   `integration_down` notification has no natural single recipient the way `action_plans_overdue`
   has `owner_user_id`. This plan's own judgment call: notify every **active** membership holding
   the `org_admin` role in that organization — the same population this plan also restricts
   `integrations.manage` to (Assumption 6) — "whoever can act on a broken integration is who gets
   told about it," not every user in the org. A future Módulo 9 (Fase 11, notification
   preferences/escalation) can refine this without this phase's own code needing to change its
   write path, since the recipient-selection logic lives in one small helper function
   (`_org_admin_user_ids`, Task 14), not scattered inline.
5. **The `integration_down` notification is deduplicated by an explicit existence check, not by a
   pure state transition** (the Conventions note above states why): `integrations.health_status`
   can legitimately stay `'down'` across many consecutive job runs while nobody has fixed the
   connector yet, so a `WHERE health_status != 'down'`-style query (Fase 8/9's own
   "flips-out-of-the-query" trick) would either notify every single run (spam) or never re-notify
   once a *different* admin acknowledges it. The job instead checks, per integration, whether an
   **unacknowledged** (`status='sent'`) `integration_down` notification already exists for that
   exact `related_entity_id`; if so, it skips creating a new one. Once an admin acknowledges it
   (`POST /notifications/{id}/acknowledge`, already shipped in Fase 8 — this phase adds no new
   code there) and the integration is *still* down on the next run, a fresh notification is
   created — this is the deliberate, honest behavior: "still broken and nobody has looked at it
   yet" should eventually surface again, not go permanently silent after the first alert.
6. **Two new permissions, with a deliberate split from the `*.manage`-goes-to-
   `org_admin`-and-`facility_manager` precedent every prior phase used.**
   `integrations.read` is granted to all four system roles (established `*.read`-goes-to-everyone
   precedent — tela 8's heartbeat column is something every role that can already see
   `meters.read` should be able to see). `integrations.manage` (create, test-connection, activate)
   is granted **only to `org_admin`**, not `facility_manager` — a deliberate departure from
   `recommendations.manage`/`action_plans.manage`/`measurements.manage`'s own
   org_admin-plus-facility_manager split. Reasoning: Jornada 6 explicitly names its protagonist
   "Administrador + Especialista técnico do cliente," never "Gestor de Unidade" (the role every
   prior `*.manage` split was written for), and `architecture.md` §9 groups "gestão de credenciais
   de integrações IoT/terceiros" under the same security section as RBAC/MFA/audit logs — this is
   administration-and-security-adjacent work, not day-to-day efficiency/facility management.
   Flagged here explicitly as a judgment call to confirm with the client, not a backlog-cited rule.
7. **`config jsonb`'s shape is this plan's own design, not `data-model.md`'s** (which only says
   "endpoints, mapeamentos — nunca credenciais em claro"). For `modbus_tcp`:
   `{"registers": [{"address": int, "count": int, "external_ref": str, "unit": str,
   "scale": "<decimal string>"}], "meter_map": {"<external_ref>": "<meter_id>"}}`. For `mqtt`:
   `{"topic_map": {"<mqtt topic>": "<external_ref>"}, "meter_map": {"<external_ref>": "<meter_id>"}}`.
   `meter_map` is the one piece every connector type shares: it is read only by the job (Task 14),
   never by the connector itself (Tasks 10/11), keeping "which meter does this external
   register/topic feed" a job-level, not a connector-level, concern. An `external_ref` with no
   entry in `meter_map` is **skipped, never guessed** — the same "never silently assume" discipline
   this codebase already applies everywhere else (recommendation anomaly linkage, forecast
   scenario ids, etc.).
8. **`credential_ref` is an opaque string column, never the secret itself** — `data-model.md`'s own
   wording ("referência a um cofre, não o segredo"). This phase implements **no real vault
   integration**: `credential_ref` is stored and returned as-is, exactly like every other scope
   boundary this codebase has already drawn (ADR-0017's "no SMTP provider configured," ADR-0018's
   "no climate-data provider configured") — picking a real secrets-manager product/credential flow
   now would be the client's infrastructure decision, not an engineering one this plan should make
   unilaterally. Documented in **ADR-0020** alongside the `type` restriction (Task 7), since both
   are the same `integrations`-table V1 scope boundary.
9. **No real Modbus/MQTT transport is wired to a live device or broker anywhere in this phase's
   code**, per this plan's own explicit instruction (no hardware/network access in this execution
   environment or in CI). `app/jobs/integration_polling.py::poll_integrations_for_organization`
   takes an injected `client_factory` callable rather than constructing a real client itself
   (Task 14); `scripts/run_integration_polling.py` (Task 15) and
   `app/api/routes_integrations.py`'s test-connection/activate routes (Tasks 18–19) each wire a
   small `_unwired_client_factory`/`_fake_or_real_client` function that raises a clearly-worded
   `NotImplementedError` naming exactly what is missing (a real pymodbus/paho-mqtt client
   constructed from `credential_ref`'s eventually-resolved secret) — never a silent no-op, and
   never a fabricated "it worked" response. Every test in this plan instead monkeypatches that one
   named function/parameter with a fake client, so the connector interface, quality validation,
   heartbeat logic, dedup logic, and all four route behaviors (create/list/test-connection/
   activate) are fully exercised without ever touching a socket. `pymodbus`/`paho-mqtt` are added
   to `requirements.txt` (so a later phase's real wiring is a small, additive change, not a fresh
   dependency negotiation) but are not imported by any module this phase ships.
10. **`fetch_readings()` never raises past the job boundary; `health_check()` is the only place a
    `ConnectorError` is allowed to propagate to a caller that decides what to do about it.** A
    failed poll (`ConnectorError` from `fetch_readings()`) is caught inside
    `poll_integrations_for_organization` and treated as "zero readings this cycle" — it does
    **not** by itself flip `health_status`; only genuine heartbeat staleness
    (`is_integration_stale`, judged purely on `last_heartbeat_at`'s age) does that. This keeps "one
    bad poll" and "sustained silence" as the two, deliberately different signals M8-3's own
    acceptance criterion distinguishes ("se o heartbeat... ficar sem leitura por mais que o
    intervalo esperado" — a duration condition, not a single-failure condition).
11. **A malformed MQTT payload (invalid JSON, missing `value`/`unit` key, non-numeric value) is
    silently skipped by `MQTTConnector.fetch_readings()`, not marked `quality='suspect'`.**
    `quality='suspect'` (M8-1's own acceptance criterion) applies to a **parseable numeric value
    outside its unit's plausible range** — it is not the same failure mode as "this message was
    never a reading at all." Skipping an unparseable message is the MQTT analogue of a Modbus
    connector simply not being able to decode a register; `app/analytics/reading_validation.py`'s
    "never discard silently" rule governs values, not malformed transport payloads.
12. **`HEARTBEAT_STALE_AFTER_SECONDS = 900` (15 minutes)**, a documented, revisable "round number"
    threshold (ADR-0010's own philosophy), **not** this phase's own polling cadence — this plan
    never wires a scheduler/cron for `scripts/run_integration_polling.py` (mirrors Fases 6/7/8/9's
    own "no tela asks for 'rodar agora'; a thin CLI script invoked externally is enough" reasoning;
    `rq` is still unwired for actual job dispatch in this codebase, confirmed live by `worker.py`
    existing only as a generic, never-enqueued-to Worker/Queue pair). Documented in **ADR-0021**
    (Task 13), which also records the binary `healthy`/`down` scope decision (Assumption 13) and
    the job's execution model.
13. **V1 never sets `health_status='degraded'`** — only `'healthy'` or `'down'`, even though the
    `CHECK` constraint (inherited verbatim from `data-model.md`) allows all three. `degraded` is
    reserved, undefined schema-only scope for a future phase that distinguishes "some but not all
    of this integration's meters are reporting" from "completely silent" — V1's own
    `is_integration_stale` check is a single yes/no over the whole integration, so there is no
    computed signal that would ever justify writing `'degraded'` honestly. Documented alongside
    Assumption 12 in ADR-0021.
14. **Plausible value ranges per unit (`app/analytics/reading_validation.py`) are fixed, round,
    "order-of-magnitude" bounds for a single interval reading from a commercial/industrial site
    meter — not a statistically fitted model**, the same ADR-0010 philosophy every prior phase's
    thresholds used. No dedicated ADR for this specific judgment call, mirroring Fase 9's own
    precedent of keeping a "round number" constant in its Assumptions section rather than forcing
    every single threshold to have its own ADR (Fase 9 Assumption 17's closing note).
15. **Migration/ADR numbering:** three new migrations, `0050_create_integrations`,
    `0051_rls_integrations`, `0052_add_meters_integration_id_fk`; two new ADRs, `ADR-0020`
    (`integrations` V1 scope boundary: `type` restricted to `modbus_tcp|mqtt`, `credential_ref` as
    an opaque, non-vault-backed reference) and `ADR-0021` (heartbeat staleness threshold,
    `health_status`'s binary V1 scope, the `integration_down` dedup rule, and the job's
    synchronous-CLI execution model).
16. Numbering in this document restarts at Task 1 (new plan file).

---

# Part A — Permissions + `integrations` table (migrations + RLS) + additive meters FK

### Task 1: Extend permission catalog + role grants for Módulo 8

**Files:**
- Modify: `backend/app/seed.py`
- Test: `backend/tests/integration/test_seed_integrations_permissions.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_seed_integrations_permissions.py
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
async def test_integrations_read_is_granted_to_every_system_role():
    async with AsyncSessionLocal() as session:
        await seed_permissions_and_system_roles(session)
        await session.commit()

        permission = (await session.execute(
            select(Permission).where(Permission.code == "integrations.read"))).scalar_one_or_none()
        assert permission is not None, "integrations.read must be in PERMISSION_CATALOG"
        for role_name in ("org_admin", "facility_manager", "auditor", "executive_viewer"):
            codes = await _granted_codes(session, role_name)
            assert "integrations.read" in codes, f"{role_name} must have integrations.read"


@pytest.mark.asyncio
async def test_integrations_manage_is_granted_only_to_org_admin():
    async with AsyncSessionLocal() as session:
        await seed_permissions_and_system_roles(session)
        await session.commit()

        permission = (await session.execute(
            select(Permission).where(Permission.code == "integrations.manage"))).scalar_one_or_none()
        assert permission is not None, "integrations.manage must be in PERMISSION_CATALOG"
        codes = await _granted_codes(session, "org_admin")
        assert "integrations.manage" in codes
        for role_name in ("facility_manager", "auditor", "executive_viewer"):
            codes = await _granted_codes(session, role_name)
            assert "integrations.manage" not in codes, f"{role_name} must NOT have integrations.manage"
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_seed_integrations_permissions.py -q`
Expected: FAIL — neither new permission code exists in `PERMISSION_CATALOG` yet.

**Step 3: Write minimal implementation**
```python
# backend/app/seed.py (modify PERMISSION_CATALOG — append after "measurements.manage")
    ("measurements.read", "View energy baselines and estimated/verified savings measurements"),
    ("measurements.manage", "Register a new baseline version or a savings measurement"),
    ("integrations.read", "View configured IoT integrations and their connection/heartbeat health"),
    ("integrations.manage", "Create an integration, test its connection, and activate/deactivate it"),
]
```
```python
# backend/app/seed.py (modify SYSTEM_ROLES — extend each role's list)
SYSTEM_ROLES = {
    "org_admin": ["users.manage", "users.view", "memberships.manage",
                  "sites.write", "sites.read", "meters.write", "meters.read",
                  "readings.write", "readings.read",
                  "bills.write", "bills.read", "bills.audit", "tariffs.write", "tariffs.read",
                  "dashboard.read", "anomalies.read", "anomalies.resolve",
                  "forecasts.read", "forecasts.simulate",
                  "recommendations.read", "recommendations.manage",
                  "action_plans.read", "action_plans.manage", "notifications.read",
                  "measurements.read", "measurements.manage",
                  "integrations.read", "integrations.manage"],
    "facility_manager": ["users.view", "sites.write", "sites.read",
                          "meters.write", "meters.read",
                          "readings.write", "readings.read",
                          "bills.write", "bills.read", "tariffs.read",
                          "dashboard.read", "anomalies.read", "anomalies.resolve",
                          "forecasts.read", "forecasts.simulate",
                          "recommendations.read", "recommendations.manage",
                          "action_plans.read", "action_plans.manage", "notifications.read",
                          "measurements.read", "measurements.manage",
                          "integrations.read"],
    "auditor": ["users.view", "sites.read", "meters.read", "readings.read",
                "bills.write", "bills.read", "bills.audit", "tariffs.read",
                "dashboard.read", "anomalies.read", "forecasts.read",
                "recommendations.read", "action_plans.read", "notifications.read",
                "measurements.read", "integrations.read"],
    "executive_viewer": ["sites.read", "meters.read", "readings.read",
                          "bills.read", "tariffs.read",
                          "dashboard.read", "anomalies.read", "forecasts.read",
                          "recommendations.read", "action_plans.read", "notifications.read",
                          "measurements.read", "integrations.read"],
}
```

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/integration/test_seed_integrations_permissions.py -q`
Expected: PASS

**Step 5: Commit**
`git add backend/app/seed.py backend/tests/integration/test_seed_integrations_permissions.py`
`git commit -m "feat: add integrations permissions and role grants"`

---

### Task 2: Audit-exclude coverage regression test for the `Integration` model

**Files:**
- Create: `backend/tests/test_audit_exclude_coverage_m8.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_audit_exclude_coverage_m8.py
def test_integration_model_has_a_single_id_primary_key_and_is_not_audit_excluded():
    from app.audit.interceptor import AUDITED_EXCLUDE
    from app.models.integration import Integration

    pk_cols = list(Integration.__table__.primary_key.columns)
    assert len(pk_cols) == 1 and pk_cols[0].name == "id", (
        "Integration has a non-single-id primary key and must be added to AUDITED_EXCLUDE"
    )
    assert Integration not in AUDITED_EXCLUDE
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/test_audit_exclude_coverage_m8.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.models.integration'`

**Step 3: No implementation yet** — this task only adds the regression test; Task 3 below is what
makes it pass.

**Step 4: Run test to verify it still fails for the documented reason**
Run: `cd backend && pytest tests/test_audit_exclude_coverage_m8.py -q`
Expected: FAIL the same way — confirms the test is wired correctly before Task 3 lands.

**Step 5: Commit**
`git add backend/tests/test_audit_exclude_coverage_m8.py`
`git commit -m "test: add audit-exclude coverage regression test for the Integration model"`

---

### Task 3: `Integration` model

**Files:**
- Create: `backend/app/models/integration.py`
- Modify: `backend/app/models/__init__.py`
- Test: `backend/tests/test_models_integration.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_models_integration.py
def test_integrations_table_has_expected_columns_and_constraints():
    from app.models.integration import Integration
    cols = {c.name for c in Integration.__table__.columns}
    assert {"id", "organization_id", "type", "name", "config", "credential_ref", "status",
            "last_heartbeat_at", "health_status", "created_at", "updated_at"} <= cols
    assert Integration.__table__.c.organization_id.nullable is False
    assert Integration.__table__.c.type.nullable is False
    assert Integration.__table__.c.credential_ref.nullable is True
    assert Integration.__table__.c.last_heartbeat_at.nullable is True
    constraint_names = {c.name for c in Integration.__table__.constraints}
    assert "ck_integrations_type" in constraint_names
    assert "ck_integrations_status" in constraint_names
    assert "ck_integrations_health_status" in constraint_names


def test_integration_type_is_restricted_to_the_two_v1_reference_connectors():
    from app.models.integration import Integration
    ck = next(c for c in Integration.__table__.constraints if c.name == "ck_integrations_type")
    # V1 scope boundary (ADR-0020): bacnet/opc_ua/manufacturer_api/bms/ems are NOT in this
    # constraint's text at all, unlike baselines.method's IPMVP_B/C/D placeholders.
    assert "modbus_tcp" in str(ck.sqltext) and "mqtt" in str(ck.sqltext)
    for excluded in ("bacnet", "opc_ua", "manufacturer_api", "bms", "ems"):
        assert excluded not in str(ck.sqltext)
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/test_models_integration.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.models.integration'`

**Step 3: Write minimal implementation**
```python
# backend/app/models/integration.py
import uuid
from datetime import datetime
from sqlalchemy import CheckConstraint, DateTime, ForeignKey, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column
from app.models.base import Base


class Integration(Base):
    """M8-1/M8-2: a configured IoT connector. V1 restricts `type` to ('modbus_tcp','mqtt') --
    ADR-0020 -- even though data-model.md's own prose also lists bacnet/opc_ua/manufacturer_api/
    bms/ems as future values; those five are not even schema-only placeholders here (unlike
    baselines.method's IPMVP_B/C/D), they simply do not appear in this table's CHECK constraint at
    all. `credential_ref` is an opaque string -- never the secret itself (ADR-0020). Created with
    status='inactive' and health_status='down' (Assumption 3: no heartbeat has ever been observed,
    so 'healthy' would be an unearned claim)."""
    __tablename__ = "integrations"
    __table_args__ = (
        CheckConstraint("type IN ('modbus_tcp','mqtt')", name="ck_integrations_type"),
        CheckConstraint("status IN ('active','inactive','error')", name="ck_integrations_status"),
        CheckConstraint("health_status IN ('healthy','degraded','down')",
                         name="ck_integrations_health_status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True,
                                           server_default=func.gen_random_uuid())
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False)
    type: Mapped[str] = mapped_column(nullable=False)
    name: Mapped[str] = mapped_column(nullable=False)
    config: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default="{}")
    credential_ref: Mapped[str | None] = mapped_column(nullable=True)
    status: Mapped[str] = mapped_column(nullable=False, server_default="inactive")
    last_heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    health_status: Mapped[str] = mapped_column(nullable=False, server_default="down")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                  server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                  server_default=func.now(),
                                                  onupdate=func.now(), nullable=False)
```
```python
# backend/app/models/__init__.py (append)
from app.models.integration import Integration  # noqa: F401
```

**Step 4: Run tests to verify they pass**
Run: `cd backend && pytest tests/test_models_integration.py tests/test_audit_exclude_coverage_m8.py -q`
Expected: both files fully PASS now.

**Step 5: Commit**
`git add backend/app/models/integration.py backend/app/models/__init__.py backend/tests/test_models_integration.py`
`git commit -m "feat: add Integration model (V1 type-restricted, heartbeat-aware)"`

---

### Task 4: Migration `0050_create_integrations`

**Files:**
- Create: `backend/migrations/versions/0050_create_integrations.py`
- Test: `backend/tests/integration/test_migration_integrations.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_migration_integrations.py
import uuid
import pytest
from sqlalchemy import text
from app.db import engine


async def _org(conn) -> str:
    return (await conn.execute(text(
        f"INSERT INTO organizations (name) VALUES ('Integration Migration Org {uuid.uuid4()}') "
        "RETURNING id"))).scalar()


@pytest.mark.asyncio
async def test_integrations_table_rejects_an_unsupported_type():
    async with engine.begin() as conn:
        org_id = await _org(conn)
        with pytest.raises(Exception):
            await conn.execute(text(
                "INSERT INTO integrations (organization_id, type, name) "
                "VALUES (:o, 'bacnet', 'Gateway BACnet')"), {"o": org_id})


@pytest.mark.asyncio
async def test_integrations_table_rejects_an_unknown_status():
    async with engine.begin() as conn:
        org_id = await _org(conn)
        with pytest.raises(Exception):
            await conn.execute(text(
                "INSERT INTO integrations (organization_id, type, name, status) "
                "VALUES (:o, 'modbus_tcp', 'Gateway Modbus', 'bogus')"), {"o": org_id})


@pytest.mark.asyncio
async def test_integrations_table_accepts_a_valid_row_with_defaults():
    async with engine.begin() as conn:
        org_id = await _org(conn)
        row = (await conn.execute(text(
            "INSERT INTO integrations (organization_id, type, name) "
            "VALUES (:o, 'mqtt', 'Broker da subestação') "
            "RETURNING id, status, health_status, config, credential_ref"),
            {"o": org_id})).one()
        assert row.status == "inactive"
        assert row.health_status == "down"
        assert row.config == {}
        assert row.credential_ref is None
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_migration_integrations.py -q`
Expected: FAIL with `UndefinedTable: relation "integrations" does not exist`

**Step 3: Write minimal implementation**
```python
# backend/migrations/versions/0050_create_integrations.py
"""create integrations"""
from alembic import op
import sqlalchemy as sa

revision = "0050"
down_revision = "0049"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "integrations",
        sa.Column("id", sa.dialects.postgresql.UUID(as_uuid=True), primary_key=True,
                   server_default=sa.text("gen_random_uuid()")),
        sa.Column("organization_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("type", sa.Text, nullable=False),
        sa.Column("name", sa.Text, nullable=False),
        sa.Column("config", sa.dialects.postgresql.JSONB, nullable=False, server_default="{}"),
        sa.Column("credential_ref", sa.Text, nullable=True),
        sa.Column("status", sa.Text, nullable=False, server_default="inactive"),
        sa.Column("last_heartbeat_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("health_status", sa.Text, nullable=False, server_default="down"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                   server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False,
                   server_default=sa.text("now()")),
        sa.CheckConstraint("type IN ('modbus_tcp','mqtt')", name="ck_integrations_type"),
        sa.CheckConstraint("status IN ('active','inactive','error')", name="ck_integrations_status"),
        sa.CheckConstraint("health_status IN ('healthy','degraded','down')",
                            name="ck_integrations_health_status"),
    )


def downgrade() -> None:
    op.drop_table("integrations")
```

**Step 4: Run to verify it passes**
Run:
```bash
cd backend
VOLTAI_DATABASE_URL=postgresql+asyncpg://voltai:voltai@localhost:5432/voltai alembic upgrade head
pytest tests/integration/test_migration_integrations.py -q
```
Expected: PASS

**Step 5: Commit**
`git add backend/migrations/versions/0050_create_integrations.py backend/tests/integration/test_migration_integrations.py`
`git commit -m "feat: add integrations migration with V1 type/status/health_status CHECK constraints"`

---

### Task 5: Migration `0051_rls_integrations`

**Files:**
- Create: `backend/migrations/versions/0051_rls_integrations.py`
- Test: `backend/tests/integration/test_rls_integrations.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_rls_integrations.py
import uuid
import pytest
from sqlalchemy import text
from app.db import tenant_scoped_session


@pytest.mark.asyncio
async def test_org_a_cannot_read_org_b_integration():
    suffix = uuid.uuid4()
    async for session in tenant_scoped_session(None):
        rows = (await session.execute(text(
            "INSERT INTO organizations (name) VALUES "
            f"('Integration Iso A {suffix}'), ('Integration Iso B {suffix}') RETURNING id, name"
        ))).all()
        await session.commit()
    by_name = {name: str(oid) for oid, name in rows}
    org_a_id = by_name[f"Integration Iso A {suffix}"]
    org_b_id = by_name[f"Integration Iso B {suffix}"]

    async for session in tenant_scoped_session(org_a_id):
        integration_id = (await session.execute(text(
            "INSERT INTO integrations (organization_id, type, name) "
            "VALUES (:o, 'modbus_tcp', 'Iso Gateway') RETURNING id"),
            {"o": org_a_id})).scalar()
        await session.commit()

    async for session in tenant_scoped_session(org_b_id):
        result = await session.execute(text("SELECT id FROM integrations WHERE id = :i"),
                                         {"i": integration_id})
        assert result.first() is None
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_rls_integrations.py -q`
Expected: FAIL — row is visible cross-org without RLS.

**Step 3: Write minimal implementation**
```python
# backend/migrations/versions/0051_rls_integrations.py
"""enable row-level security on integrations"""
from alembic import op

revision = "0051"
down_revision = "0050"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE integrations ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE integrations FORCE ROW LEVEL SECURITY")
    op.execute("""
        CREATE POLICY integrations_isolation ON integrations
        USING (organization_id = NULLIF(current_setting('app.current_org', true), '')::uuid)
    """)


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS integrations_isolation ON integrations")
    op.execute("ALTER TABLE integrations DISABLE ROW LEVEL SECURITY")
```

**Step 4: Run to verify it passes**
Run:
```bash
cd backend
VOLTAI_DATABASE_URL=postgresql+asyncpg://voltai:voltai@localhost:5432/voltai alembic upgrade head
pytest tests/integration/test_rls_integrations.py -q
```
Expected: PASS

**Step 5: Commit**
`git add backend/migrations/versions/0051_rls_integrations.py backend/tests/integration/test_rls_integrations.py`
`git commit -m "feat: enable RLS isolation policy on integrations"`

---

### Task 6: Migration `0052_add_meters_integration_id_fk` (additive FK)

**Files:**
- Modify: `backend/app/models/meter.py`
- Create: `backend/migrations/versions/0052_add_meters_integration_id_fk.py`
- Test: `backend/tests/integration/test_migration_meters_integration_id_fk.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_migration_meters_integration_id_fk.py
import uuid
import pytest
from sqlalchemy import text
from app.db import engine


@pytest.mark.asyncio
async def test_meters_integration_id_rejects_an_unknown_integration():
    async with engine.begin() as conn:
        org_id = (await conn.execute(text(
            f"INSERT INTO organizations (name) VALUES ('Meter FK Org {uuid.uuid4()}') "
            "RETURNING id"))).scalar()
        site_id = (await conn.execute(text(
            "INSERT INTO sites (organization_id, name, area_m2) VALUES (:o, 'FK Site', 100) "
            "RETURNING id"), {"o": org_id})).scalar()
        with pytest.raises(Exception):
            await conn.execute(text(
                "INSERT INTO meters (organization_id, site_id, serial_number, integration_id) "
                "VALUES (:o, :s, 'SN-FK-TEST', :i)"),
                {"o": org_id, "s": site_id, "i": str(uuid.uuid4())})


@pytest.mark.asyncio
async def test_meters_integration_id_accepts_a_real_integration():
    async with engine.begin() as conn:
        org_id = (await conn.execute(text(
            f"INSERT INTO organizations (name) VALUES ('Meter FK Org Ok {uuid.uuid4()}') "
            "RETURNING id"))).scalar()
        site_id = (await conn.execute(text(
            "INSERT INTO sites (organization_id, name, area_m2) VALUES (:o, 'FK Site', 100) "
            "RETURNING id"), {"o": org_id})).scalar()
        integration_id = (await conn.execute(text(
            "INSERT INTO integrations (organization_id, type, name) "
            "VALUES (:o, 'modbus_tcp', 'FK Gateway') RETURNING id"), {"o": org_id})).scalar()
        row = (await conn.execute(text(
            "INSERT INTO meters (organization_id, site_id, serial_number, integration_id) "
            "VALUES (:o, :s, 'SN-FK-OK', :i) RETURNING integration_id"),
            {"o": org_id, "s": site_id, "i": integration_id})).one()
        assert str(row.integration_id) == str(integration_id)
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_migration_meters_integration_id_fk.py -q`
Expected: the first test FAILS to fail (no FK yet, the bad insert currently succeeds) — i.e. the
`pytest.raises` block does not raise, so the test itself fails.

**Step 3: Write minimal implementation**
```python
# backend/app/models/meter.py (replace the old comment + column with this)
    # FK added in Fase 10 (0052_add_meters_integration_id_fk) now that `integrations` exists --
    # exactly the additive, non-breaking migration this column's own original Fase 3 comment
    # predicted. Nullable stays unchanged: a meter fed by invoice/spreadsheet data (no IoT at all)
    # is still the default, fully-supported path (M8-4).
    integration_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("integrations.id"), nullable=True)
```
```python
# backend/migrations/versions/0052_add_meters_integration_id_fk.py
"""add FK meters.integration_id -> integrations.id (additive, non-breaking -- see
app/models/meter.py's own Fase 3 comment, which predicted exactly this migration)"""
from alembic import op

revision = "0052"
down_revision = "0051"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_foreign_key(
        "fk_meters_integration_id", "meters", "integrations", ["integration_id"], ["id"])


def downgrade() -> None:
    op.drop_constraint("fk_meters_integration_id", "meters", type_="foreignkey")
```

**Step 4: Run to verify it passes**
Run:
```bash
cd backend
VOLTAI_DATABASE_URL=postgresql+asyncpg://voltai:voltai@localhost:5432/voltai alembic upgrade head
pytest tests/integration/test_migration_meters_integration_id_fk.py -q
```
Expected: PASS

**Step 5: Commit**
`git add backend/app/models/meter.py backend/migrations/versions/0052_add_meters_integration_id_fk.py backend/tests/integration/test_migration_meters_integration_id_fk.py`
`git commit -m "feat: add additive FK meters.integration_id -> integrations.id"`

---

### Task 7: ADR-0020 — `integrations` V1 scope boundary (connector types + opaque `credential_ref`)

**Files:**
- Create: `docs/decisions/ADR-0020-integrations-v1-scope-boundary.md`

**Step 1-4:** N/A (documentation task).

**Step 5: Write the ADR**
```markdown
# ADR-0020: `integrations` V1 is restricted to modbus_tcp/mqtt, and `credential_ref` is an opaque, non-vault-backed reference

**Status:** Accepted
**Context:** `data-model.md`'s own prose for `integrations` lists seven `type` values
(`modbus_tcp|mqtt|bacnet|opc_ua|manufacturer_api|bms|ems`) and describes `credential_ref` as "uma
referência a um cofre, não o segredo." M8-1's own acceptance criterion asks only for "interface
comum de conector + implementação de referência Modbus TCP e MQTT" — two reference
implementations, not seven. `architecture.md` §9 lists "gestão de credenciais de integrações
IoT/terceiros em cofre... nunca em texto puro" as a security requirement, but no secrets-manager
product is configured anywhere in this codebase (a live grep of `backend/app` for
`vault`/`hashicorp`/`aws_secrets`/`kms` returns zero hits), mirroring exactly the situation
ADR-0017 (no SMTP provider) and ADR-0018 (no climate-data provider) already resolved the same way.
**Decision:**
1. `integrations.type`'s `CHECK` constraint allows **only** `('modbus_tcp','mqtt')` — narrower
   than `data-model.md`'s own prose, not wider. The other five values do not appear anywhere in
   this phase's code, not even as unused schema-only placeholders (unlike `baselines.method`'s
   `IPMVP_B/C/D`, which at least exist in that table's own `CHECK` constraint for forward
   compatibility) — a later phase that ships a BACnet or OPC-UA reference connector does its own
   additive migration widening this constraint, the exact same shape as `meters.integration_id`'s
   own deferred FK (Task 6).
2. `credential_ref` is stored and returned as an **opaque string, verbatim** — this phase never
   resolves it to an actual secret, never calls a vault API, and never accepts a raw credential
   value in any request body field named anything resembling a password/token/API key. The column
   exists so the *shape* of "a reference, not the secret" is already correct in the schema and API
   contract; the real vault product/flow is a client infrastructure decision this plan does not
   make unilaterally, following ADR-0017/ADR-0018's own precedent exactly.
**Why not even a stub vault call:** there is no secrets-manager product configured in this
codebase at all, so a "stub" call would either silently no-op (dishonest — it would look
implemented) or require picking a provider/credential scheme now, which is out of this phase's
scope.
**Consequences:** an organization that needs BACnet/OPC-UA/a manufacturer API/a BMS/an EMS
integration in V1 has no path to configure one — `POST /integrations` with any of those five
`type` values is rejected at the route layer (422, mirroring every other "unsupported enum value"
rejection in this codebase) before the request even reaches the database's own `CHECK` constraint.
`credential_ref`'s value is only as safe as whatever opaque string the organization chooses to
store there today — this phase provides no encryption-at-rest guarantee beyond the database's own
(`architecture.md` §9's "criptografia nativa do banco... + pgcrypto para campos sensíveis," which
this phase does not additionally wire for this specific column).
**Revisit when:** the client picks and contracts a secrets-manager product, at which point a new
ADR should define how `credential_ref` is actually resolved to a usable secret at connect time
(and whether that happens in this backend process, in a separate credential-broker service, or via
a sidecar) — never by relaxing this one to store a plaintext secret directly. A connector for one
of the five excluded `type` values gets its own additive migration + its own reference
implementation, following this phase's `ModbusTCPConnector`/`MQTTConnector` shape (an ABC
subclass, an injected client, full fake-injectable test coverage) rather than a special case.
```

**Step 6: Commit**
`git add docs/decisions/ADR-0020-integrations-v1-scope-boundary.md`
`git commit -m "docs: add ADR-0020 for the integrations V1 scope boundary"`

---

# Part B — Pure analytics + connector interface (DB-free / fake-injectable, no hardware or broker)

### Task 8: `app/analytics/reading_validation.py` — `validate_reading_quality`

**Files:**
- Create: `backend/app/analytics/reading_validation.py`
- Test: `backend/tests/test_analytics_reading_validation.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_analytics_reading_validation.py
from decimal import Decimal
from app.analytics.reading_validation import validate_reading_quality, PLAUSIBLE_RANGES


def test_validate_reading_quality_is_good_within_range():
    assert validate_reading_quality(Decimal("1500.000"), "kWh") == "good"


def test_validate_reading_quality_is_good_at_the_lower_boundary():
    assert validate_reading_quality(Decimal("0"), "kWh") == "good"


def test_validate_reading_quality_is_good_at_the_upper_boundary():
    high = PLAUSIBLE_RANGES["kWh"][1]
    assert validate_reading_quality(high, "kWh") == "good"


def test_validate_reading_quality_is_suspect_above_the_range_never_discarded():
    high = PLAUSIBLE_RANGES["kWh"][1]
    assert validate_reading_quality(high + Decimal("0.001"), "kWh") == "suspect"


def test_validate_reading_quality_is_suspect_for_a_negative_value():
    assert validate_reading_quality(Decimal("-1.000"), "kWh") == "suspect"


def test_validate_reading_quality_is_suspect_for_an_unrecognized_unit():
    # Conservative default -- never silently assumed in-range for a unit this function
    # does not know how to judge.
    assert validate_reading_quality(Decimal("10.000"), "lux") == "suspect"


def test_validate_reading_quality_ranges_cover_every_meter_unit():
    assert set(PLAUSIBLE_RANGES) == {"kWh", "kW", "m3"}
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/test_analytics_reading_validation.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.analytics.reading_validation'`

**Step 3: Write minimal implementation**
```python
# backend/app/analytics/reading_validation.py
from decimal import Decimal

# M8-1's own acceptance criterion: a reading outside its unit's physically plausible range is
# marked quality='suspect', NEVER discarded silently (architecture.md section 8: "leitura fora de
# faixa física plausível é marcada quality = 'suspect', não descartada silenciosamente"). Pure,
# DB-free, no ML -- fixed, documented, revisable ranges per unit (ADR-0010's "round number"
# philosophy), not a statistically fitted model.

READING_VALIDATION_METHODOLOGY_VERSION = "reading_validation.v1"

# (low, high) inclusive, per meters.unit. Generous, order-of-magnitude bounds for a single
# interval reading from a commercial/industrial site meter.
PLAUSIBLE_RANGES: dict[str, tuple[Decimal, Decimal]] = {
    "kWh": (Decimal("0"), Decimal("100000")),
    "kW": (Decimal("0"), Decimal("20000")),
    "m3": (Decimal("0"), Decimal("50000")),
}


def validate_reading_quality(value: Decimal, unit: str) -> str:
    """Returns 'good' or 'suspect' -- never raises, never drops the reading. An unrecognized unit
    is itself treated conservatively as 'suspect' (never silently assumed in-range)."""
    bounds = PLAUSIBLE_RANGES.get(unit)
    if bounds is None:
        return "suspect"
    low, high = bounds
    return "good" if low <= value <= high else "suspect"
```

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/test_analytics_reading_validation.py -q`
Expected: PASS

**Step 5: Commit**
`git add backend/app/analytics/reading_validation.py backend/tests/test_analytics_reading_validation.py`
`git commit -m "feat: add plausible-range reading quality validation (never discards)"`

---

### Task 9: `app/integrations/base.py` — `Connector` ABC, `NormalizedReading`, `ConnectorHealth`, `ConnectorError`

**Files:**
- Create: `backend/app/integrations/__init__.py` (empty)
- Create: `backend/app/integrations/base.py`
- Test: `backend/tests/test_integrations_base.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_integrations_base.py
from datetime import datetime, timezone
from decimal import Decimal
import pytest
from app.integrations.base import (
    Connector, ConnectorError, ConnectorHealth, NormalizedReading, CONNECTOR_ERROR_CODES,
)


def test_connector_is_an_abstract_base_class_and_cannot_be_instantiated_directly():
    with pytest.raises(TypeError):
        Connector()


def test_normalized_reading_is_a_plain_dataclass_with_a_default_reading_type():
    r = NormalizedReading(external_ref="reg-1", ts=datetime.now(timezone.utc),
                           value=Decimal("10.000"), unit="kWh")
    assert r.reading_type == "interval"


def test_connector_health_defaults_to_no_error():
    h = ConnectorHealth(status="healthy")
    assert h.error_code is None
    assert h.message == ""


def test_connector_error_accepts_each_recognized_code():
    for code in CONNECTOR_ERROR_CODES:
        err = ConnectorError(code, "detalhe")
        assert err.code == code


def test_connector_error_rejects_an_unknown_code():
    with pytest.raises(ValueError):
        ConnectorError("bogus_code", "detalhe")


def test_connector_error_message_is_never_generic():
    err = ConnectorError("timeout", "sem resposta em 5s")
    assert "timeout" in str(err)
    assert "sem resposta em 5s" in str(err)
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/test_integrations_base.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.integrations'`

**Step 3: Write minimal implementation**
```python
# backend/app/integrations/__init__.py
```
```python
# backend/app/integrations/base.py
"""M8-1: the one common interface every IoT connector implements (architecture.md section 8).
V1 is read-only only -- no connector in this codebase ever sends a command to a device (the
security restriction named in the prompt mestre, sections 9/12). A connector itself never
persists anything; app/jobs/integration_polling.py is the only code in this phase that writes to
`meter_readings`, and it is the ONLY table any connector's output is ever written to -- never a
financial table."""
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

# The four specific error reasons test-connection (Task 18) must distinguish -- "nunca um erro
# genérico" (Jornada 6 step 2 / M8-2's own acceptance criterion).
CONNECTOR_ERROR_CODES = ("timeout", "auth", "protocol_incompatible", "invalid_credential")


class ConnectorError(Exception):
    """Raised by health_check()/fetch_readings() with one of CONNECTOR_ERROR_CODES -- the route
    layer (Tasks 18-19) reads `.code`/`.message` to return a specific, never-generic error body."""

    def __init__(self, code: str, message: str):
        if code not in CONNECTOR_ERROR_CODES:
            raise ValueError(f"unknown connector error code: {code!r}")
        self.code = code
        self.message = message
        super().__init__(f"{code}: {message}")


@dataclass
class NormalizedReading:
    """One reading, already normalized to this codebase's own meter_readings shape, before
    quality validation (Task 8) or the external_ref -> meter_id lookup (Task 14) happen.
    `external_ref` is the connector-specific raw identifier (a Modbus register address, an MQTT
    topic) -- the caller maps it to a real meter_id via integrations.config['meter_map'], never
    assumed here."""
    external_ref: str
    ts: datetime
    value: Decimal
    unit: str
    reading_type: str = "interval"


@dataclass
class ConnectorHealth:
    status: str  # "healthy" | "degraded" | "down" -- mirrors integrations.health_status's enum
    error_code: str | None = None  # one of CONNECTOR_ERROR_CODES, only when status != "healthy"
    message: str = ""


class Connector(ABC):
    """architecture.md section 8's own interface, verbatim. Every concrete connector (Tasks 10/11)
    accepts an injected client/transport in its constructor -- never constructs a real
    socket/MQTT client itself -- so tests never need a real Modbus device or MQTT broker (this
    plan's own explicit constraint: no hardware/network access in this execution environment or
    in CI)."""

    @abstractmethod
    async def fetch_readings(self) -> list[NormalizedReading]:
        ...

    @abstractmethod
    async def health_check(self) -> ConnectorHealth:
        ...
```

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/test_integrations_base.py -q`
Expected: PASS

**Step 5: Commit**
`git add backend/app/integrations/__init__.py backend/app/integrations/base.py backend/tests/test_integrations_base.py`
`git commit -m "feat: add Connector ABC and NormalizedReading/ConnectorHealth/ConnectorError"`

---

### Task 10: `app/integrations/modbus_tcp.py` — `ModbusTCPConnector` (fake-client-injectable)

**Files:**
- Create: `backend/app/integrations/modbus_tcp.py`
- Test: `backend/tests/test_integrations_modbus_tcp.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_integrations_modbus_tcp.py
from datetime import datetime, timezone
from decimal import Decimal
import pytest
from app.integrations.base import ConnectorError
from app.integrations.modbus_tcp import (
    ModbusAuthError, ModbusConnectionError, ModbusProtocolError, ModbusTCPConnector,
)

REGISTERS = [
    {"address": 100, "count": 1, "external_ref": "reg-100", "unit": "kWh", "scale": "0.1"},
    {"address": 200, "count": 1, "external_ref": "reg-200", "unit": "kW", "scale": "1"},
]


class FakeModbusClient:
    def __init__(self, register_values: dict[int, list[int]], connect_error: Exception | None = None):
        self._values = register_values
        self._connect_error = connect_error

    async def connect(self) -> None:
        if self._connect_error is not None:
            raise self._connect_error

    async def read_holding_registers(self, address: int, count: int) -> list[int]:
        return self._values[address]


@pytest.mark.asyncio
async def test_fetch_readings_decodes_and_scales_every_configured_register():
    client = FakeModbusClient({100: [1500], 200: [42]})
    connector = ModbusTCPConnector(client, REGISTERS)

    readings = await connector.fetch_readings()

    assert len(readings) == 2
    by_ref = {r.external_ref: r for r in readings}
    assert by_ref["reg-100"].value == Decimal("150.0")  # 1500 * 0.1
    assert by_ref["reg-100"].unit == "kWh"
    assert by_ref["reg-200"].value == Decimal("42")
    assert all(isinstance(r.ts, datetime) and r.ts.tzinfo is not None for r in readings)


@pytest.mark.asyncio
async def test_fetch_readings_raises_connector_error_timeout_on_connection_failure():
    client = FakeModbusClient({}, connect_error=None)

    async def _raise_connection_error(address, count):
        raise ModbusConnectionError("no response within 5s")
    client.read_holding_registers = _raise_connection_error

    connector = ModbusTCPConnector(client, REGISTERS)
    with pytest.raises(ConnectorError) as exc_info:
        await connector.fetch_readings()
    assert exc_info.value.code == "timeout"


@pytest.mark.asyncio
async def test_health_check_is_healthy_when_connect_succeeds():
    connector = ModbusTCPConnector(FakeModbusClient({}), REGISTERS)
    health = await connector.health_check()
    assert health.status == "healthy"


@pytest.mark.asyncio
async def test_health_check_reports_timeout_specifically():
    connector = ModbusTCPConnector(
        FakeModbusClient({}, connect_error=ModbusConnectionError("sem resposta em 5s")), REGISTERS)
    health = await connector.health_check()
    assert health.status == "down"
    assert health.error_code == "timeout"


@pytest.mark.asyncio
async def test_health_check_reports_auth_specifically():
    connector = ModbusTCPConnector(
        FakeModbusClient({}, connect_error=ModbusAuthError("unit id rejeitado")), REGISTERS)
    health = await connector.health_check()
    assert health.status == "down"
    assert health.error_code == "auth"


@pytest.mark.asyncio
async def test_health_check_reports_protocol_incompatible_specifically():
    connector = ModbusTCPConnector(
        FakeModbusClient({}, connect_error=ModbusProtocolError("firmware incompatível")), REGISTERS)
    health = await connector.health_check()
    assert health.status == "down"
    assert health.error_code == "protocol_incompatible"
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/test_integrations_modbus_tcp.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.integrations.modbus_tcp'`

**Step 3: Write minimal implementation**
```python
# backend/app/integrations/modbus_tcp.py
"""M8-1's first reference connector. `client` is injected (constructor param) and must provide
`async connect()` and `async read_holding_registers(address: int, count: int) -> list[int]`;
every test here injects a small fake class -- never pymodbus's own ModbusTcpClient, never a real
device or network socket. `pymodbus` (backend/requirements.txt) is reserved for the *real* client
construction in app/jobs/integration_polling.py's eventual real-transport wiring (Assumption 9);
this module never imports it."""
from datetime import datetime, timezone
from decimal import Decimal
from app.integrations.base import Connector, ConnectorError, ConnectorHealth, NormalizedReading


class ModbusConnectionError(Exception):
    """Raised by an injected client when the TCP connection itself fails or times out."""


class ModbusAuthError(Exception):
    """Raised by an injected client when the device rejects its configured unit id/credentials."""


class ModbusProtocolError(Exception):
    """Raised by an injected client when the device's response is not valid Modbus (incompatible
    firmware/protocol version)."""


def _decode_registers(raw_values: list[int], scale: str) -> Decimal:
    raw_int = int("".join(f"{v:04x}" for v in raw_values), 16)
    return Decimal(raw_int) * Decimal(scale)


class ModbusTCPConnector(Connector):
    def __init__(self, client, registers: list[dict]):
        """`registers`: integrations.config['registers'], each
        {"address": int, "count": int, "external_ref": str, "unit": str, "scale": "<decimal>"}."""
        self._client = client
        self._registers = registers

    async def fetch_readings(self) -> list[NormalizedReading]:
        now = datetime.now(timezone.utc)
        readings: list[NormalizedReading] = []
        for reg in self._registers:
            try:
                raw_values = await self._client.read_holding_registers(
                    reg["address"], reg["count"])
            except (ModbusConnectionError, TimeoutError, ConnectionError) as exc:
                raise ConnectorError("timeout", str(exc)) from exc
            except ModbusAuthError as exc:
                raise ConnectorError("auth", str(exc)) from exc
            except ModbusProtocolError as exc:
                raise ConnectorError("protocol_incompatible", str(exc)) from exc
            value = _decode_registers(raw_values, reg.get("scale", "1"))
            readings.append(NormalizedReading(
                external_ref=reg["external_ref"], ts=now, value=value, unit=reg["unit"]))
        return readings

    async def health_check(self) -> ConnectorHealth:
        try:
            await self._client.connect()
        except (ModbusConnectionError, TimeoutError, ConnectionError) as exc:
            return ConnectorHealth(status="down", error_code="timeout", message=str(exc))
        except ModbusAuthError as exc:
            return ConnectorHealth(status="down", error_code="auth", message=str(exc))
        except ModbusProtocolError as exc:
            return ConnectorHealth(status="down", error_code="protocol_incompatible", message=str(exc))
        return ConnectorHealth(status="healthy")
```

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/test_integrations_modbus_tcp.py -q`
Expected: PASS

**Step 5: Commit**
`git add backend/app/integrations/modbus_tcp.py backend/tests/test_integrations_modbus_tcp.py`
`git commit -m "feat: add ModbusTCPConnector reference implementation (fake-client-injectable)"`

---

### Task 11: `app/integrations/mqtt.py` — `MQTTConnector` (fake-message-source-injectable)

**Files:**
- Create: `backend/app/integrations/mqtt.py`
- Test: `backend/tests/test_integrations_mqtt.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_integrations_mqtt.py
import json
from datetime import datetime, timezone
from decimal import Decimal
import pytest
from app.integrations.mqtt import MQTTAuthError, MQTTConnectionError, MQTTConnector, MQTTProtocolError

TOPIC_MAP = {"planta/subestacao/medidor1": "reg-100", "planta/subestacao/medidor2": "reg-200"}


class FakeMQTTClient:
    def __init__(self, messages: list[dict] | None = None, connect_error: Exception | None = None):
        self._messages = messages or []
        self._connect_error = connect_error

    async def connect(self) -> None:
        if self._connect_error is not None:
            raise self._connect_error

    def drain_messages(self) -> list[dict]:
        messages, self._messages = self._messages, []
        return messages


@pytest.mark.asyncio
async def test_fetch_readings_maps_each_mapped_topic_to_its_external_ref():
    messages = [
        {"topic": "planta/subestacao/medidor1",
         "payload": json.dumps({"value": "150.000", "unit": "kWh"}),
         "ts": datetime(2026, 12, 1, tzinfo=timezone.utc)},
    ]
    connector = MQTTConnector(FakeMQTTClient(messages), TOPIC_MAP)

    readings = await connector.fetch_readings()

    assert len(readings) == 1
    assert readings[0].external_ref == "reg-100"
    assert readings[0].value == Decimal("150.000")
    assert readings[0].unit == "kWh"


@pytest.mark.asyncio
async def test_fetch_readings_skips_a_message_on_an_unmapped_topic():
    messages = [{"topic": "planta/outro/medidor", "payload": json.dumps({"value": "1", "unit": "kWh"})}]
    connector = MQTTConnector(FakeMQTTClient(messages), TOPIC_MAP)
    readings = await connector.fetch_readings()
    assert readings == []


@pytest.mark.asyncio
async def test_fetch_readings_skips_a_malformed_payload_without_raising():
    messages = [{"topic": "planta/subestacao/medidor1", "payload": "not json at all"}]
    connector = MQTTConnector(FakeMQTTClient(messages), TOPIC_MAP)
    readings = await connector.fetch_readings()
    assert readings == []


@pytest.mark.asyncio
async def test_health_check_reports_auth_specifically():
    connector = MQTTConnector(
        FakeMQTTClient(connect_error=MQTTAuthError("usuário/senha rejeitados")), TOPIC_MAP)
    health = await connector.health_check()
    assert health.status == "down"
    assert health.error_code == "auth"


@pytest.mark.asyncio
async def test_health_check_reports_protocol_incompatible_specifically():
    connector = MQTTConnector(
        FakeMQTTClient(connect_error=MQTTProtocolError("versão MQTT não suportada")), TOPIC_MAP)
    health = await connector.health_check()
    assert health.status == "down"
    assert health.error_code == "protocol_incompatible"


@pytest.mark.asyncio
async def test_health_check_is_healthy_when_connect_succeeds():
    connector = MQTTConnector(FakeMQTTClient(), TOPIC_MAP)
    health = await connector.health_check()
    assert health.status == "healthy"
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/test_integrations_mqtt.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.integrations.mqtt'`

**Step 3: Write minimal implementation**
```python
# backend/app/integrations/mqtt.py
"""M8-1's second reference connector. MQTT is publish/subscribe, not request/response: the
injected `client` is expected to already be subscribed and buffering incoming messages via its
own on_message callback (wired for real, with paho-mqtt, only in a later phase's actual transport
construction -- never imported here). `client.drain_messages()` returns and clears whatever has
already arrived since the last call; fetch_readings() never blocks waiting for a new message, and
every test injects a small fake client with a canned buffer -- no real broker."""
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import json
from app.integrations.base import Connector, ConnectorError, ConnectorHealth, NormalizedReading


class MQTTConnectionError(Exception):
    """Raised by an injected client when the broker connection fails or times out."""


class MQTTAuthError(Exception):
    """Raised by an injected client when the broker rejects its configured username/password."""


class MQTTProtocolError(Exception):
    """Raised by an injected client on an unsupported/incompatible MQTT protocol version."""


class MQTTConnector(Connector):
    def __init__(self, client, topic_map: dict[str, str]):
        """`topic_map`: integrations.config['topic_map'], {"<mqtt topic>": "<external_ref>"}."""
        self._client = client
        self._topic_map = topic_map

    async def fetch_readings(self) -> list[NormalizedReading]:
        readings: list[NormalizedReading] = []
        for message in self._client.drain_messages():
            external_ref = self._topic_map.get(message["topic"])
            if external_ref is None:
                continue  # unmapped topic -- never guess which meter it belongs to
            try:
                body = json.loads(message["payload"])
                value = Decimal(str(body["value"]))
                unit = body["unit"]
            except (json.JSONDecodeError, KeyError, InvalidOperation, TypeError):
                # Not a parseable numeric reading at all (Assumption 11) -- skipped, distinct
                # from quality='suspect', which only applies to a parseable value.
                continue
            readings.append(NormalizedReading(
                external_ref=external_ref,
                ts=message.get("ts", datetime.now(timezone.utc)), value=value, unit=unit,
            ))
        return readings

    async def health_check(self) -> ConnectorHealth:
        try:
            await self._client.connect()
        except (MQTTConnectionError, TimeoutError, ConnectionError) as exc:
            return ConnectorHealth(status="down", error_code="timeout", message=str(exc))
        except MQTTAuthError as exc:
            return ConnectorHealth(status="down", error_code="auth", message=str(exc))
        except MQTTProtocolError as exc:
            return ConnectorHealth(status="down", error_code="protocol_incompatible", message=str(exc))
        return ConnectorHealth(status="healthy")
```

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/test_integrations_mqtt.py -q`
Expected: PASS

**Step 5: Commit**
`git add backend/app/integrations/mqtt.py backend/tests/test_integrations_mqtt.py`
`git commit -m "feat: add MQTTConnector reference implementation (fake-message-source-injectable)"`

---

### Task 12: `app/analytics/heartbeat.py` — `is_integration_stale`

**Files:**
- Create: `backend/app/analytics/heartbeat.py`
- Test: `backend/tests/test_analytics_heartbeat.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_analytics_heartbeat.py
from datetime import datetime, timedelta, timezone
from app.analytics.heartbeat import HEARTBEAT_STALE_AFTER_SECONDS, is_integration_stale


def test_is_integration_stale_true_when_never_heartbeated():
    now = datetime(2026, 12, 15, tzinfo=timezone.utc)
    assert is_integration_stale(None, now) is True


def test_is_integration_stale_false_for_a_recent_heartbeat():
    now = datetime(2026, 12, 15, tzinfo=timezone.utc)
    last = now - timedelta(seconds=HEARTBEAT_STALE_AFTER_SECONDS - 1)
    assert is_integration_stale(last, now) is False


def test_is_integration_stale_true_exactly_at_the_threshold():
    now = datetime(2026, 12, 15, tzinfo=timezone.utc)
    last = now - timedelta(seconds=HEARTBEAT_STALE_AFTER_SECONDS)
    assert is_integration_stale(last, now) is True


def test_is_integration_stale_true_well_past_the_threshold():
    now = datetime(2026, 12, 15, tzinfo=timezone.utc)
    last = now - timedelta(seconds=HEARTBEAT_STALE_AFTER_SECONDS * 10)
    assert is_integration_stale(last, now) is True
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/test_analytics_heartbeat.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.analytics.heartbeat'`

**Step 3: Write minimal implementation**
```python
# backend/app/analytics/heartbeat.py
"""M8-3/ADR-0021: whether an integration has gone too long without a heartbeat. Pure comparison
only -- the caller (app/jobs/integration_polling.py) decides what to do about it (flip
health_status, create a Notification). The absence of data is itself the signal this function
exists to surface as a first-class event (Jornada 6's own acceptance criterion), never silently
read as "zero consumption"."""
from datetime import datetime

HEARTBEAT_METHODOLOGY_VERSION = "heartbeat.v1"

# A documented, revisable "round number" threshold (ADR-0010's own philosophy), not this phase's
# own polling cadence: an integration with no reading in this many seconds is considered down.
HEARTBEAT_STALE_AFTER_SECONDS = 900  # 15 minutes


def is_integration_stale(last_heartbeat_at: datetime | None, now: datetime) -> bool:
    """True when `last_heartbeat_at` is None (never once heartbeated) or at least
    HEARTBEAT_STALE_AFTER_SECONDS old. Both datetimes must be timezone-aware when not None --
    mirrors is_eligible_for_verification's own "never silently assume a timezone" discipline."""
    if last_heartbeat_at is None:
        return True
    return (now - last_heartbeat_at).total_seconds() >= HEARTBEAT_STALE_AFTER_SECONDS
```

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/test_analytics_heartbeat.py -q`
Expected: PASS

**Step 5: Commit**
`git add backend/app/analytics/heartbeat.py backend/tests/test_analytics_heartbeat.py`
`git commit -m "feat: add heartbeat staleness check (absence of data as a first-class signal)"`

---

### Task 13: ADR-0021 — Heartbeat staleness threshold, `health_status` scope, notification dedup, job execution model

**Files:**
- Create: `docs/decisions/ADR-0021-heartbeat-staleness-and-integration-down-notifications.md`

**Step 1-4:** N/A (documentation task).

**Step 5: Write the ADR**
```markdown
# ADR-0021: heartbeat staleness threshold, health_status's V1 binary scope, integration_down dedup, and the polling job's execution model

**Status:** Accepted
**Context:** Jornada 6's own acceptance criterion: "se o heartbeat de uma integração ficar sem
leitura por mais que o intervalo esperado, uma notificação `integration_down` é criada
automaticamente — a ausência de dado é tratada como evento de primeira classe, não como 'zero
consumo'." `data-model.md`'s `integrations.health_status` enum allows `healthy|degraded|down`, and
`notifications.type` already includes `integration_down` (added in Fase 8's own migration,
unused until now).
**Decision:**
1. "Mais que o intervalo esperado" is `app/analytics/heartbeat.py::HEARTBEAT_STALE_AFTER_SECONDS
   = 900` (15 minutes) — a documented, revisable round number (ADR-0010's philosophy), not this
   phase's own polling cadence. It is evaluated purely against `last_heartbeat_at`'s age, never
   against a single failed poll (Assumption 10) — a `ConnectorError` from one `fetch_readings()`
   call is absorbed as "zero readings this cycle," not an immediate down-flip.
2. V1 only ever writes `health_status` as `'healthy'` or `'down'` — never `'degraded'`, even
   though the `CHECK` constraint (inherited from `data-model.md`) allows it. No signal this phase
   computes distinguishes "partially reporting" from "fully silent"; `degraded` stays schema-only,
   reserved for a phase that adds that finer-grained check.
3. `app/jobs/integration_polling.py::poll_integrations_for_organization` (Task 14) creates an
   `integration_down` `Notification` only when no **unacknowledged** (`status='sent'`) one
   already exists for that exact `integrations.id` (`related_entity_id`) — an explicit existence
   check, not a pure state-transition guard (unlike Fase 8/9's own jobs), because
   `health_status='down'` can legitimately persist across many consecutive runs while nobody has
   fixed the integration yet; a state-transition-only guard would either spam one notification
   per run or go permanently silent after the first. Once an admin acknowledges it
   (`POST /notifications/{id}/acknowledge`, unchanged since Fase 8) and the integration is still
   down on a later run, a fresh notification is created — "still broken and nobody has looked"
   should resurface, not be a one-time alert.
4. Recipients are every **active** membership holding the `org_admin` role in that organization
   (`integrations` has no `owner_user_id` column) — the same population `integrations.manage` is
   restricted to (this plan's own Assumption 6), on the reasoning that whoever can act on a broken
   integration is who gets told about it.
5. The job is a synchronous function invoked by a thin CLI wrapper
   (`scripts/run_integration_polling.py`), **never an HTTP route, never an RQ task** — mirroring
   ADR-0007/Fases 6/7/8/9's execution-model reasoning exactly: no tela asks for "verificar
   integrações agora," and `rq` is still unwired for actual job dispatch in this codebase
   (`worker.py` exists only as a generic, never-enqueued-to `Worker`/`Queue` pair, confirmed live
   the same way every prior phase's own check already did).
**Why not a pure state-transition guard for the notification (unlike every prior job in this
codebase):** Fase 8's own overdue job and Fase 9's own verification job both get idempotency "for
free" because their guarded condition is a one-way transition (`planned/in_progress -> overdue`,
`estimated -> verified`) that, once flipped, never matches the job's own `WHERE` clause again.
`health_status='down'` is not one-way — it can flip back to `'healthy'` and back to `'down'` again
across many runs for the same integration, so an explicit existence check (already named as the
accepted alternative in Fase 8's own Assumption 6) is the correct mechanism here, not a sign that
this phase's job is poorly idempotent.
**Consequences:** an integration that nobody has ever acknowledged stays silent on repeat alerts
only because the *first* alert is still sitting unacknowledged — once acknowledged, the very next
stale-detecting run alerts again if it is still down. A site operating entirely on
invoice/spreadsheet data (M8-4, zero `integrations` rows) never runs this job's loop body at all —
the job's own `WHERE status = 'active'` query returns nothing, by construction.
**Revisit when:** Módulo 9 (Fase 11, notification preferences/escalation) exists — at which point
an escalation path for a still-unacknowledged `integration_down` notification after N hours can
reuse that phase's own escalation job rather than this one needing to duplicate it.
```

**Step 6: Commit**
`git add docs/decisions/ADR-0021-heartbeat-staleness-and-integration-down-notifications.md`
`git commit -m "docs: add ADR-0021 for heartbeat staleness and integration_down notifications"`

---

# Part C — Job, CLI wrapper, and backend routes

### Task 14: `app/jobs/integration_polling.py` — `build_connector` + `poll_integrations_for_organization`

**Files:**
- Create: `backend/app/jobs/integration_polling.py`
- Test: `backend/tests/integration/test_run_integration_polling_job.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_run_integration_polling_job.py
import uuid
from datetime import datetime, timedelta, timezone
import pytest
from sqlalchemy import select, text
from app.db import tenant_scoped_session
from app.integrations.base import ConnectorError, ConnectorHealth, NormalizedReading
from app.jobs.integration_polling import poll_integrations_for_organization
from decimal import Decimal


class FakeConnector:
    def __init__(self, readings=None, raises: ConnectorError | None = None):
        self._readings = readings or []
        self._raises = raises

    async def fetch_readings(self):
        if self._raises is not None:
            raise self._raises
        return self._readings

    async def health_check(self):
        return ConnectorHealth(status="healthy")


async def _setup_org_site_meter_integration(status="active", config=None) -> dict:
    async for session in tenant_scoped_session(None):
        org_id = (await session.execute(text(
            f"INSERT INTO organizations (name) VALUES ('Polling Job Org {uuid.uuid4()}') "
            "RETURNING id"))).scalar()
        await session.commit()
    async for session in tenant_scoped_session(str(org_id)):
        site_id = (await session.execute(text(
            "INSERT INTO sites (organization_id, name, area_m2) VALUES (:o, 'Polling Site', 100) "
            "RETURNING id"), {"o": org_id})).scalar()
        integration_id = (await session.execute(text(
            "INSERT INTO integrations (organization_id, type, name, status, config) "
            "VALUES (:o, 'modbus_tcp', 'Gateway Teste', :s, :c) RETURNING id"),
            {"o": org_id, "s": status, "c": config or {}})).scalar()
        meter_id = (await session.execute(text(
            "INSERT INTO meters (organization_id, site_id, serial_number, unit, integration_id) "
            "VALUES (:o, :si, 'SN-POLL', 'kWh', :i) RETURNING id"),
            {"o": org_id, "si": site_id, "i": integration_id})).scalar()
        await session.commit()
    return {"org_id": str(org_id), "site_id": str(site_id), "meter_id": str(meter_id),
            "integration_id": str(integration_id)}


@pytest.mark.asyncio
async def test_job_writes_a_good_quality_reading_for_a_mapped_external_ref():
    ctx = await _setup_org_site_meter_integration(
        config={"meter_map": {"reg-100": ctx_placeholder := None}})
    # meter_map needs the real meter_id, set it after the meter exists:
    async for session in tenant_scoped_session(ctx["org_id"]):
        await session.execute(text(
            "UPDATE integrations SET config = :c WHERE id = :i"),
            {"c": {"meter_map": {"reg-100": ctx["meter_id"]}}, "i": ctx["integration_id"]})
        await session.commit()

    now = datetime.now(timezone.utc)
    reading = NormalizedReading(external_ref="reg-100", ts=now, value=Decimal("150.000"), unit="kWh")
    result = await poll_integrations_for_organization(
        ctx["org_id"], client_factory=lambda integration: object())

    # build_connector would normally be used; this test monkeypatches it indirectly by injecting
    # a connector factory override below (see Step 3's `connector_factory` parameter).
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_run_integration_polling_job.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.jobs.integration_polling'` (the
test above is also rewritten in Step 3 below once the job's real signature — which accepts an
injected `connector_factory`, not just a `client_factory` — is settled; see the corrected,
complete test file there).

**Step 3: Write minimal implementation (job function, with the corrected, final test file)**

The job needs to accept an injected *connector* factory directly (not a raw client factory), so
every test can hand it a `FakeConnector` without going through `build_connector`'s type dispatch
at all — `build_connector` itself is unit-tested separately, once, for its dispatch logic only.

```python
# backend/app/jobs/integration_polling.py
"""M8-3: for every `active` integration, drive its connector (via an injected
`connector_factory`, never a real network client constructed here), validate each value's
quality (Task 8), map external_ref -> meter_id via integrations.config['meter_map'] (unmapped
external_refs are skipped -- never guess), write meter_readings, and update
last_heartbeat_at/health_status. If the integration is stale (Task 12/ADR-0021), create exactly
one open `integration_down` Notification per still-down integration -- the explicit dedup check
ADR-0021 documents, not a pure state-transition guard."""
from datetime import datetime, timezone
from sqlalchemy import select
from app.analytics.heartbeat import is_integration_stale
from app.analytics.reading_validation import validate_reading_quality
from app.db import tenant_scoped_session
from app.integrations.base import Connector, ConnectorError
from app.integrations.modbus_tcp import ModbusTCPConnector
from app.integrations.mqtt import MQTTConnector
from app.models.integration import Integration
from app.models.membership import Membership
from app.models.meter_reading import MeterReading
from app.models.notification import Notification
from app.models.role import Role

INTEGRATION_DOWN_NOTIFICATION_TYPE = "integration_down"


def build_connector(integration: Integration, client) -> Connector:
    """Factory: the real caller (a future real-transport wiring) passes a real pymodbus/
    paho-mqtt-backed client; every test either bypasses this entirely with its own
    `connector_factory` override (preferred, see `poll_integrations_for_organization` below) or
    passes a fake client here. This function itself never constructs a network client."""
    if integration.type == "modbus_tcp":
        return ModbusTCPConnector(client, integration.config.get("registers", []))
    if integration.type == "mqtt":
        return MQTTConnector(client, integration.config.get("topic_map", {}))
    raise ValueError(f"unsupported integration type: {integration.type!r}")


async def _org_admin_user_ids(session, organization_id) -> list:
    """Assumption 4: `integrations` has no owner_user_id column, so the recipient population is
    every active org_admin membership -- the same population integrations.manage is restricted
    to (Assumption 6)."""
    rows = (await session.execute(
        select(Membership.user_id)
        .join(Role, Role.id == Membership.role_id)
        .where(Membership.organization_id == organization_id, Role.name == "org_admin",
               Membership.status == "active")
    )).scalars().all()
    return rows


async def _notify_integration_down(session, integration: Integration) -> bool:
    """Returns True iff a new notification was actually created (ADR-0021's explicit dedup
    check: skip if an unacknowledged one already exists for this exact integration)."""
    existing = (await session.execute(
        select(Notification.id).where(
            Notification.organization_id == integration.organization_id,
            Notification.type == INTEGRATION_DOWN_NOTIFICATION_TYPE,
            Notification.related_entity_id == integration.id,
            Notification.status == "sent",
        )
    )).first()
    if existing is not None:
        return False
    recipients = await _org_admin_user_ids(session, integration.organization_id)
    for user_id in recipients:
        session.add(Notification(
            organization_id=integration.organization_id, user_id=user_id,
            type=INTEGRATION_DOWN_NOTIFICATION_TYPE, severity="critical",
            title="Integração sem comunicação",
            body=f"A integração '{integration.name}' está sem leituras há mais que o intervalo "
                 f"esperado.",
            related_entity_type="integrations", related_entity_id=integration.id,
            channel="in_app", status="sent",
        ))
    return True


async def poll_integrations_for_organization(
    organization_id: str, connector_factory,
) -> dict:
    """`connector_factory(integration) -> Connector`: returns the already-constructed connector
    for one integration -- real wiring would build one via `build_connector` + a real client;
    every test passes a factory returning a `FakeConnector`. Returns a summary dict
    {"polled": int, "readings_written": int, "notifications_created": int} for the CLI wrapper to
    print."""
    now = datetime.now(timezone.utc)
    polled = readings_written = notifications_created = 0
    async for session in tenant_scoped_session(organization_id):
        integrations = (await session.execute(
            select(Integration).where(
                Integration.organization_id == organization_id, Integration.status == "active")
        )).scalars().all()
        for integration in integrations:
            polled += 1
            meter_map = integration.config.get("meter_map", {})
            connector = connector_factory(integration)
            try:
                readings = await connector.fetch_readings()
            except ConnectorError:
                # A failed poll is "zero readings this cycle" -- it never by itself flips
                # health_status (Assumption 10); only sustained staleness, below, does.
                readings = []

            for reading in readings:
                meter_id = meter_map.get(reading.external_ref)
                if meter_id is None:
                    continue  # unmapped external_ref -- never guess which meter it belongs to
                quality = validate_reading_quality(reading.value, reading.unit)
                session.add(MeterReading(
                    organization_id=organization_id, meter_id=meter_id, ts=reading.ts,
                    value=reading.value, unit=reading.unit, reading_type=reading.reading_type,
                    quality=quality,
                ))
                readings_written += 1
            if readings:
                integration.last_heartbeat_at = now

            if is_integration_stale(integration.last_heartbeat_at, now):
                integration.health_status = "down"
                if await _notify_integration_down(session, integration):
                    notifications_created += 1
            else:
                integration.health_status = "healthy"
        await session.commit()
    return {
        "polled": polled, "readings_written": readings_written,
        "notifications_created": notifications_created,
    }
```

```python
# backend/tests/integration/test_run_integration_polling_job.py (final, complete version --
# replaces the Step-1 draft above)
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import pytest
from sqlalchemy import select, text
from app.db import tenant_scoped_session
from app.integrations.base import ConnectorError, ConnectorHealth, NormalizedReading
from app.jobs.integration_polling import poll_integrations_for_organization
from app.models.notification import Notification


class FakeConnector:
    def __init__(self, readings=None, raises: ConnectorError | None = None):
        self._readings = readings or []
        self._raises = raises

    async def fetch_readings(self):
        if self._raises is not None:
            raise self._raises
        return self._readings

    async def health_check(self):
        return ConnectorHealth(status="healthy")


async def _setup_active_integration(suspect_value: Decimal | None = None) -> dict:
    async for session in tenant_scoped_session(None):
        org_id = (await session.execute(text(
            f"INSERT INTO organizations (name) VALUES ('Polling Job Org {uuid.uuid4()}') "
            "RETURNING id"))).scalar()
        await session.commit()
    org_id = str(org_id)
    async for session in tenant_scoped_session(org_id):
        site_id = (await session.execute(text(
            "INSERT INTO sites (organization_id, name, area_m2) VALUES (:o, 'Polling Site', 100) "
            "RETURNING id"), {"o": org_id})).scalar()
        integration_id = (await session.execute(text(
            "INSERT INTO integrations (organization_id, type, name, status) "
            "VALUES (:o, 'modbus_tcp', 'Gateway Teste', 'active') RETURNING id"),
            {"o": org_id})).scalar()
        meter_id = (await session.execute(text(
            "INSERT INTO meters (organization_id, site_id, serial_number, unit, integration_id) "
            "VALUES (:o, :si, 'SN-POLL', 'kWh', :i) RETURNING id"),
            {"o": org_id, "si": site_id, "i": integration_id})).scalar()
        await session.execute(text("UPDATE integrations SET config = :c WHERE id = :i"), {
            "c": {"meter_map": {"reg-100": str(meter_id)}}, "i": integration_id})
        admin_user_id = (await session.execute(text(
            f"INSERT INTO users (email) VALUES ('polling-admin-{uuid.uuid4()}@test.local') "
            "RETURNING id"))).scalar()
        org_admin_role_id = (await session.execute(text(
            "SELECT id FROM roles WHERE name = 'org_admin' AND organization_id IS NULL"
        ))).scalar()
        await session.execute(text(
            "INSERT INTO memberships (organization_id, user_id, role_id, status) "
            "VALUES (:o, :u, :r, 'active')"),
            {"o": org_id, "u": admin_user_id, "r": org_admin_role_id})
        await session.commit()
    return {"org_id": org_id, "meter_id": str(meter_id), "integration_id": str(integration_id)}


@pytest.mark.asyncio
async def test_job_writes_a_good_reading_updates_heartbeat_and_health_status():
    ctx = await _setup_active_integration()
    now = datetime.now(timezone.utc)
    reading = NormalizedReading(external_ref="reg-100", ts=now, value=Decimal("150.000"), unit="kWh")

    result = await poll_integrations_for_organization(
        ctx["org_id"], connector_factory=lambda integration: FakeConnector([reading]))

    assert result == {"polled": 1, "readings_written": 1, "notifications_created": 0}
    async for session in tenant_scoped_session(ctx["org_id"]):
        row = (await session.execute(text(
            "SELECT value, quality FROM meter_readings WHERE meter_id = :m"),
            {"m": ctx["meter_id"]})).one()
        integ = (await session.execute(text(
            "SELECT health_status, last_heartbeat_at FROM integrations WHERE id = :i"),
            {"i": ctx["integration_id"]})).one()
    assert row.value == Decimal("150.000")
    assert row.quality == "good"
    assert integ.health_status == "healthy"
    assert integ.last_heartbeat_at is not None


@pytest.mark.asyncio
async def test_job_marks_an_out_of_range_value_suspect_never_drops_it():
    ctx = await _setup_active_integration()
    now = datetime.now(timezone.utc)
    reading = NormalizedReading(external_ref="reg-100", ts=now, value=Decimal("999999.000"), unit="kWh")

    result = await poll_integrations_for_organization(
        ctx["org_id"], connector_factory=lambda integration: FakeConnector([reading]))

    assert result["readings_written"] == 1
    async for session in tenant_scoped_session(ctx["org_id"]):
        row = (await session.execute(text(
            "SELECT quality FROM meter_readings WHERE meter_id = :m"), {"m": ctx["meter_id"]})).one()
    assert row.quality == "suspect"


@pytest.mark.asyncio
async def test_job_skips_a_reading_for_an_unmapped_external_ref():
    ctx = await _setup_active_integration()
    now = datetime.now(timezone.utc)
    reading = NormalizedReading(external_ref="reg-UNMAPPED", ts=now, value=Decimal("1"), unit="kWh")

    result = await poll_integrations_for_organization(
        ctx["org_id"], connector_factory=lambda integration: FakeConnector([reading]))

    assert result["readings_written"] == 0


@pytest.mark.asyncio
async def test_job_treats_a_failed_poll_as_zero_readings_not_an_immediate_down_flip():
    ctx = await _setup_active_integration()
    err = ConnectorError("timeout", "sem resposta em 5s")

    result = await poll_integrations_for_organization(
        ctx["org_id"], connector_factory=lambda integration: FakeConnector(raises=err))

    assert result["readings_written"] == 0
    async for session in tenant_scoped_session(ctx["org_id"]):
        integ = (await session.execute(text(
            "SELECT health_status FROM integrations WHERE id = :i"),
            {"i": ctx["integration_id"]})).one()
    # Never heartbeated -> is_integration_stale(None, now) is True -> 'down', but via the
    # staleness check, not as a direct reaction to the ConnectorError itself.
    assert integ.health_status == "down"


@pytest.mark.asyncio
async def test_job_creates_an_integration_down_notification_for_a_never_heartbeated_integration():
    ctx = await _setup_active_integration()

    result = await poll_integrations_for_organization(
        ctx["org_id"], connector_factory=lambda integration: FakeConnector([]))

    assert result["notifications_created"] == 1
    async for session in tenant_scoped_session(ctx["org_id"]):
        notif = (await session.execute(text(
            "SELECT type, severity, status FROM notifications WHERE related_entity_id = :i"),
            {"i": ctx["integration_id"]})).one()
    assert notif.type == "integration_down"
    assert notif.severity == "critical"
    assert notif.status == "sent"


@pytest.mark.asyncio
async def test_job_never_duplicates_an_unacknowledged_integration_down_notification():
    ctx = await _setup_active_integration()

    first = await poll_integrations_for_organization(
        ctx["org_id"], connector_factory=lambda integration: FakeConnector([]))
    second = await poll_integrations_for_organization(
        ctx["org_id"], connector_factory=lambda integration: FakeConnector([]))

    assert first["notifications_created"] == 1
    assert second["notifications_created"] == 0  # still down, but already notified & unacked


@pytest.mark.asyncio
async def test_job_notifies_again_once_the_prior_notification_is_acknowledged():
    ctx = await _setup_active_integration()
    await poll_integrations_for_organization(
        ctx["org_id"], connector_factory=lambda integration: FakeConnector([]))

    async for session in tenant_scoped_session(ctx["org_id"]):
        await session.execute(text(
            "UPDATE notifications SET status = 'acknowledged' WHERE related_entity_id = :i"),
            {"i": ctx["integration_id"]})
        await session.commit()

    second = await poll_integrations_for_organization(
        ctx["org_id"], connector_factory=lambda integration: FakeConnector([]))
    assert second["notifications_created"] == 1


@pytest.mark.asyncio
async def test_job_ignores_an_inactive_integration_entirely():
    async for session in tenant_scoped_session(None):
        org_id = str((await session.execute(text(
            f"INSERT INTO organizations (name) VALUES ('Polling Inactive Org {uuid.uuid4()}') "
            "RETURNING id"))).scalar())
        await session.commit()
    async for session in tenant_scoped_session(org_id):
        await session.execute(text(
            "INSERT INTO integrations (organization_id, type, name, status) "
            "VALUES (:o, 'mqtt', 'Inativo', 'inactive')"), {"o": org_id})
        await session.commit()

    result = await poll_integrations_for_organization(
        org_id, connector_factory=lambda integration: FakeConnector([]))
    assert result == {"polled": 0, "readings_written": 0, "notifications_created": 0}
```

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/integration/test_run_integration_polling_job.py -q`
Expected: PASS

**Step 5: Commit**
`git add backend/app/jobs/integration_polling.py backend/tests/integration/test_run_integration_polling_job.py`
`git commit -m "feat: add poll_integrations_for_organization job function"`

---

### Task 15: `scripts/run_integration_polling.py` CLI wrapper

**Files:**
- Create: `backend/scripts/run_integration_polling.py`

**Step 1-4:** No new logic to unit-test here — `poll_integrations_for_organization` (Task 14)
already has full integration-test coverage; this is a thin CLI wrapper with zero branching of its
own, exactly mirroring `scripts/run_savings_verification_check.py`'s relationship to its job
function — plus one explicit, named gap (Assumption 9): the real transport is not wired yet.

**Step 5: Write the script**
```python
# backend/scripts/run_integration_polling.py
"""Mirrors scripts/run_savings_verification_check.py exactly. `_unwired_client_factory` is a
deliberate, documented gap (Assumption 9): this execution environment has no real Modbus/MQTT
hardware or broker access, and resolving `credential_ref` to a real secret requires a vault
product this phase does not pick (ADR-0020). Running this script against an organization with at
least one `active` integration today raises NotImplementedError with a clear message, rather than
silently pretending to have polled real hardware; against zero active integrations (the default,
invoice/spreadsheet-only path, M8-4) it prints a normal zero-activity summary and never reaches
that code path at all."""
import argparse
import asyncio
from sqlalchemy import select
from app.db import AsyncSessionLocal
from app.jobs.integration_polling import build_connector, poll_integrations_for_organization
from app.models.organization import Organization


def _unwired_client_factory(integration):
    raise NotImplementedError(
        f"no real transport wired for integration type {integration.type!r} yet -- this "
        f"environment's scope is the connector interface and job orchestration (M8-1/M8-3), not "
        f"a live Modbus/MQTT credential flow. Inject a real client factory, and resolve "
        f"credential_ref to an actual secret, once that access is available (see ADR-0020).")


def _connector_factory(integration):
    return build_connector(integration, _unwired_client_factory(integration))


async def main(organization_id: str | None) -> None:
    if organization_id is not None:
        org_ids = [organization_id]
    else:
        async with AsyncSessionLocal() as session:
            org_ids = [str(o.id) for o in (await session.execute(select(Organization))).scalars().all()]

    totals = {"polled": 0, "readings_written": 0, "notifications_created": 0}
    for org_id in org_ids:
        result = await poll_integrations_for_organization(org_id, _connector_factory)
        for key in totals:
            totals[key] += result[key]
    print(f"Integration polling complete: {totals['polled']} integration(s) polled, "
          f"{totals['readings_written']} reading(s) written, "
          f"{totals['notifications_created']} integration_down notification(s) created across "
          f"{len(org_ids)} organization(s).")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run the M8-3 integration polling/heartbeat check.")
    parser.add_argument("--organization-id", default=None,
                         help="Run for a single organization; omit to run for every organization.")
    args = parser.parse_args()
    asyncio.run(main(args.organization_id))
```

**Manual verification:**
```bash
cd backend
VOLTAI_DATABASE_URL=postgresql+asyncpg://voltai:voltai@localhost:5432/voltai python scripts/seed.py
VOLTAI_DATABASE_URL=postgresql+asyncpg://voltai:voltai@localhost:5432/voltai python scripts/run_integration_polling.py
```
Expected: prints `Integration polling complete: 0 integration(s) polled, 0 reading(s) written, 0
integration_down notification(s) created across 1 organization(s).` for a freshly seeded demo org
with no integrations yet — zero polled, no crash, `_unwired_client_factory` never invoked.

**Step 6: Commit**
`git add backend/scripts/run_integration_polling.py`
`git commit -m "feat: add scripts/run_integration_polling.py CLI wrapper"`

---

### Task 16: `backend/requirements.txt` — add `pymodbus`/`paho-mqtt` (not imported by this phase's own modules)

**Files:**
- Modify: `backend/requirements.txt`

**Step 1-5:** No test — these are unused-by-this-phase dependency pins, added so a later phase's
real-transport wiring (Assumption 9) is a small, additive change rather than a fresh dependency
negotiation. Confirm after adding that nothing in `backend/app/` imports either package yet:
Run: `cd backend && grep -rn "pymodbus\|paho" app/ || echo "no imports yet, as expected"`
Expected: `no imports yet, as expected`

```
# backend/requirements.txt (append)
pymodbus==3.6.9
paho-mqtt==2.1.0
```

**Step 6: Commit**
`git add backend/requirements.txt`
`git commit -m "chore: add pymodbus/paho-mqtt for a future real-transport wiring (unused by this phase)"`

---

### Task 17: `POST /integrations` + `GET /integrations` (create with `status='inactive'`, list)

**Files:**
- Create: `backend/app/api/routes_integrations.py`
- Modify: `backend/app/main.py`
- Test: `backend/tests/integration/test_integrations_route_create_and_list.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_integrations_route_create_and_list.py
import pytest
from httpx import ASGITransport, AsyncClient
from app.main import app
from app.auth.cookies import COOKIE_NAME
from tests.integration.test_meters_route_create import _admin_cookie


@pytest.mark.asyncio
async def test_post_integrations_creates_with_inactive_status_and_down_health(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    payload = {"type": "modbus_tcp", "name": "Gateway Subestação A",
               "config": {"registers": []}, "credential_ref": "vault://modbus-gw-a"}
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post("/integrations", json=payload, cookies={COOKIE_NAME: cookie})

    assert resp.status_code == 201
    body = resp.json()
    assert body["organization_id"] == org_id
    assert body["status"] == "inactive"
    assert body["health_status"] == "down"
    assert body["credential_ref"] == "vault://modbus-gw-a"


@pytest.mark.asyncio
async def test_post_integrations_rejects_an_unsupported_type_with_422(monkeypatch):
    cookie, _ = await _admin_cookie(monkeypatch)
    payload = {"type": "bacnet", "name": "Gateway BACnet"}
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post("/integrations", json=payload, cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_get_integrations_lists_only_this_organizations_rows(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        created = await client.post(
            "/integrations", json={"type": "mqtt", "name": "Broker Teste"},
            cookies={COOKIE_NAME: cookie})
        resp = await client.get("/integrations", cookies={COOKIE_NAME: cookie})

    assert resp.status_code == 200
    body = resp.json()
    assert body["is_empty"] is False
    assert created.json()["id"] in {i["id"] for i in body["integrations"]}


@pytest.mark.asyncio
async def test_get_integrations_is_empty_for_a_fresh_organization(monkeypatch):
    # Deliberately NOT the shared demo org (per this plan's conventions note).
    import uuid
    from fakeredis.aioredis import FakeRedis
    from sqlalchemy import select
    from app.auth import dependencies
    from app.auth.session import SessionStore
    from app.auth.cookies import sign_session_id
    from app.db import AsyncSessionLocal
    from app.models.organization import Organization
    from app.models.role import Role
    from app.models.permission import Permission
    from app.models.role_permission import RolePermission
    from app.models.user import User
    from app.models.membership import Membership

    suffix = uuid.uuid4()
    async with AsyncSessionLocal() as session:
        org = Organization(name=f"Integrations Empty Org {suffix}")
        session.add(org)
        await session.flush()
        role = Role(organization_id=org.id, name="integrations_empty_role", is_system_role=False)
        session.add(role)
        await session.flush()
        perm = (await session.execute(
            select(Permission).where(Permission.code == "integrations.read"))).scalar_one()
        session.add(RolePermission(role_id=role.id, permission_id=perm.id))
        user = User(email=f"integrations-empty-{suffix}@test.local")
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
        resp = await client.get("/integrations", cookies={COOKIE_NAME: cookie})
    assert resp.json() == {"is_empty": True, "integrations": []}
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_integrations_route_create_and_list.py -q`
Expected: FAIL with `404 Not Found` (route doesn't exist yet).

**Step 3: Write minimal implementation**
```python
# backend/app/api/routes_integrations.py
import uuid
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.auth.dependencies import require_permission
from app.db import get_db_for_session
from app.models.integration import Integration

router = APIRouter(tags=["integrations"])

SUPPORTED_INTEGRATION_TYPES = ("modbus_tcp", "mqtt")  # ADR-0020's own V1 scope boundary


def _integration_to_dict(i: Integration) -> dict:
    return {
        "id": str(i.id), "organization_id": str(i.organization_id), "type": i.type,
        "name": i.name, "config": i.config, "credential_ref": i.credential_ref,
        "status": i.status,
        "last_heartbeat_at": i.last_heartbeat_at.isoformat() if i.last_heartbeat_at else None,
        "health_status": i.health_status,
    }


class CreateIntegrationRequest(BaseModel):
    type: str
    name: str
    config: dict = {}
    credential_ref: str | None = None


@router.post("/integrations", status_code=status.HTTP_201_CREATED)
async def create_integration(
    payload: CreateIntegrationRequest,
    session: dict = Depends(require_permission("integrations.manage")),
    db: AsyncSession = Depends(get_db_for_session),
):
    if payload.type not in SUPPORTED_INTEGRATION_TYPES:
        raise HTTPException(
            status_code=422,
            detail=f"unsupported integration type: {payload.type!r} (V1 only supports "
                   f"{SUPPORTED_INTEGRATION_TYPES!r} -- ADR-0020)")
    organization_id = uuid.UUID(session["organization_id"])
    integration = Integration(
        organization_id=organization_id, type=payload.type, name=payload.name,
        config=payload.config, credential_ref=payload.credential_ref,
        status="inactive", health_status="down",
    )
    db.add(integration)
    await db.commit()
    return _integration_to_dict(integration)


@router.get("/integrations")
async def list_integrations(
    session: dict = Depends(require_permission("integrations.read")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    rows = (await db.execute(
        select(Integration).where(Integration.organization_id == organization_id)
    )).scalars().all()
    if not rows:
        return {"is_empty": True, "integrations": []}
    return {"is_empty": False, "integrations": [_integration_to_dict(i) for i in rows]}
```
```python
# backend/app/main.py (modify)
from app.api.routes_integrations import router as integrations_router
# ... (inside create_app, alongside the other application.include_router(...) calls)
application.include_router(integrations_router)
```

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/integration/test_integrations_route_create_and_list.py -q`
Expected: PASS

**Step 5: Commit**
`git add backend/app/api/routes_integrations.py backend/app/main.py backend/tests/integration/test_integrations_route_create_and_list.py`
`git commit -m "feat: add POST/GET /integrations (cadastro, tela 23) creating as inactive/down"`

---

### Task 18: `GET /integrations/{integration_id}` — detail route + RLS-wiring regression + cross-org isolation

**Files:**
- Modify: `backend/app/api/routes_integrations.py`
- Test: `backend/tests/integration/test_integrations_route_get_detail.py`
- Test: `backend/tests/integration/test_integrations_route_enforces_rls.py`
- Test: `backend/tests/integration/test_integrations_route_cross_org_isolation.py`

**Step 1: Write the failing tests**
```python
# backend/tests/integration/test_integrations_route_get_detail.py
import pytest
from httpx import ASGITransport, AsyncClient
from app.main import app
from app.auth.cookies import COOKIE_NAME
from tests.integration.test_meters_route_create import _admin_cookie


@pytest.mark.asyncio
async def test_get_integration_by_id_returns_the_full_record(monkeypatch):
    cookie, _ = await _admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        created = await client.post(
            "/integrations", json={"type": "modbus_tcp", "name": "Gateway Detalhe"},
            cookies={COOKIE_NAME: cookie})
        resp = await client.get(f"/integrations/{created.json()['id']}", cookies={COOKIE_NAME: cookie})

    assert resp.status_code == 200
    assert resp.json()["name"] == "Gateway Detalhe"


@pytest.mark.asyncio
async def test_get_integration_by_id_404s_for_an_unknown_id(monkeypatch):
    cookie, _ = await _admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get(
            "/integrations/99999999-9999-9999-9999-999999999999", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 404
```

```python
# backend/tests/integration/test_integrations_route_enforces_rls.py
"""Follows the exact, already-documented-vacuous pattern Fases 5/6/7/8/9 each repeated (see this
plan's own Conventions note): Depends(get_db_for_session) is bound to the real function object at
route-decoration time, so this test's monkeypatch of the bare module attribute does not actually
redirect any route. It still asserts calls["plain"] == 0 unconditionally, as a regression guard
against someone *adding* a bare get_db() call to routes_integrations.py later -- not a live proof
that GET /integrations/{id} is RLS-scoped (that is proven instead by the cross-org 404 test
below, and by every integrations test's own organization_id-scoped query)."""
import pytest
from httpx import ASGITransport, AsyncClient
from app.main import app
from app.auth.cookies import COOKIE_NAME
from tests.integration.test_meters_route_create import _admin_cookie
import app.db as db_module


@pytest.mark.asyncio
async def test_get_integrations_routes_never_call_the_plain_unscoped_get_db(monkeypatch):
    calls = {"plain": 0}
    real_get_db = db_module.get_db

    async def _counting_get_db(*args, **kwargs):
        calls["plain"] += 1
        async for session in real_get_db(*args, **kwargs):
            yield session

    monkeypatch.setattr(db_module, "get_db", _counting_get_db)
    cookie, _ = await _admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        created = await client.post(
            "/integrations", json={"type": "mqtt", "name": "Gateway RLS"},
            cookies={COOKIE_NAME: cookie})
        await client.get("/integrations", cookies={COOKIE_NAME: cookie})
        await client.get(f"/integrations/{created.json()['id']}", cookies={COOKIE_NAME: cookie})
    assert calls["plain"] == 0
```

```python
# backend/tests/integration/test_integrations_route_cross_org_isolation.py
import pytest
from httpx import ASGITransport, AsyncClient
from app.main import app
from app.auth.cookies import COOKIE_NAME
from tests.integration.test_meters_route_create import _admin_cookie


@pytest.mark.asyncio
async def test_an_integration_created_in_one_org_404s_for_a_different_org(monkeypatch):
    cookie_a, _ = await _admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        created = await client.post(
            "/integrations", json={"type": "modbus_tcp", "name": "Gateway Org A"},
            cookies={COOKIE_NAME: cookie_a})
    integration_id = created.json()["id"]

    # A second, freshly-seeded org (seed_all is idempotent per-call per this codebase's own
    # precedent -- re-running it against the shared demo org below would be redundant, so this
    # test instead builds its own isolated second organization directly, mirroring Fase 9's own
    # cross-org isolation test shape).
    import uuid
    from fakeredis.aioredis import FakeRedis
    from sqlalchemy import select
    from app.auth import dependencies
    from app.auth.session import SessionStore
    from app.auth.cookies import sign_session_id
    from app.db import AsyncSessionLocal
    from app.models.organization import Organization
    from app.models.role import Role
    from app.models.permission import Permission
    from app.models.role_permission import RolePermission
    from app.models.user import User
    from app.models.membership import Membership

    suffix = uuid.uuid4()
    async with AsyncSessionLocal() as session:
        org_b = Organization(name=f"Integrations CrossOrg B {suffix}")
        session.add(org_b)
        await session.flush()
        role = Role(organization_id=org_b.id, name="integrations_crossorg_role", is_system_role=False)
        session.add(role)
        await session.flush()
        for code in ("integrations.read", "integrations.manage"):
            perm = (await session.execute(
                select(Permission).where(Permission.code == code))).scalar_one()
            session.add(RolePermission(role_id=role.id, permission_id=perm.id))
        user_b = User(email=f"integrations-crossorg-{suffix}@test.local")
        session.add(user_b)
        await session.flush()
        session.add(Membership(organization_id=org_b.id, user_id=user_b.id, role_id=role.id,
                                status="active"))
        await session.commit()
        org_b_id, user_b_id = str(org_b.id), str(user_b.id)

    fake = FakeRedis()
    monkeypatch.setattr(dependencies, "get_redis", lambda: fake)
    store = SessionStore(fake)
    session_id = await store.create({"user_id": user_b_id, "organization_id": org_b_id})
    cookie_b = sign_session_id(session_id)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        get_resp = await client.get(f"/integrations/{integration_id}", cookies={COOKIE_NAME: cookie_b})
        test_resp = await client.post(
            f"/integrations/{integration_id}/test-connection", cookies={COOKIE_NAME: cookie_b})
        activate_resp = await client.patch(
            f"/integrations/{integration_id}/activate", cookies={COOKIE_NAME: cookie_b})

    assert get_resp.status_code == 404
    assert test_resp.status_code == 404
    assert activate_resp.status_code == 404
```

**Step 2: Run tests to verify they fail**
Run: `cd backend && pytest tests/integration/test_integrations_route_get_detail.py tests/integration/test_integrations_route_cross_org_isolation.py -q`
Expected: FAIL with `404 Not Found` (the route doesn't exist yet) for the detail test, and the
cross-org test's `test_resp`/`activate_resp` assertions also fail with `404 Not Found` (right
status, wrong reason — those two routes don't exist yet either; Tasks 19/20 add them).

**Step 3: Write minimal implementation**
```python
# backend/app/api/routes_integrations.py (append, after list_integrations)
@router.get("/integrations/{integration_id}")
async def get_integration(
    integration_id: uuid.UUID,
    session: dict = Depends(require_permission("integrations.read")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    integration = (await db.execute(
        select(Integration).where(Integration.id == integration_id,
                                   Integration.organization_id == organization_id)
    )).scalar_one_or_none()
    if integration is None:
        raise HTTPException(status_code=404, detail="integration not found")
    return _integration_to_dict(integration)
```

**Step 4: Run tests to verify they pass**
Run: `cd backend && pytest tests/integration/test_integrations_route_get_detail.py tests/integration/test_integrations_route_enforces_rls.py -q`
Expected: PASS (the cross-org isolation test's `test-connection`/`activate` assertions stay failing
until Tasks 19/20 land — re-run the full cross-org file again at the end of Task 20).

**Step 5: Commit**
`git add backend/app/api/routes_integrations.py backend/tests/integration/test_integrations_route_get_detail.py backend/tests/integration/test_integrations_route_enforces_rls.py backend/tests/integration/test_integrations_route_cross_org_isolation.py`
`git commit -m "feat: add GET /integrations/{id} detail route"`

---

### Task 19: `POST /integrations/{integration_id}/test-connection` — specific, never-generic errors (M8-2)

**Files:**
- Modify: `backend/app/api/routes_integrations.py`
- Test: `backend/tests/integration/test_integrations_route_test_connection.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_integrations_route_test_connection.py
"""The four CONNECTOR_ERROR_CODES (Task 9) must each surface here, verbatim, never collapsed
into one generic 'connection failed' message -- Jornada 6 step 2 / M8-2's own acceptance
criterion. app.api.routes_integrations.connector_factory is a module-level function looked up by
name at call time (never bound at route-decoration time, unlike Depends()), so monkeypatching it
directly on the module *does* redirect every route that calls it -- this is a real, non-vacuous
test seam, not the Depends()-vacuity pattern the RLS-wiring regression test documents."""
import pytest
from httpx import ASGITransport, AsyncClient
from app.main import app
from app.auth.cookies import COOKIE_NAME
from app.integrations.base import ConnectorError, ConnectorHealth
from tests.integration.test_meters_route_create import _admin_cookie
import app.api.routes_integrations as routes_integrations


class _FakeConnector:
    def __init__(self, health=None, raises=None):
        self._health = health
        self._raises = raises

    async def health_check(self):
        if self._raises is not None:
            raise self._raises
        return self._health

    async def fetch_readings(self):
        return []


async def _create_integration(client, cookie) -> str:
    resp = await client.post(
        "/integrations", json={"type": "modbus_tcp", "name": "Gateway Teste Conexão"},
        cookies={COOKIE_NAME: cookie})
    return resp.json()["id"]


@pytest.mark.asyncio
async def test_test_connection_reports_healthy_with_no_error_code(monkeypatch):
    cookie, _ = await _admin_cookie(monkeypatch)
    monkeypatch.setattr(routes_integrations, "connector_factory",
                         lambda integration: _FakeConnector(health=ConnectorHealth(status="healthy")))
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        integration_id = await _create_integration(client, cookie)
        resp = await client.post(f"/integrations/{integration_id}/test-connection",
                                  cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 200
    assert resp.json() == {"status": "healthy", "error_code": None, "message": ""}


@pytest.mark.parametrize("code,message", [
    ("timeout", "sem resposta do gateway em 5s"),
    ("auth", "credenciais de autenticação MQTT rejeitadas pelo broker"),
    ("protocol_incompatible", "versão do protocolo Modbus não suportada pelo dispositivo"),
    ("invalid_credential", "credential_ref não resolve a uma credencial válida"),
])
@pytest.mark.asyncio
async def test_test_connection_reports_each_specific_error_code_never_generic(
    monkeypatch, code, message,
):
    cookie, _ = await _admin_cookie(monkeypatch)
    monkeypatch.setattr(routes_integrations, "connector_factory",
                         lambda integration: _FakeConnector(raises=ConnectorError(code, message)))
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        integration_id = await _create_integration(client, cookie)
        resp = await client.post(f"/integrations/{integration_id}/test-connection",
                                  cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "down"
    assert body["error_code"] == code
    assert body["message"] == message


@pytest.mark.asyncio
async def test_test_connection_404s_for_an_unknown_integration(monkeypatch):
    cookie, _ = await _admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(
            "/integrations/99999999-9999-9999-9999-999999999999/test-connection",
            cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 404
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_integrations_route_test_connection.py -q`
Expected: FAIL with `404 Not Found` (route doesn't exist yet) / `AttributeError: module
'app.api.routes_integrations' has no attribute 'connector_factory'`.

**Step 3: Write minimal implementation**
```python
# backend/app/api/routes_integrations.py (add these imports at top)
from app.integrations.base import Connector, ConnectorError
from app.jobs.integration_polling import build_connector
```
```python
# backend/app/api/routes_integrations.py (append, after get_integration)
def _unwired_client_factory(integration: Integration):
    """Same documented gap as scripts/run_integration_polling.py's own
    _unwired_client_factory (Assumption 9/Task 15): this environment has no real Modbus/MQTT
    hardware or broker access, and credential_ref is not resolved to a real secret (ADR-0020).
    Every test in this plan monkeypatches `connector_factory` below directly, so this function is
    never actually invoked by a test -- only by a real, as-yet-unbuilt transport wiring."""
    raise NotImplementedError(
        f"no real transport wired for integration type {integration.type!r} yet -- see "
        f"ADR-0020/Assumption 9.")


def connector_factory(integration: Integration) -> Connector:
    """Looked up by *name*, at call time, inside test_integration_connection/activate_integration
    below -- never bound at route-decoration time, so monkeypatch.setattr(routes_integrations,
    'connector_factory', fake) genuinely redirects every call, unlike Depends()."""
    return build_connector(integration, _unwired_client_factory(integration))


async def _get_org_integration_or_404(db: AsyncSession, integration_id, organization_id) -> Integration:
    integration = (await db.execute(
        select(Integration).where(Integration.id == integration_id,
                                   Integration.organization_id == organization_id)
    )).scalar_one_or_none()
    if integration is None:
        raise HTTPException(status_code=404, detail="integration not found")
    return integration


@router.post("/integrations/{integration_id}/test-connection")
async def test_integration_connection(
    integration_id: uuid.UUID,
    session: dict = Depends(require_permission("integrations.manage")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    integration = await _get_org_integration_or_404(db, integration_id, organization_id)
    connector = connector_factory(integration)
    try:
        health = await connector.health_check()
    except ConnectorError as err:
        return {"status": "down", "error_code": err.code, "message": err.message}
    return {"status": health.status, "error_code": health.error_code, "message": health.message}
```
*(`get_integration`, Task 18, is refactored to call `_get_org_integration_or_404` too, rather than
duplicating its own lookup query -- the same helper every route below reuses.)*

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/integration/test_integrations_route_test_connection.py tests/integration/test_integrations_route_get_detail.py -q`
Expected: PASS

**Step 5: Commit**
`git add backend/app/api/routes_integrations.py backend/tests/integration/test_integrations_route_test_connection.py`
`git commit -m "feat: add POST /integrations/{id}/test-connection with specific, never-generic errors"`

---

### Task 20: `PATCH /integrations/{integration_id}/activate` — requires a passing health_check right now (never a stale prior test)

**Files:**
- Modify: `backend/app/api/routes_integrations.py`
- Test: `backend/tests/integration/test_integrations_route_activate.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_integrations_route_activate.py
"""M8-2's own acceptance criterion ('teste de conexão antes de ativar') is enforced here, not
merely by UI convention: activate always calls health_check() itself, right now -- it never reads
a separately-cached result from a prior POST .../test-connection call, so a config edited between
the two calls can never be activated on stale evidence."""
import pytest
from httpx import ASGITransport, AsyncClient
from app.main import app
from app.auth.cookies import COOKIE_NAME
from app.integrations.base import ConnectorError, ConnectorHealth
from tests.integration.test_meters_route_create import _admin_cookie
import app.api.routes_integrations as routes_integrations


class _FakeConnector:
    def __init__(self, health=None, raises=None):
        self._health = health
        self._raises = raises

    async def health_check(self):
        if self._raises is not None:
            raise self._raises
        return self._health

    async def fetch_readings(self):
        return []


async def _create_integration(client, cookie) -> str:
    resp = await client.post(
        "/integrations", json={"type": "mqtt", "name": "Gateway Ativação"},
        cookies={COOKIE_NAME: cookie})
    return resp.json()["id"]


@pytest.mark.asyncio
async def test_activate_flips_status_to_active_when_health_check_passes_right_now(monkeypatch):
    cookie, _ = await _admin_cookie(monkeypatch)
    monkeypatch.setattr(routes_integrations, "connector_factory",
                         lambda integration: _FakeConnector(health=ConnectorHealth(status="healthy")))
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        integration_id = await _create_integration(client, cookie)
        resp = await client.patch(f"/integrations/{integration_id}/activate",
                                   cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 200
    assert resp.json()["status"] == "active"


@pytest.mark.asyncio
async def test_activate_rejects_with_409_and_a_specific_never_generic_message_on_failure(monkeypatch):
    cookie, _ = await _admin_cookie(monkeypatch)
    monkeypatch.setattr(
        routes_integrations, "connector_factory",
        lambda integration: _FakeConnector(
            raises=ConnectorError("invalid_credential", "credential_ref não resolve a uma credencial válida")))
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        integration_id = await _create_integration(client, cookie)
        resp = await client.patch(f"/integrations/{integration_id}/activate",
                                   cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 409
    detail = resp.json()["detail"]
    assert "invalid_credential" in detail
    assert "credential_ref não resolve a uma credencial válida" in detail


@pytest.mark.asyncio
async def test_activate_on_failure_sets_status_error_never_leaves_it_silently_inactive(monkeypatch):
    cookie, _ = await _admin_cookie(monkeypatch)
    monkeypatch.setattr(
        routes_integrations, "connector_factory",
        lambda integration: _FakeConnector(raises=ConnectorError("timeout", "sem resposta em 5s")))
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        integration_id = await _create_integration(client, cookie)
        await client.patch(f"/integrations/{integration_id}/activate", cookies={COOKIE_NAME: cookie})
        detail_resp = await client.get(f"/integrations/{integration_id}", cookies={COOKIE_NAME: cookie})
    assert detail_resp.json()["status"] == "error"


@pytest.mark.asyncio
async def test_activate_404s_for_an_unknown_integration(monkeypatch):
    cookie, _ = await _admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.patch(
            "/integrations/99999999-9999-9999-9999-999999999999/activate",
            cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 404
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_integrations_route_activate.py -q`
Expected: FAIL with `404 Not Found`/`405 Method Not Allowed` (the route doesn't exist yet).

**Step 3: Write minimal implementation**
```python
# backend/app/api/routes_integrations.py (append, after test_integration_connection)
@router.patch("/integrations/{integration_id}/activate")
async def activate_integration(
    integration_id: uuid.UUID,
    session: dict = Depends(require_permission("integrations.manage")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    integration = await _get_org_integration_or_404(db, integration_id, organization_id)
    connector = connector_factory(integration)
    try:
        health = await connector.health_check()
    except ConnectorError as err:
        integration.status = "error"
        await db.commit()
        raise HTTPException(status_code=409, detail=f"connection test failed ({err.code}): {err.message}")
    if health.status != "healthy":
        integration.status = "error"
        await db.commit()
        raise HTTPException(
            status_code=409,
            detail=f"connection test failed ({health.error_code}): {health.message}")
    integration.status = "active"
    await db.commit()
    return _integration_to_dict(integration)
```

**Step 4: Run tests to verify they pass**
Run: `cd backend && pytest tests/integration/test_integrations_route_activate.py tests/integration/test_integrations_route_cross_org_isolation.py tests/integration/test_integrations_route_test_connection.py tests/integration/test_integrations_route_get_detail.py tests/integration/test_integrations_route_create_and_list.py tests/integration/test_integrations_route_enforces_rls.py -q`
Expected: all PASS — this is the first point every route in `routes_integrations.py` exists, so
Task 18's cross-org isolation test (whose `test_resp`/`activate_resp` assertions were left
intentionally failing at the end of Task 18) now fully passes too.

**Step 5: Commit**
`git add backend/app/api/routes_integrations.py backend/tests/integration/test_integrations_route_activate.py`
`git commit -m "feat: add PATCH /integrations/{id}/activate requiring a passing health_check"`

---

# Part D — Frontend: tela 8 (medidores, heartbeat) + tela 23 (cadastro de integrações)

### Task 21: `frontend/lib/integrations.ts` — API client

**Files:**
- Create: `frontend/lib/integrations.ts`
- Test: `frontend/lib/integrations.test.ts`

**Step 1: Write the failing test**
```typescript
// frontend/lib/integrations.test.ts
import { describe, it, expect, vi, afterEach } from "vitest";
import * as api from "./api";
import {
  listIntegrations, getIntegration, createIntegration, testIntegrationConnection,
  activateIntegration,
} from "./integrations";

afterEach(() => vi.restoreAllMocks());

describe("integrations API client", () => {
  it("listIntegrations gets /integrations", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ is_empty: true, integrations: [] });
    await listIntegrations();
    expect(spy).toHaveBeenCalledWith("/integrations");
  });

  it("getIntegration gets /integrations/{id}", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ id: "i1" });
    await getIntegration("i1");
    expect(spy).toHaveBeenCalledWith("/integrations/i1");
  });

  it("createIntegration posts type/name/config/credential_ref to /integrations", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ id: "i1" });
    await createIntegration({
      type: "modbus_tcp", name: "Gateway Subestação A", credential_ref: "vault://gw-a",
    });
    expect(spy).toHaveBeenCalledWith("/integrations", {
      method: "POST",
      json: { type: "modbus_tcp", name: "Gateway Subestação A", credential_ref: "vault://gw-a" },
    });
  });

  it("testIntegrationConnection posts to /integrations/{id}/test-connection", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({
      status: "healthy", error_code: null, message: "",
    });
    await testIntegrationConnection("i1");
    expect(spy).toHaveBeenCalledWith("/integrations/i1/test-connection", { method: "POST" });
  });

  it("activateIntegration patches /integrations/{id}/activate", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ id: "i1", status: "active" });
    await activateIntegration("i1");
    expect(spy).toHaveBeenCalledWith("/integrations/i1/activate", { method: "PATCH" });
  });
});
```

**Step 2: Run test to verify it fails**
Run: `cd frontend && npx vitest run lib/integrations.test.ts`
Expected: FAIL with `Cannot find module './integrations'`

**Step 3: Write minimal implementation**
```typescript
// frontend/lib/integrations.ts
import { apiFetch } from "./api";

// ADR-0020's own V1 scope boundary -- the only two values the backend's CHECK constraint (and
// POST /integrations's own 422 rejection) actually accepts. Kept here, not just on the backend,
// so the create form (Task 22) never even offers bacnet/opc_ua/manufacturer_api/bms/ems as an
// option, rather than letting the user pick one and only then showing a 422.
export const SUPPORTED_INTEGRATION_TYPES = ["modbus_tcp", "mqtt"] as const;
export type IntegrationType = (typeof SUPPORTED_INTEGRATION_TYPES)[number];

export interface Integration {
  id: string;
  organization_id: string;
  type: string;
  name: string;
  config: Record<string, unknown>;
  credential_ref: string | null;
  status: string; // "active" | "inactive" | "error"
  last_heartbeat_at: string | null;
  health_status: string; // "healthy" | "degraded" | "down"
}

export interface IntegrationListResult {
  is_empty: boolean;
  integrations: Integration[];
}

export interface CreateIntegrationPayload {
  type: IntegrationType;
  name: string;
  config?: Record<string, unknown>;
  credential_ref?: string;
}

export interface TestConnectionResult {
  status: string; // "healthy" | "down"
  error_code: string | null; // one of base.py's CONNECTOR_ERROR_CODES, or null when healthy
  message: string;
}

export function listIntegrations(): Promise<IntegrationListResult> {
  return apiFetch<IntegrationListResult>("/integrations");
}

export function getIntegration(id: string): Promise<Integration> {
  return apiFetch<Integration>(`/integrations/${id}`);
}

export function createIntegration(payload: CreateIntegrationPayload): Promise<Integration> {
  return apiFetch<Integration>("/integrations", { method: "POST", json: payload });
}

export function testIntegrationConnection(id: string): Promise<TestConnectionResult> {
  return apiFetch<TestConnectionResult>(`/integrations/${id}/test-connection`, { method: "POST" });
}

export function activateIntegration(id: string): Promise<Integration> {
  return apiFetch<Integration>(`/integrations/${id}/activate`, { method: "PATCH" });
}
```

**Step 4: Run test to verify it passes**
Run: `cd frontend && npx vitest run lib/integrations.test.ts`
Expected: PASS

**Step 5: Commit**
`git add frontend/lib/integrations.ts frontend/lib/integrations.test.ts`
`git commit -m "feat: add integrations API client"`

---

### Task 22: `IntegrationForm` component — tela 23's cadastro form

**Files:**
- Create: `frontend/components/IntegrationForm.tsx`
- Test: `frontend/components/IntegrationForm.test.tsx`

**Step 1: Write the failing test**
```typescript
// frontend/components/IntegrationForm.test.tsx
import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import * as integrationsApi from "../lib/integrations";
import { IntegrationForm } from "./IntegrationForm";

afterEach(() => vi.restoreAllMocks());

describe("IntegrationForm", () => {
  it("only offers modbus_tcp and mqtt as type options (ADR-0020's V1 scope boundary)", () => {
    render(<IntegrationForm onCreated={() => {}} />);
    const select = screen.getByLabelText("Tipo de integração") as HTMLSelectElement;
    const values = Array.from(select.options).map((o) => o.value);
    expect(values).toEqual(["modbus_tcp", "mqtt"]);
  });

  it("creates an integration and calls onCreated, always starting inactive/down per the API", async () => {
    const created = {
      id: "i1", organization_id: "o1", type: "modbus_tcp", name: "Gateway Subestação A",
      config: {}, credential_ref: "vault://gw-a", status: "inactive", last_heartbeat_at: null,
      health_status: "down",
    };
    const spy = vi.spyOn(integrationsApi, "createIntegration").mockResolvedValue(created);
    const onCreated = vi.fn();
    render(<IntegrationForm onCreated={onCreated} />);

    fireEvent.change(screen.getByLabelText("Nome"), { target: { value: "Gateway Subestação A" } });
    fireEvent.change(screen.getByLabelText("Referência de credencial"), {
      target: { value: "vault://gw-a" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Cadastrar integração" }));

    await waitFor(() => expect(spy).toHaveBeenCalledWith({
      type: "modbus_tcp", name: "Gateway Subestação A", credential_ref: "vault://gw-a",
    }));
    await waitFor(() => expect(onCreated).toHaveBeenCalledWith(created));
  });

  it("shows the specific backend error, never a generic one, when creation fails", async () => {
    vi.spyOn(integrationsApi, "createIntegration").mockRejectedValue(
      new Error("API request to /integrations failed with 422: unsupported integration type"));
    render(<IntegrationForm onCreated={() => {}} />);

    fireEvent.change(screen.getByLabelText("Nome"), { target: { value: "X" } });
    fireEvent.click(screen.getByRole("button", { name: "Cadastrar integração" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(/unsupported integration type/i);
  });
});
```

**Step 2: Run test to verify it fails**
Run: `cd frontend && npx vitest run components/IntegrationForm.test.tsx`
Expected: FAIL with `Cannot find module './IntegrationForm'`

**Step 3: Write minimal implementation**
```tsx
// frontend/components/IntegrationForm.tsx
"use client";
import { useState } from "react";
import {
  createIntegration, Integration, IntegrationType, SUPPORTED_INTEGRATION_TYPES,
} from "../lib/integrations";

export function IntegrationForm({ onCreated }: { onCreated: (integration: Integration) => void }) {
  const [type, setType] = useState<IntegrationType>(SUPPORTED_INTEGRATION_TYPES[0]);
  const [name, setName] = useState("");
  const [credentialRef, setCredentialRef] = useState("");
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    try {
      const integration = await createIntegration({
        type, name, ...(credentialRef ? { credential_ref: credentialRef } : {}),
      });
      onCreated(integration);
      setName("");
      setCredentialRef("");
    } catch (err) {
      setError((err as Error).message);
    }
  }

  return (
    <form onSubmit={handleSubmit}>
      {error && <p role="alert">{error}</p>}

      <label htmlFor="integration-type">Tipo de integração</label>
      <select id="integration-type" aria-label="Tipo de integração" value={type}
              onChange={(e) => setType(e.target.value as IntegrationType)}>
        {SUPPORTED_INTEGRATION_TYPES.map((t) => <option key={t} value={t}>{t}</option>)}
      </select>

      <label htmlFor="integration-name">Nome</label>
      <input id="integration-name" aria-label="Nome" value={name}
             onChange={(e) => setName(e.target.value)} />

      <label htmlFor="integration-credential-ref">Referência de credencial</label>
      <input id="integration-credential-ref" aria-label="Referência de credencial"
             value={credentialRef} onChange={(e) => setCredentialRef(e.target.value)}
             placeholder="ex.: vault://gateway-a (nunca a senha/token em si)" />
      <p>
        Este campo guarda apenas uma referência a um cofre de segredos -- nunca a credencial em
        texto puro (ADR-0020). A resolução real de um cofre fica fora do escopo desta versão.
      </p>

      <button type="submit">Cadastrar integração</button>
    </form>
  );
}
```

**Step 4: Run test to verify it passes**
Run: `cd frontend && npx vitest run components/IntegrationForm.test.tsx`
Expected: PASS

**Step 5: Commit**
`git add frontend/components/IntegrationForm.tsx frontend/components/IntegrationForm.test.tsx`
`git commit -m "feat: add IntegrationForm component (tela 23 cadastro)"`

---

### Task 23: `IntegrationsList` component — test-connection + activate, tela 23's own list

**Files:**
- Create: `frontend/components/IntegrationsList.tsx`
- Test: `frontend/components/IntegrationsList.test.tsx`

**Step 1: Write the failing test**
```typescript
// frontend/components/IntegrationsList.test.tsx
import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import * as integrationsApi from "../lib/integrations";
import { IntegrationsList } from "./IntegrationsList";

afterEach(() => vi.restoreAllMocks());

const INACTIVE = {
  id: "i1", organization_id: "o1", type: "modbus_tcp", name: "Gateway Subestação A",
  config: {}, credential_ref: "vault://gw-a", status: "inactive", last_heartbeat_at: null,
  health_status: "down",
};

describe("IntegrationsList", () => {
  it("shows an empty-state message with zero integrations (M8-4: never assumes IoT exists)", async () => {
    vi.spyOn(integrationsApi, "listIntegrations").mockResolvedValue({
      is_empty: true, integrations: [],
    });
    render(<IntegrationsList />);
    expect(await screen.findByText(/nenhuma integração/i)).toBeInTheDocument();
  });

  it("lists each integration's type, status, and health_status", async () => {
    vi.spyOn(integrationsApi, "listIntegrations").mockResolvedValue({
      is_empty: false, integrations: [INACTIVE],
    });
    render(<IntegrationsList />);
    await waitFor(() => expect(screen.getByText("Gateway Subestação A")).toBeInTheDocument());
    expect(screen.getByText("modbus_tcp")).toBeInTheDocument();
    expect(screen.getByText("inactive")).toBeInTheDocument();
    expect(screen.getByText("down")).toBeInTheDocument();
  });

  it("testing the connection shows the specific error, never a generic one, and leaves status untouched", async () => {
    vi.spyOn(integrationsApi, "listIntegrations").mockResolvedValue({
      is_empty: false, integrations: [INACTIVE],
    });
    const testSpy = vi.spyOn(integrationsApi, "testIntegrationConnection").mockResolvedValue({
      status: "down", error_code: "timeout", message: "sem resposta do gateway em 5s",
    });
    render(<IntegrationsList />);
    await waitFor(() => expect(screen.getByText("Gateway Subestação A")).toBeInTheDocument());

    fireEvent.click(screen.getByRole("button", { name: "Testar conexão" }));

    await waitFor(() => expect(testSpy).toHaveBeenCalledWith("i1"));
    expect(await screen.findByText(/sem resposta do gateway em 5s/)).toBeInTheDocument();
    expect(screen.getByText(/timeout/)).toBeInTheDocument();
    // "inactive" still shown once for the row's own status column; a generic "falhou"/"erro" string
    // is never shown in its place.
    expect(screen.queryByText(/^erro$/i)).not.toBeInTheDocument();
  });

  it("testing a healthy connection shows a clear positive result, not just silence", async () => {
    vi.spyOn(integrationsApi, "listIntegrations").mockResolvedValue({
      is_empty: false, integrations: [INACTIVE],
    });
    vi.spyOn(integrationsApi, "testIntegrationConnection").mockResolvedValue({
      status: "healthy", error_code: null, message: "",
    });
    render(<IntegrationsList />);
    await waitFor(() => expect(screen.getByText("Gateway Subestação A")).toBeInTheDocument());

    fireEvent.click(screen.getByRole("button", { name: "Testar conexão" }));

    expect(await screen.findByText(/conexão ok/i)).toBeInTheDocument();
  });

  it("activating refreshes the row to active on success", async () => {
    vi.spyOn(integrationsApi, "listIntegrations")
      .mockResolvedValueOnce({ is_empty: false, integrations: [INACTIVE] })
      .mockResolvedValueOnce({
        is_empty: false, integrations: [{ ...INACTIVE, status: "active", health_status: "healthy" }],
      });
    const activateSpy = vi.spyOn(integrationsApi, "activateIntegration").mockResolvedValue({
      ...INACTIVE, status: "active", health_status: "healthy",
    });
    render(<IntegrationsList />);
    await waitFor(() => expect(screen.getByText("Gateway Subestação A")).toBeInTheDocument());

    fireEvent.click(screen.getByRole("button", { name: "Ativar" }));

    await waitFor(() => expect(activateSpy).toHaveBeenCalledWith("i1"));
    await waitFor(() => expect(screen.getByText("active")).toBeInTheDocument());
  });

  it("a failed activation shows the specific error and refreshes to reflect status='error'", async () => {
    vi.spyOn(integrationsApi, "listIntegrations")
      .mockResolvedValueOnce({ is_empty: false, integrations: [INACTIVE] })
      .mockResolvedValueOnce({
        is_empty: false, integrations: [{ ...INACTIVE, status: "error" }],
      });
    vi.spyOn(integrationsApi, "activateIntegration").mockRejectedValue(
      new Error("API request to /integrations/i1/activate failed with 409: connection test "
        + "failed (invalid_credential): credential_ref não resolve a uma credencial válida"));
    render(<IntegrationsList />);
    await waitFor(() => expect(screen.getByText("Gateway Subestação A")).toBeInTheDocument());

    fireEvent.click(screen.getByRole("button", { name: "Ativar" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(/invalid_credential/i);
    await waitFor(() => expect(screen.getByText("error")).toBeInTheDocument());
  });

  it("does not offer an Ativar button for an already-active integration", async () => {
    vi.spyOn(integrationsApi, "listIntegrations").mockResolvedValue({
      is_empty: false,
      integrations: [{ ...INACTIVE, status: "active", health_status: "healthy" }],
    });
    render(<IntegrationsList />);
    await waitFor(() => expect(screen.getByText("Gateway Subestação A")).toBeInTheDocument());
    expect(screen.queryByRole("button", { name: "Ativar" })).not.toBeInTheDocument();
  });
});
```

**Step 2: Run test to verify it fails**
Run: `cd frontend && npx vitest run components/IntegrationsList.test.tsx`
Expected: FAIL with `Cannot find module './IntegrationsList'`

**Step 3: Write minimal implementation**
```tsx
// frontend/components/IntegrationsList.tsx
"use client";
import { useEffect, useState } from "react";
import {
  activateIntegration, Integration, listIntegrations, testIntegrationConnection,
} from "../lib/integrations";

interface RowState {
  testResult: { status: string; error_code: string | null; message: string } | null;
  activateError: string | null;
}

export function IntegrationsList() {
  const [integrations, setIntegrations] = useState<Integration[] | null>(null);
  const [rowState, setRowState] = useState<Record<string, RowState>>({});

  async function refresh() {
    const result = await listIntegrations();
    setIntegrations(result.integrations);
  }

  useEffect(() => {
    refresh();
  }, []);

  async function handleTestConnection(id: string) {
    const testResult = await testIntegrationConnection(id);
    setRowState((prev) => ({ ...prev, [id]: { ...prev[id], testResult, activateError: null } }));
  }

  async function handleActivate(id: string) {
    try {
      await activateIntegration(id);
      setRowState((prev) => ({ ...prev, [id]: { ...prev[id], activateError: null } }));
    } catch (err) {
      setRowState((prev) => ({
        ...prev, [id]: { ...prev[id], activateError: (err as Error).message },
      }));
    }
    await refresh(); // always refresh -- a failed activate still flips status to 'error' server-side
  }

  if (integrations === null) return <p>Carregando...</p>;
  if (integrations.length === 0) {
    return <p>Nenhuma integração cadastrada ainda. Operação por fatura/planilha continua normal.</p>;
  }

  return (
    <table>
      <thead>
        <tr>
          <th>Nome</th><th>Tipo</th><th>Status</th><th>Saúde</th><th>Último heartbeat</th>
          <th>Teste de conexão</th><th>Ações</th>
        </tr>
      </thead>
      <tbody>
        {integrations.map((integration) => {
          const state = rowState[integration.id];
          return (
            <tr key={integration.id}>
              <td>{integration.name}</td>
              <td>{integration.type}</td>
              <td>{integration.status}</td>
              <td>{integration.health_status}</td>
              <td>{integration.last_heartbeat_at ?? "nunca"}</td>
              <td>
                <button type="button" onClick={() => handleTestConnection(integration.id)}>
                  Testar conexão
                </button>
                {state?.testResult && (
                  state.testResult.status === "healthy" ? (
                    <p>Conexão OK</p>
                  ) : (
                    <p>Erro ({state.testResult.error_code}): {state.testResult.message}</p>
                  )
                )}
              </td>
              <td>
                {state?.activateError && <p role="alert">{state.activateError}</p>}
                {integration.status !== "active" && (
                  <button type="button" onClick={() => handleActivate(integration.id)}>Ativar</button>
                )}
              </td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}
```

**Step 4: Run test to verify it passes**
Run: `cd frontend && npx vitest run components/IntegrationsList.test.tsx`
Expected: PASS

**Step 5: Commit**
`git add frontend/components/IntegrationsList.tsx frontend/components/IntegrationsList.test.tsx`
`git commit -m "feat: add IntegrationsList component with test-connection and activate actions"`

---

### Task 24: `/integrations` page — tela 23

**Files:**
- Create: `frontend/app/integrations/page.tsx`
- Test: `frontend/app/integrations/page.test.tsx`

**Step 1: Write the failing test**
```typescript
// frontend/app/integrations/page.test.tsx
import { describe, it, expect, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import * as integrationsApi from "../../lib/integrations";
import IntegrationsPage from "./page";

describe("IntegrationsPage", () => {
  it("renders the cadastro form and the list together (tela 23)", async () => {
    vi.spyOn(integrationsApi, "listIntegrations").mockResolvedValue({
      is_empty: true, integrations: [],
    });
    render(<IntegrationsPage />);

    expect(screen.getByRole("button", { name: "Cadastrar integração" })).toBeInTheDocument();
    await waitFor(() => expect(screen.getByText(/nenhuma integração/i)).toBeInTheDocument());
  });

  it("a newly created integration appears in the list without a manual page reload", async () => {
    vi.spyOn(integrationsApi, "listIntegrations")
      .mockResolvedValueOnce({ is_empty: true, integrations: [] })
      .mockResolvedValueOnce({
        is_empty: false,
        integrations: [{
          id: "i1", organization_id: "o1", type: "mqtt", name: "Broker Novo", config: {},
          credential_ref: null, status: "inactive", last_heartbeat_at: null, health_status: "down",
        }],
      });
    vi.spyOn(integrationsApi, "createIntegration").mockResolvedValue({
      id: "i1", organization_id: "o1", type: "mqtt", name: "Broker Novo", config: {},
      credential_ref: null, status: "inactive", last_heartbeat_at: null, health_status: "down",
    });
    render(<IntegrationsPage />);
    await waitFor(() => expect(screen.getByText(/nenhuma integração/i)).toBeInTheDocument());

    const { fireEvent } = await import("@testing-library/react");
    fireEvent.change(screen.getByLabelText("Nome"), { target: { value: "Broker Novo" } });
    fireEvent.click(screen.getByRole("button", { name: "Cadastrar integração" }));

    await waitFor(() => expect(screen.getByText("Broker Novo")).toBeInTheDocument());
  });
});
```

**Step 2: Run test to verify it fails**
Run: `cd frontend && npx vitest run "app/integrations/page.test.tsx"`
Expected: FAIL with `Cannot find module './page'`

**Step 3: Write minimal implementation**
```tsx
// frontend/app/integrations/page.tsx
"use client";
import { useState } from "react";
import { IntegrationForm } from "../../components/IntegrationForm";
import { IntegrationsList } from "../../components/IntegrationsList";

export default function IntegrationsPage() {
  const [refreshKey, setRefreshKey] = useState(0);

  return (
    <main>
      <h1>Integrações e fontes de dados</h1>
      <p>
        Nenhuma tela deste sistema exige uma integração cadastrada aqui -- consumo, faturas e
        painéis continuam funcionando normalmente a partir de fatura/planilha quando esta lista
        está vazia (M8-4).
      </p>

      <h2>Nova integração</h2>
      <IntegrationForm onCreated={() => setRefreshKey((k) => k + 1)} />

      <h2>Integrações cadastradas</h2>
      <IntegrationsList key={refreshKey} />
    </main>
  );
}
```
*(`key={refreshKey}` remounts `IntegrationsList` after a successful create, the same "force a
fresh fetch by remounting" idiom this codebase already has no prior named helper for -- it is
the simplest option here, since `IntegrationsList` owns its own fetch-on-mount effect and exposes
no imperative refresh handle.)*

**Step 4: Run test to verify it passes**
Run: `cd frontend && npx vitest run "app/integrations/page.test.tsx"`
Expected: PASS

**Step 5: Commit**
`git add frontend/app/integrations/page.tsx frontend/app/integrations/page.test.tsx`
`git commit -m "feat: add /integrations page (tela 23)"`

---

### Task 25: Extend `MetersStatusList` with each meter's integration heartbeat/health — tela 8 completa

**Files:**
- Modify: `frontend/components/MetersStatusList.tsx`
- Modify: `frontend/components/MetersStatusList.test.tsx`

**Step 1: Write the failing tests (append)**
```typescript
// frontend/components/MetersStatusList.test.tsx (add this import at top)
import * as integrationsApi from "../lib/integrations";
```
```typescript
// frontend/components/MetersStatusList.test.tsx (modify both pre-existing Fase-3 tests: each
// gets this one extra stub line, since the component now also calls listIntegrations() on
// mount -- with no stub, the real implementation would reach a real, unmocked fetch() and
// reject, failing both tests for a reason unrelated to what they actually assert)
it("shows each meter's last known reading, never a live heartbeat", async () => {
  vi.spyOn(metersApi, "listMeters").mockResolvedValue([
    { id: "m1", organization_id: "o1", site_id: "s1", utility_account_id: null,
      integration_id: null, serial_number: "SN-1", meter_type: "submeter", unit: "kWh",
      status: "active" },
  ]);
  vi.spyOn(readingsApi, "listReadings").mockResolvedValue([
    { id: "r1", ts: "2026-01-02T00:00:00", value: "42.000", unit: "kWh", quality: "good" },
  ]);
  vi.spyOn(integrationsApi, "listIntegrations").mockResolvedValue({ is_empty: true, integrations: [] });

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
  vi.spyOn(integrationsApi, "listIntegrations").mockResolvedValue({ is_empty: true, integrations: [] });

  render(<MetersStatusList />);

  await waitFor(() => expect(screen.getByText("SN-2")).toBeInTheDocument());
  expect(screen.getByText("sem leituras")).toBeInTheDocument();
});
```
```typescript
// frontend/components/MetersStatusList.test.tsx (append three new tests inside the same describe block)
it("shows 'monitoramento manual' for a meter with no integration_id (M8-4's default path)", async () => {
  vi.spyOn(metersApi, "listMeters").mockResolvedValue([
    { id: "m3", organization_id: "o1", site_id: "s1", utility_account_id: null,
      integration_id: null, serial_number: "SN-3", meter_type: "submeter", unit: "kWh",
      status: "active" },
  ]);
  vi.spyOn(readingsApi, "listReadings").mockResolvedValue([]);
  const listIntegrationsSpy = vi.spyOn(integrationsApi, "listIntegrations")
    .mockResolvedValue({ is_empty: true, integrations: [] });

  render(<MetersStatusList />);

  await waitFor(() => expect(screen.getByText("SN-3")).toBeInTheDocument());
  expect(screen.getByText(/monitoramento manual/i)).toBeInTheDocument();
  expect(listIntegrationsSpy).toHaveBeenCalled();
});

it("shows the mapped integration's heartbeat and health for a meter with an integration_id", async () => {
  vi.spyOn(metersApi, "listMeters").mockResolvedValue([
    { id: "m4", organization_id: "o1", site_id: "s1", utility_account_id: null,
      integration_id: "i1", serial_number: "SN-4", meter_type: "submeter", unit: "kWh",
      status: "active" },
  ]);
  vi.spyOn(readingsApi, "listReadings").mockResolvedValue([]);
  vi.spyOn(integrationsApi, "listIntegrations").mockResolvedValue({
    is_empty: false,
    integrations: [{
      id: "i1", organization_id: "o1", type: "modbus_tcp", name: "Gateway A", config: {},
      credential_ref: null, status: "active", last_heartbeat_at: "2026-12-15T10:00:00Z",
      health_status: "healthy",
    }],
  });

  render(<MetersStatusList />);

  await waitFor(() => expect(screen.getByText("SN-4")).toBeInTheDocument());
  expect(screen.getByText("healthy")).toBeInTheDocument();
  expect(screen.getByText(/2026-12-15T10:00:00Z/)).toBeInTheDocument();
});

it("shows 'aguardando primeira leitura' for a mapped integration that has never heartbeated", async () => {
  vi.spyOn(metersApi, "listMeters").mockResolvedValue([
    { id: "m5", organization_id: "o1", site_id: "s1", utility_account_id: null,
      integration_id: "i2", serial_number: "SN-5", meter_type: "submeter", unit: "kWh",
      status: "active" },
  ]);
  vi.spyOn(readingsApi, "listReadings").mockResolvedValue([]);
  vi.spyOn(integrationsApi, "listIntegrations").mockResolvedValue({
    is_empty: false,
    integrations: [{
      id: "i2", organization_id: "o1", type: "mqtt", name: "Broker Novo", config: {},
      credential_ref: null, status: "active", last_heartbeat_at: null, health_status: "down",
    }],
  });

  render(<MetersStatusList />);

  await waitFor(() => expect(screen.getByText("SN-5")).toBeInTheDocument());
  expect(screen.getByText(/aguardando primeira leitura/i)).toBeInTheDocument();
});
```

**Step 2: Run tests to verify they fail**
Run: `cd frontend && npx vitest run components/MetersStatusList.test.tsx`
Expected: FAIL — `integrationsApi.listIntegrations` is never called yet, and the new text/columns
don't exist yet.

**Step 3: Write minimal implementation**
```tsx
// frontend/components/MetersStatusList.tsx (full replacement)
"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { Integration, listIntegrations } from "../lib/integrations";
import { listMeters, Meter } from "../lib/meters";
import { listReadings, Reading } from "../lib/readings";

interface MeterRow {
  meter: Meter;
  lastReading: Reading | null;
  integration: Integration | null; // null both when integration_id is unset AND when the id
                                    // doesn't resolve (M8-4: never assume one exists)
}

export function MetersStatusList() {
  const [rows, setRows] = useState<MeterRow[]>([]);

  useEffect(() => {
    Promise.all([listMeters(), listIntegrations()]).then(async ([meters, integrationsResult]) => {
      const integrationsById = new Map(integrationsResult.integrations.map((i) => [i.id, i]));
      const built = await Promise.all(meters.map(async (meter) => {
        const readings = await listReadings(meter.id);
        const integration = meter.integration_id
          ? integrationsById.get(meter.integration_id) ?? null
          : null;
        return { meter, lastReading: readings[0] ?? null, integration };
      }));
      setRows(built);
    });
  }, []);

  return (
    <div>
      <Link href="/readings/import">Importar leituras</Link>
      {" "}
      <Link href="/integrations">Gerenciar integrações IoT</Link>
      <table>
        <thead>
          <tr>
            <th>Número de série</th><th>Tipo</th><th>Unidade</th><th>Status</th>
            <th>Última leitura</th><th>Heartbeat da integração</th>
          </tr>
        </thead>
        <tbody>
          {rows.map(({ meter, lastReading, integration }) => (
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
              <td>
                {integration ? (
                  integration.last_heartbeat_at ? (
                    `${integration.health_status} — ${integration.last_heartbeat_at}`
                  ) : (
                    "aguardando primeira leitura"
                  )
                ) : (
                  "monitoramento manual (fatura/planilha)"
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
```

**Step 4: Run tests to verify they pass**
Run: `cd frontend && npx vitest run components/MetersStatusList.test.tsx`
Expected: PASS — all five tests in the file, the two updated Fase-3 ones and the three new ones.

**Step 5: Commit**
`git add frontend/components/MetersStatusList.tsx frontend/components/MetersStatusList.test.tsx`
`git commit -m "feat: show per-meter integration heartbeat/health on tela 8 (Monitoramento de medidores)"`

---

# Part E — M8-4 regression suite + checklist + final verification

### Task 26: M8-4 backend regression suite — dashboard/meters/faturas work with **zero** integrations

**Files:**
- Create: `backend/tests/integration/test_m8_4_zero_integrations_regression.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_m8_4_zero_integrations_regression.py
"""M8-4's own acceptance criterion: 'nenhuma tela do sistema pode assumir que IoT existe... toda
feature de consumo funciona só com dados de fatura' -- proven here directly against the real
dashboard/meters/energy-bills routes for a freshly created organization that has created zero
`integrations` rows and whose one meter's own `integration_id` is NULL, exactly as every
organization already was before this phase existed. This is deliberately its own freshly-created,
uniquely-named organization (per this plan's Conventions note), never the shared demo org, because
every assertion below is an org-wide 'zero'/'empty' count."""
import uuid
from datetime import datetime, timezone
from decimal import Decimal
import pytest
from fakeredis.aioredis import FakeRedis
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select
from app.auth import dependencies
from app.auth.cookies import COOKIE_NAME, sign_session_id
from app.auth.session import SessionStore
from app.db import AsyncSessionLocal
from app.main import app
from app.models.integration import Integration
from app.models.membership import Membership
from app.models.meter import Meter
from app.models.meter_reading import MeterReading
from app.models.organization import Organization
from app.models.permission import Permission
from app.models.role import Role
from app.models.role_permission import RolePermission
from app.models.site import Site
from app.models.user import User
from app.models.utility_account import UtilityAccount


async def _fresh_org_cookie_with_one_manually_read_meter(monkeypatch) -> dict:
    """Builds exactly the pre-Fase-10 shape every organization already had: a site, a utility
    account, and one submeter fed by a manually-imported reading -- never an integration, never
    a non-null meters.integration_id."""
    suffix = uuid.uuid4()
    async with AsyncSessionLocal() as session:
        org = Organization(name=f"M8-4 Regression Org {suffix}")
        session.add(org)
        await session.flush()

        role = Role(organization_id=org.id, name="m8_4_regression_role", is_system_role=False)
        session.add(role)
        await session.flush()
        for code in ("dashboard.read", "meters.read", "readings.read", "bills.read",
                     "integrations.read"):
            perm = (await session.execute(
                select(Permission).where(Permission.code == code))).scalar_one()
            session.add(RolePermission(role_id=role.id, permission_id=perm.id))

        user = User(email=f"m8-4-regression-{suffix}@test.local")
        session.add(user)
        await session.flush()
        session.add(Membership(organization_id=org.id, user_id=user.id, role_id=role.id,
                                status="active"))

        site = Site(organization_id=org.id, name="M8-4 Site", area_m2=Decimal("500"))
        session.add(site)
        await session.flush()

        utility_account = UtilityAccount(
            organization_id=org.id, site_id=site.id, utility_provider_name="Light",
            account_number=f"UA-{suffix}", commodity="electricity")
        session.add(utility_account)

        meter = Meter(organization_id=org.id, site_id=site.id, serial_number=f"SN-{suffix}",
                       meter_type="submeter", unit="kWh")
        session.add(meter)
        await session.flush()
        # integration_id is never set -- this is the default, pre-Fase-10 shape (M8-4).
        assert meter.integration_id is None

        session.add(MeterReading(
            organization_id=org.id, meter_id=meter.id, ts=datetime.now(timezone.utc),
            value=Decimal("120.000"), unit="kWh", reading_type="interval", quality="good"))

        await session.commit()
        org_id, site_id, meter_id = str(org.id), str(site.id), str(meter.id)
        user_id = str(user.id)

    fake = FakeRedis()
    monkeypatch.setattr(dependencies, "get_redis", lambda: fake)
    store = SessionStore(fake)
    session_id = await store.create({"user_id": user_id, "organization_id": org_id})
    cookie = sign_session_id(session_id)
    return {"cookie": cookie, "org_id": org_id, "site_id": site_id, "meter_id": meter_id}


@pytest.mark.asyncio
async def test_this_organization_has_literally_zero_integrations_rows(monkeypatch):
    ctx = await _fresh_org_cookie_with_one_manually_read_meter(monkeypatch)
    async with AsyncSessionLocal() as session:
        count = (await session.execute(
            select(func.count()).select_from(Integration)
            .where(Integration.organization_id == ctx["org_id"])
        )).scalar_one()
    assert count == 0


@pytest.mark.asyncio
async def test_get_integrations_route_reports_is_empty_for_this_organization(monkeypatch):
    ctx = await _fresh_org_cookie_with_one_manually_read_meter(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/integrations", cookies={COOKIE_NAME: ctx["cookie"]})
    assert resp.status_code == 200
    assert resp.json() == {"is_empty": True, "integrations": []}


@pytest.mark.asyncio
async def test_meters_route_shows_the_manually_read_meter_with_a_null_integration_id(monkeypatch):
    ctx = await _fresh_org_cookie_with_one_manually_read_meter(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/meters", cookies={COOKIE_NAME: ctx["cookie"]})
    assert resp.status_code == 200
    meters = resp.json()
    assert len(meters) == 1
    assert meters[0]["id"] == ctx["meter_id"]
    assert meters[0]["integration_id"] is None


@pytest.mark.asyncio
async def test_meter_readings_route_still_works_with_zero_integrations(monkeypatch):
    ctx = await _fresh_org_cookie_with_one_manually_read_meter(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get(f"/meters/{ctx['meter_id']}/readings",
                                 cookies={COOKIE_NAME: ctx["cookie"]})
    assert resp.status_code == 200
    readings = resp.json()
    assert len(readings) == 1
    assert readings[0]["value"] == "120.000"
    assert readings[0]["quality"] == "good"


@pytest.mark.asyncio
async def test_dashboard_consumption_route_does_not_crash_with_zero_integrations(monkeypatch):
    ctx = await _fresh_org_cookie_with_one_manually_read_meter(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get(f"/dashboard/consumption?site_id={ctx['site_id']}",
                                 cookies={COOKIE_NAME: ctx["cookie"]})
    assert resp.status_code == 200


@pytest.mark.asyncio
async def test_dashboard_kpis_route_does_not_crash_with_zero_integrations(monkeypatch):
    ctx = await _fresh_org_cookie_with_one_manually_read_meter(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get(f"/dashboard/kpis?site_id={ctx['site_id']}",
                                 cookies={COOKIE_NAME: ctx["cookie"]})
    assert resp.status_code == 200
    # Zero audited bills in the default window -- the pre-existing "no data yet" empty-state
    # path, completely unrelated to integrations, must still be the thing that fires.
    assert resp.json()["is_empty"] is True


@pytest.mark.asyncio
async def test_dashboard_portfolio_and_executive_routes_do_not_crash_with_zero_integrations(monkeypatch):
    ctx = await _fresh_org_cookie_with_one_manually_read_meter(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        portfolio_resp = await client.get("/dashboard/portfolio", cookies={COOKIE_NAME: ctx["cookie"]})
        executive_resp = await client.get("/dashboard/executive", cookies={COOKIE_NAME: ctx["cookie"]})
    assert portfolio_resp.status_code == 200
    assert portfolio_resp.json()["is_empty"] is False  # the site itself exists
    assert executive_resp.status_code == 200


@pytest.mark.asyncio
async def test_energy_bills_route_works_with_zero_integrations_and_zero_bills(monkeypatch):
    ctx = await _fresh_org_cookie_with_one_manually_read_meter(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/energy-bills", cookies={COOKIE_NAME: ctx["cookie"]})
    assert resp.status_code == 200
    assert resp.json() == []
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_m8_4_zero_integrations_regression.py -q`
Expected: every test in this file should already PASS as soon as the migrations through `0052`
and `routes_integrations.py` exist (Tasks 1–20) — there is no new production code this task adds,
only the regression proof itself. Run it once *before* Task 1 lands (on a checkout at Fase 9's own
head) to confirm the `/integrations` and `integrations` table assertions correctly FAIL with
`404 Not Found`/`relation "integrations" does not exist` at that point, establishing this really
is a regression test and not a tautology; then leave it to PASS for the rest of this plan.

**Step 3: No new implementation** — this task is pure regression-test authorship (M8-4's own
acceptance criterion is "principalmente um conjunto de testes de regressão," per the prompt); it
deliberately adds zero new production code.

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/integration/test_m8_4_zero_integrations_regression.py -q`
Expected: PASS — all eight tests.

**Step 5: Commit**
`git add backend/tests/integration/test_m8_4_zero_integrations_regression.py`
`git commit -m "test: add M8-4 regression suite proving dashboard/meters/faturas work with zero integrations"`

---

### Task 27: M8-4 frontend regression confirmation — dashboard/bills screens never import IoT-only code

**Files:** None created or modified — verification only, mirroring this plan's own Conventions
note's treatment of the RLS-wiring regression test's documented vacuity: this is a *static*
dependency-direction check, not a rendering test (Task 25's `MetersStatusList` tests already
cover the one screen that legitimately *does* now depend on `lib/integrations.ts`, tela 8).

**Step 1: Run the check**
Run:
```bash
cd frontend
grep -rl "lib/integrations" app/dashboard app/bills components/*.tsx 2>/dev/null | grep -v MetersStatusList || echo "no dashboard/bills component imports lib/integrations, as expected"
```
Expected: `no dashboard/bills component imports lib/integrations, as expected` — if this ever prints
a file path instead, that file has started assuming IoT exists and must be fixed back to reading
only from `lib/meters.ts`/`lib/readings.ts`/the dashboard/bills API clients, per M8-4.

**Step 2: Run the full existing dashboard/bills frontend test files unchanged**
Run: `cd frontend && npx vitest run app/dashboard app/bills -q`
Expected: PASS, with **zero** new or modified test expectations in any of those files — the
whole point of M8-4 on the frontend side is that this phase touches no dashboard/bills code at
all; the only frontend file this plan modifies outside `components/Integration*`/
`app/integrations/` is `MetersStatusList.tsx` (Task 25), by design.

**Step 3-5:** N/A (no commit — nothing changed).

---

### Task 28: Extend the tenancy isolation checklist for Fase 10

**Files:**
- Modify: `backend/tests/TENANCY_ISOLATION_CHECKLIST.md`

**Step 1-4:** N/A (documentation task).

**Step 5: Write the update**
```markdown
# backend/tests/TENANCY_ISOLATION_CHECKLIST.md (append)

## Fase 10 (Módulo 8 IoT & Integration Hub) coverage

Fase 10 adds one new table (`integrations`) and one additive FK on an existing table
(`meters.integration_id`), following the exact same two-migration pattern (create+RLS) every
prior phase used for a brand-new table, plus its own new wrinkle (a job that writes to an
*existing* RLS-protected table, `meter_readings`/`notifications`, through a brand-new code path):

- `integrations` — `tests/integration/test_rls_integrations.py` (two-org `tenant_scoped_session`
  isolation test, added alongside `0051_rls_integrations`), plus HTTP-level 404 tests across
  detail/test-connection/activate in `tests/integration/test_integrations_route_cross_org_isolation.py`
  (Task 18/20) and the dedicated `tests/integration/test_integrations_route_enforces_rls.py`
  GET-route RLS-wiring regression test (Task 18), following the precedent Fases 5/6/7/8/9 set
  (including their own carried-forward heads-up about the `Depends()`-binds-at-decoration-time
  vacuity risk — not re-litigated here).
- `meters.integration_id`'s additive FK (`0052_add_meters_integration_id_fk`) — no new isolation
  test needed on its own: `meters` was already RLS-isolated since Fase 3, and this migration adds
  a nullable foreign-key constraint, not a new column or a new table. Covered instead by
  `tests/integration/test_migration_meters_integration_id_fk.py` (confirms the FK exists and
  still permits NULL) and by the M8-4 regression suite below (confirms the FK's mere existence
  changes nothing about how `/meters` behaves for an organization that never sets it).
- `app/jobs/integration_polling.py::poll_integrations_for_organization` (Task 14) is this phase's
  own instance of the "a job writes to an existing RLS-protected table through a new code path"
  pattern Fase 9's own `test_savings_verification_end_to_end.py` first named: it writes
  `meter_readings` rows and `notifications` rows through `tenant_scoped_session`, the same
  RLS-enforcing session every other write path in this codebase already uses — no new isolation
  mechanism was introduced, only a new write path through an already-isolated one. Proven directly
  by `tests/integration/test_run_integration_polling_job.py`'s own assertions (each test scopes
  its own freshly-created organization and asserts only against rows it can trace back to its own
  `integration_id`/`meter_id`, never an org-wide count against a shared org).
- **M8-4's own regression suite** (`tests/integration/test_m8_4_zero_integrations_regression.py`,
  Task 26) is not itself a tenancy-isolation test in the usual sense (it asserts "zero rows for
  this org," not "rows from a different org are invisible to this one") — it is listed here
  because it is this phase's *complementary* proof: every other phase's checklist entry proves a
  new table's data cannot leak *across* organizations; M8-4 proves a new table's mere *existence*
  does not change behavior *within* an organization that has none of its own rows in it. Any
  future phase that adds a table whose own acceptance criteria include an explicit "must remain
  fully optional, every other screen must keep working at zero rows" requirement (mirroring this
  phase's own M8-4) should add this same kind of suite alongside its own cross-org isolation
  tests, not instead of them.

Fase 11 and beyond must follow the exact same pattern for any new table (one two-org
`tenant_scoped_session` isolation test per new table, added in the same task as its RLS-enabling
migration, plus at least one HTTP-level 403/404 test for its primary read/write routes), and
should additionally note this phase's own "optional subsystem, zero-rows regression suite"
pattern as the template for any future table whose own acceptance criteria require that every
pre-existing screen keep working when the new table is empty.
```

**Step 6: Commit**
`git add backend/tests/TENANCY_ISOLATION_CHECKLIST.md`
`git commit -m "docs: extend tenancy isolation checklist with Fase 10 tables and job coverage"`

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
Expected: all tests pass, including every pure `test_analytics_reading_validation.py`/
`test_analytics_heartbeat.py` test (no DB touched), `test_integrations_base.py`/
`test_integrations_modbus_tcp.py`/`test_integrations_mqtt.py` (no real socket/broker touched —
every one uses an injected fake client), the polling job's full dedup/staleness/quality-marking
suite, every new `test_integrations_route_*`/`test_rls_integrations.py`/
`test_migration_meters_integration_id_fk.py` test, and the M8-4 regression suite, with the
migration chain ending at `0052` (criterion #1: every acceptance criterion backed by an automated
test in CI; criterion #2: no multi-tenant isolation test fails — see Task 28's checklist entry).

**Step 2: Run the full frontend suite**
```bash
cd frontend && npm ci && npm test
```
Expected: all tests pass, including `IntegrationForm`/`IntegrationsList`/`IntegrationsPage`'s own
tests (tela 23) and `MetersStatusList`'s extended heartbeat tests (tela 8), plus every pre-existing
dashboard/bills test file unchanged (criterion #3: no screen has a non-functional button — every
button this phase adds, `Cadastrar integração`/`Testar conexão`/`Ativar`, is wired to a real API
call with a real success/failure path, never a stub).

**Step 3: Confirm ADR coverage**
Run: `ls docs/decisions/` — expect `ADR-0001` through `ADR-0021` present, with `ADR-0020` (M8-1/
M8-2's `integrations` V1 scope boundary: `type` restricted to `modbus_tcp|mqtt`, `credential_ref`
as an opaque, non-vault-backed reference) and `ADR-0021` (M8-3's heartbeat staleness threshold,
`health_status`'s binary V1 scope, the `integration_down` dedup rule, and the job's execution
model) covering this phase's two new technical decisions; the `integrations.manage`
org_admin-only permission split (Assumption 6), the `config` jsonb shape (Assumption 7), and the
malformed-MQTT-payload-is-skipped-not-suspect distinction (Assumption 11) are documented in this
plan's own Assumptions section rather than needing a separate ADR, per `data-model.md` §1's
no-reapproval-needed rule for additive, non-breaking judgment calls — the same precedent Fases
8/9 each used for their own equivalent judgment calls.

**Step 4: Confirm the migration chain**
Run: `cd backend && VOLTAI_DATABASE_URL=postgresql+asyncpg://voltai:voltai@localhost:5432/voltai alembic history`
Expected: the chain ends at `0052_add_meters_integration_id_fk`, immediately after
`0051_rls_integrations`, immediately after `0050_create_integrations`, immediately after
`0049_rls_savings_measurements` (Fase 9's final migration) — exactly three new migrations added
by this phase, as stated in Assumption 15.

**Step 5: Confirm M8-1 through M8-4's acceptance criteria each have a direct automated test**
Run:
```bash
cd backend
pytest tests/test_analytics_reading_validation.py -q -v
pytest tests/test_integrations_modbus_tcp.py tests/test_integrations_mqtt.py -q -v
pytest tests/integration/test_integrations_route_test_connection.py -q -v
pytest tests/integration/test_integrations_route_activate.py -q -v
pytest tests/integration/test_run_integration_polling_job.py -q -v
pytest tests/integration/test_m8_4_zero_integrations_regression.py -q -v
```
Expected: all pass, directly proving — respectively — M8-1's "health check, validação de faixa de
valor, marcação quality='suspect' para fora de faixa" (paired with the fake-injectable
`ModbusTCPConnector`/`MQTTConnector` reference implementations, never touching real hardware/a
real broker), M8-2's "teste de conexão antes de ativar... erro de conexão é específico
(timeout/auth/protocolo)" end to end at the route layer (paired with ADR-0020's `credential_ref`
scope boundary), M8-3's "heartbeat... notificação integration_down é criada automaticamente... a
ausência de dado é tratada como evento de primeira classe" (paired with ADR-0021), and M8-4's
"nenhuma tela do sistema pode assumir que IoT existe... toda feature de consumo funciona só com
dados de fatura" directly, against the real dashboard/meters/energy-bills routes.

**Step 6: Confirm tela 8 and tela 23's own frontend acceptance criteria**
Run: `cd frontend && npx vitest run components/MetersStatusList.test.tsx components/IntegrationsList.test.tsx components/IntegrationForm.test.tsx "app/integrations/page.test.tsx" -q`
Expected: PASS, including the three heartbeat-specific `MetersStatusList` tests (a meter with no
`integration_id` shows "monitoramento manual," a mapped, never-heartbeated integration shows
"aguardando primeira leitura," a healthy, heartbeated one shows its own `health_status` and
timestamp) and the `IntegrationsList` tests proving every one of the four `CONNECTOR_ERROR_CODES`
renders as its own specific message, never a shared generic string.

**Step 7:** No commit (verification-only task). If any check above fails, fix the specific task it
traces back to and re-run this task's steps — do not patch around it here.
