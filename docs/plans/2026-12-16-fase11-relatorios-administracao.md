# Fase 11 — Relatórios e Administração (M7-2, M7-3, M9-1, M9-2, M10-1 a M10-4) Implementation Plan

**Goal:** Ship traceable executive/technical/audit report export (PDF/XLSX/CSV, M7-2) and internal
benchmarking between comparable units (M7-3); turn the Fase 8 `notifications` schema into a real
notification center with per-user severity preferences, a dev-mode-but-clearly-labeled email
stand-in for `critical` severity, and automatic hierarchical escalation (M9-1/M9-2); and ship
organization/user/role administration (tela 24–26), a read-only activity audit viewer (tela 27),
and a cross-organization platform-staff screen with per-organization feature flags that actually
gate navigation *and* endpoints, not just UI (M10-1 a M10-4, telas 24–28).

**Architecture:** Same two-layer "motor" split as every prior phase. (1) Pure, DB-free functions:
`app/analytics/benchmarking.py` (M7-3's comparability rule), `app/analytics/notification_mute.py`
(M9-1's "never mute `critical` without explicit confirmation" rule),
`app/analytics/notification_escalation.py` (M9-2's staleness check), and
`app/reporting/report_builder.py` (M7-2's traceable report-line construction) — each independently
unit tested with plain Python values, no Postgres. (2) A new `app/notifications/` package
(`EmailSender` interface + `LogEmailSender` dev-mode stand-in + `dispatch.py`'s shared
critical-notification write path) and a new `app/reporting/` package (`export_csv.py`,
`export_xlsx.py`, `export_pdf.py` — I/O-adjacent formatting code, still fully unit-testable by
parsing the bytes each produces). (3) DB-touching routes/jobs:
`app/jobs/notification_escalation.py` (mirrors Fase 8's `action_plan_overdue.py` state-transition
idempotency exactly), five new route modules (`routes_organizations.py`, `routes_audit.py`,
`routes_benchmarking.py`, `routes_reports.py`, `routes_platform.py`), and two extended existing
route modules (`routes_memberships.py` for M10-1's user/role administration,
`routes_notifications.py` for M9-1's preferences). M10-3's cross-organization read is the one
genuinely new architectural piece: a second, narrowly-scoped, `BYPASSRLS` database role
(`voltai_platform`), used by exactly one route module, gated by a `platform_admin` system role
that is never granted any client-organization permission — the exact shape ADR-0004 already
flagged as its own future need. M10-4's feature flags are enforced end-to-end as a reference
pattern on one existing module (`integrations`, M8) rather than retrofitted onto every route in
the codebase, an explicit, documented scope boundary. One new frontend screen per unbudgeted tela
(22, 24, 25, 26, 27, 28), two new screens for tela 20/21 (reports), and one new section embedded
in the existing tela 4 (`/portfolio`) for M7-3's benchmarking, which — per `implementation-
plan.md`'s own 8-tela budget for this phase (20–22, 24–28) — has no dedicated tela number of its
own.

**Tech Stack:** Same as Fases 2–10 (Python 3.12, FastAPI, SQLAlchemy 2.0 async/asyncpg,
PostgreSQL 16, pytest + pytest-asyncio + httpx + fakeredis, Next.js 15, Vitest +
`@testing-library/react` + jsdom). Two new runtime dependencies for M7-2's export:
`openpyxl==3.1.5` (XLSX) and `reportlab==4.2.5` (PDF); CSV uses the stdlib `csv` module. No new
dependency for M9-1's email stand-in (`LogEmailSender` only ever calls Python's stdlib `logging`
and appends to an in-memory list; no SMTP library is added, per ADR-0024).

## Conventions note (read this before writing any test in this plan)

Carried forward unchanged from Fases 6/7/8/9/10's own conventions notes:

- Every test in this plan that asserts `"is_empty": true`, an exact row count, or "zero X for this
  org" creates its **own freshly-created, uniquely-named organization** first
  (`Organization(name=f"... {uuid.uuid4()}")`), never the shared `"VoltAI Demo Org"`.
- Every other test (happy-path, filters, job runs, mutations) is free to use the shared demo org
  via `seed_all`/`_admin_cookie` as every prior phase's tests do, **as long as its assertion is
  scoped to a specific row it just created/returned by id**, never to an org-wide count.
- The GET-route RLS-wiring regression test (`test_..._route_enforces_rls.py`) is written exactly
  per the pattern Fase 5 established and Fases 6–10 repeated, including its own documented,
  accepted vacuity (monkeypatching `get_db`/`get_db_for_session` after route decoration does not
  actually redirect the route; the test asserts `calls["plain"] == 0`, a regression guard against
  someone *adding* a direct `get_db` call later, not a live proof of RLS wiring).
- asyncpg fixtures use real `date()`/`datetime()`/`Decimal()` objects, never ISO strings, wherever
  a Python-side value (not raw SQL `text()`) is bound.
- `git add` uses explicit file paths in every task's commit, never `-A`/`.`/`-a`.
- Job idempotency is obtained via a state transition when possible (Fase 8's own precedent,
  reused here by `notification_escalation.py` exactly); where that is not possible (Fase 10's own
  `integration_down` dedup), this plan uses the same documented "unacknowledged existence check"
  alternative, never a third mechanism.
- Every new table with `organization_id` gets its own two-org `tenant_scoped_session` isolation
  test added in the same task as its RLS-enabling migration, plus at least one HTTP-level 403/404
  test for its primary read/write routes, per `backend/tests/TENANCY_ISOLATION_CHECKLIST.md`.

## Assumptions

Every judgment call below is a deliberate, reversible default — flag any of these to the
client/architect if it turns out wrong; none of them are load-bearing for later phases.

1. **Repo state (verified live, not assumed):** `backend/migrations/versions/` tops out at
   `0052_add_meters_integration_id_fk.py`, `docs/decisions/` tops out at
   `ADR-0021-heartbeat-staleness-and-integration-down-notifications.md`. This plan adds migrations
   `0053`–`0059` and ADRs `0022`–`0026`. Numbering in this document restarts at Task 1.
2. **Telas-to-backlog-item mapping.** `docs/implementation-plan.md`'s own Fase 11 row cites
   exactly 8 tela numbers (`20–22, 24–28`) for 8 backlog items. M7-2 alone cites two
   (`telas 20–21`, per `backlog.md` line 90), M9-1 cites one (`tela 22`), M10-1 cites three
   (`telas 24–26`), M10-2/M10-3 one each (`27`, `28`). That is already 2+1+3+1+1 = 8 — **every**
   budgeted tela slot is accounted for without M7-3 or M9-2 ever getting one, and M10-4 is never
   cited a tela number at all. This plan's own resolution: M9-2 (escalation) has no screen of its
   own because it surfaces entirely inside tela 22's existing notification list (an `escalated`
   status badge, `escalated_to_user_id`'s name), the same screen M9-1 already owns — escalation is
   a status a notification can be in, not a new place to look. M7-3 (benchmarking) is delivered as
   a new section on the **existing** tela 4 (`/portfolio`, shipped in Fase 5), not an unbudgeted
   new tela — mirroring Fase 10's own precedent of extending an existing tela (8) rather than
   inventing one outside the budget. M10-4 (feature flags) is delivered as a sub-section of tela 28
   (`/platform`), since "which modules can this organization see" is exactly the kind of
   platform-staff, cross-organization decision tela 28 already owns per `architecture.md` §10's own
   "habilitar módulos conforme o plano contratado do cliente."
3. **Tela 20 = relatório gerencial/executivo; tela 21 = relatório técnico/auditoria.** Both backed
   by the same `app/reporting/` package and the same three export formats; the split is which
   `ReportLine`s each report type includes, not a different code path. `GET /reports/executive`
   (tela 20) mirrors `GET /dashboard/executive`'s own ranking + totals, adding
   `savings_measurements`-derived verified-savings totals (Fase 9). `GET /reports/technical`
   (tela 21) lists audited bills, open/resolved anomalies, and a thin audit-log summary for the
   selected period — the "técnico" and "auditoria" report types from the backlog's own wording
   ("Relatórios gerenciais/**técnicos/auditoria**") are one combined screen/endpoint with a
   `report_type` query parameter (`technical`|`audit`) selecting which subset of lines to include,
   not three separate screens for three separate types; this mirrors M7-2's own backlog text
   grouping "técnicos/auditoria" together, distinct from "gerenciais."
4. **Every `ReportLine` (`app/reporting/report_builder.py`) carries `source_table` and
   `source_ids: list[str]`, never just a number.** This is the literal mechanism satisfying
   Jornada 5's own acceptance criterion ("todo número do relatório executivo é rastreável até uma
   linha em `energy_bills`, `meter_readings` ou `savings_measurements`") — a `ReportLine` with an
   empty `source_ids` list can never be constructed from real data (every builder function derives
   it from the rows it was given, never fabricates a placeholder), and every export format
   (CSV/XLSX/PDF) renders `source_table`/`source_ids` as its own column/row, not metadata hidden
   from the reader.
5. **Export libraries: `openpyxl` for XLSX, `reportlab` for PDF, stdlib `csv` for CSV** — a
   concrete infrastructure pick this plan documents in **ADR-0026** (Task 24), the same shape as
   ADR-0006 picking local file storage. Both are mature, widely used, pure-Python-installable
   libraries with no system dependency (unlike e.g. `wkhtmltopdf`), consistent with this
   codebase's "no new infra negotiation when a stdlib-adjacent library will do" precedent.
6. **M7-3's comparability rule is exact `sites.type` equality, nothing fuzzier.** "Perfil de
   ocupação compatível" (backlog's own wording) is operationalized as: both sites must share the
   same `type`, AND both must have a non-null, non-empty `occupancy_profile` jsonb — two sites of
   the same `type` but with no occupancy profile recorded are reported as `"not_comparable"` with
   an explicit reason, never silently compared anyway. No numeric occupancy-profile normalization
   (e.g. "0.8 occupants/m² is comparable to 40 occupants per floor") is attempted in V1 — documented
   as an explicit, narrower-than-prose scope boundary in **ADR-0026**, the same shape ADR-0014 used
   for peak demand.
7. **Notification muting is a read-time filter on `GET /notifications`, never a write-time
   suppression.** `notification_preferences.muted_severities` (a `text[]` column) is consulted only
   by the list route's own `WHERE severity NOT IN (...)` clause (opt-out via `?include_muted=true`);
   every notification-writing job/route in this codebase (`action_plan_overdue`,
   `integration_polling`, the new `notification_escalation`) is completely unaware preferences
   exist and always writes exactly as before. This keeps M9-2's escalation (which ages
   `status='sent'` rows regardless of any user's display preference) fully independent of M9-1's
   muting — a user who mutes `low` still gets escalated on an unacknowledged `critical`, because
   escalation never looks at `notification_preferences` at all. Documented in **ADR-0024**.
8. **Muting `critical` requires `confirm_critical_mute: true` in the same request; it is allowed,
   not forbidden, once explicitly confirmed.** The backlog's own wording ("nunca... sem confirmação
   explícita") is a confirmation requirement, not an absolute prohibition — `PATCH
   /notification-preferences` rejects a request that adds `'critical'` to `muted_severities`
   without `confirm_critical_mute: true` (422, `app/analytics/notification_mute.py`'s own pure
   `validate_mute_request` function decides this, DB-free and unit tested), and accepts it with the
   flag set. `low` never requires this flag. `warning` is treated like `low` (no confirmation) —
   the backlog only names `low`/`critical` explicitly; `warning` sits closer to `low` on the
   severity scale than to `critical`, and nothing in the backlog singles it out for extra friction.
9. **The email stand-in is a dev-mode, clearly-labeled, non-real send — `LogEmailSender`, not a
   silent no-op and not real SMTP.** Mirrors ADR-0006's `LocalFileStorage` precedent exactly: an
   `EmailSender` ABC (`app/notifications/email_sender.py`) with one V1 implementation that writes a
   structured log line (`logging.getLogger("voltai.email_stub")`) and appends to an in-process
   list (`LogEmailSender.sent`, inspectable by tests) — never silently discards, never pretends to
   be a real provider. Documented in **ADR-0024**, which formally supersedes ADR-0017's "no email
   send in this phase" stance (ADR-0017's own "Revisit when" section names this exact phase).
   Choosing a real SMTP/transactional-email provider (SendGrid/SES/etc.) remains the client's
   infrastructure decision, unchanged from ADR-0017's reasoning — this plan ships the swappable
   interface boundary, not a provider pick.
10. **Only `critical`-severity notifications ever get an email-channel row, and only one producer
    is retrofitted to use it in this phase: `integration_polling.py`'s `integration_down`
    notification** — the only code in this entire codebase that writes a `severity='critical'`
    notification today (verified live: `action_plan_overdue.py` writes `severity='warning'`; no
    other job writes to `notifications` at all). `app/notifications/dispatch.py::notify_critical`
    is written as a small, reusable helper precisely so a *future* critical-notification producer
    (e.g. a future anomaly-severity-driven alert) can reuse it without new design work, but this
    plan only wires it into the one producer that exists today — documented scope boundary, not an
    oversight.
11. **Escalation's "hierarquia superior" is operationalized as the organization's `org_admin`
    population**, mirroring Fase 10's own Assumption 4 (`integration_down` notifying every active
    `org_admin` membership) exactly — there is no manager/reports-to column anywhere in
    `data-model.md`. Among possibly-multiple `org_admin` memberships, the one with the earliest
    `joined_at` is chosen deterministically (never an arbitrary/unordered pick). Documented in
    **ADR-0025**.
12. **`ESCALATION_AFTER_HOURS = 4`**, a documented, revisable "round number" (ADR-0010's own
    philosophy), distinct from Fase 10's 15-minute heartbeat threshold and Fase 8's daily overdue
    check — critical notifications warrant a faster backstop than either. Documented in
    **ADR-0025**.
13. **Escalation is idempotent via a pure state transition**, Fase 8's own precedent, not Fase
    10's dedup-by-existence-check: once a notification's `status` flips from `'sent'` to
    `'escalated'` inside a run, it no longer matches the job's own `WHERE status = 'sent'` clause on
    a later run — no duplicate escalation notification is possible without a separate existence
    check. This works here (unlike Fase 10's `integration_down`) because escalation is a one-time
    event per original notification, not a recurring "still broken" condition.
14. **Escalating a notification also writes a brand-new `notifications` row addressed to the
    escalated-to user** (the original row's `status`/`escalated_to_user_id` flip alone would be
    invisible to that user's own `GET /notifications`, which filters `WHERE user_id = <self>`).
    This new row needs a `type` value the existing `CHECK` constraint does not yet allow
    (`'anomaly_alert'|'bill_due'|'action_plan_overdue'|'integration_down'|'system'`) — migration
    `0057` additively widens it to also allow `'escalation'`, the same "additive, never narrows an
    already-shipped value" discipline every prior widening migration in this codebase has used.
15. **`feature_flags`'s V1 module-key catalog has exactly ten values**, matching
    `backlog.md`'s own ten module headers verbatim-slugged: `m1_energy_monitor`,
    `m2_bill_intelligence`, `m3_anomaly_detection`, `m4_forecast_engine`,
    `m5_efficiency_manager`, `m6_measurement_verification`, `m7_executive_intelligence`,
    `m8_iot_integration_hub`, `m9_notification_center`, `m10_administration_security`. A row's
    absence for a given `(organization_id, module_key)` pair means **enabled** (fail-open, never
    fail-closed) — every organization created before this phase shipped has zero `feature_flags`
    rows and must keep working exactly as before; only a platform admin's explicit `PATCH` ever
    creates a `disabled` row. Documented in **ADR-0022**.
16. **Feature-flag enforcement is wired end-to-end onto exactly one existing module's routes in
    this phase: `routes_integrations.py` (`module_key='m8_iot_integration_hub'`)** — chosen because
    it is the most recently shipped, most self-contained module (Fase 10), making it the cleanest
    reference implementation. Retrofitting `require_feature_enabled(...)` onto every other route
    module in the codebase is explicitly out of this phase's scope — mechanical, low-risk,
    repetitive work for a later pass, not a new design decision. Documented in **ADR-0022**.
17. **M10-3's cross-organization read uses a second, narrowly-scoped, `BYPASSRLS` database role,
    `voltai_platform`**, exactly as ADR-0004's own "Revisit when" section anticipated. It is used by
    exactly one route module (`routes_platform.py`); every other route in the codebase continues
    to connect as `voltai_app` (`NOBYPASSRLS`) through `tenant_scoped_session`/`get_db_for_session`,
    unchanged. Documented in **ADR-0023**.
18. **A new system role, `platform_admin` (`organization_id IS NULL`, `is_system_role=True`), is
    granted exactly two permissions — `platform.read`, `platform.manage` — and nothing else: no
    `dashboard.read`, no `sites.read`, nothing any of the four existing client roles have.** This is
    a deliberate defense-in-depth property, not just the literal acceptance criterion: even if a
    platform-admin session somehow reached a client-facing route, `require_permission(...)` would
    reject it, because `platform_admin` simply never has any client permission granted. The literal
    acceptance criterion ("nenhum papel de organização cliente consegue ver dados de outra
    organização a partir desta tela") is satisfied the other way around — `platform.read`/
    `platform.manage` are never granted to `org_admin`/`facility_manager`/`auditor`/
    `executive_viewer`, so a client-org admin hitting `routes_platform.py` gets 403.
19. **A dedicated "VoltAI Platform" organization row (`organizations.is_platform = true`, a new
    additive boolean column) holds every `platform_admin` membership.** This reuses the existing
    login/session mechanism with zero new code: `POST /auth/session` already resolves a user's
    first active membership and stores its `organization_id` in the session; a platform-staff user
    simply has their one membership in this dedicated organization, so `session["organization_id"]`
    naturally resolves to the platform org, and `require_permission("platform.read")` resolves
    permissions for `(user_id, platform_org_id)` through the exact same `load_permission_codes`
    path every other permission check already uses. V1 assumes a platform-staff user holds exactly
    one membership (in the platform org only) — pre-existing login code already only ever reads the
    *first* active membership for any user (no "choose organization" step exists anywhere in this
    codebase yet, a Fase 2 gap this phase does not fix), so this is not a new limitation.
20. **`organizations.retention_policy jsonb` (additive migration `0058`) stores whatever shape the
    client eventually needs** (`data-model.md`'s own spec names the column but no internal shape);
    V1's own `PATCH /organizations/me` accepts it as an opaque `dict` with no validation beyond
    "is valid JSON," mirroring `integrations.config`'s own "shape is this plan's own design, stored
    as-is" precedent (ADR-0020's Assumption 7 equivalent). No ADR dedicated to this single column —
    it is a one-line addition alongside the much larger `is_platform` decision in the same
    migration/task.
21. **Tela 25 ("Gestão de equipes e permissões") is read-only for the permission catalog and
    reuses the existing membership-role-assignment mechanism for the one mutation it needs.** V1
    has no custom per-organization roles (`SYSTEM_ROLES` remain global, `organization_id IS NULL`,
    unchanged since Fase 2) — `GET /roles` lets an `org_admin` see each of the four system roles'
    full permission set (read-only catalog view), and changing a user's role is just
    `PATCH /memberships/{id}` (Task 39), already covered. Creating a new custom role is out of V1
    scope, the same "no custom X in V1" shape ADR-0020 used for `integrations.type`. No dedicated
    ADR — this is a direct, mechanical reading of the backlog's own M10-1 text ("papéis/
    permissões"), not a judgment call large enough to need one.
22. **`audit_logs.read` is granted to `org_admin` and `auditor` only** (not
    `facility_manager`/`executive_viewer`) — the activity audit trail is security-adjacent
    administration, the same reasoning ADR-0020 used to restrict `integrations.manage` to
    `org_admin` alone, extended here to also include `auditor` since reviewing activity history is
    literally that role's job per `user-journeys.md`'s own role list.
23. **`reports.read`/`reports.export`/`benchmarking.read`/`notification_preferences.manage` are
    granted to all four existing system roles** — these are self-service/viewing capabilities (the
    same broad-grant precedent `dashboard.read`/`notifications.read` already established), not
    administration-and-security-adjacent like `integrations.manage`/`audit_logs.read`/
    `organizations.manage`/`roles.read` (all four of which are `org_admin`-only, consistent with
    that same precedent).
24. **Migration/ADR numbering:** seven new migrations (`0053`–`0059`, listed per-task below); five
    new ADRs — `ADR-0022` (feature flags V1 scope + reference-enforcement boundary), `ADR-0023`
    (platform admin cross-org role scope), `ADR-0024` (notification preferences, muting semantics,
    and the email stand-in), `ADR-0025` (escalation V1: hierarchy, threshold, idempotency, new
    notification type), `ADR-0026` (reports & benchmarking V1 scope: formats, traceability,
    comparability rule).

---

# Part A — Permissions, roles, and new tables (migrations + RLS) + the platform role

### Task 1: Extend the permission catalog and system roles for Fase 11

**Files:**
- Modify: `backend/app/seed.py`
- Test: `backend/tests/integration/test_seed_fase11_permissions.py`

**Step 1: Write the failing test**
```python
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


NEW_CODES = [
    "reports.read", "reports.export", "benchmarking.read",
    "notification_preferences.manage", "audit_logs.read", "organizations.manage",
    "roles.read", "platform.read", "platform.manage",
]

BROAD_CODES = ["reports.read", "reports.export", "benchmarking.read",
               "notification_preferences.manage"]
ORG_ADMIN_ONLY_CODES = ["audit_logs.read", "organizations.manage", "roles.read"]


@pytest.mark.asyncio
async def test_all_fase11_permission_codes_exist_in_the_catalog():
    async with AsyncSessionLocal() as session:
        await seed_permissions_and_system_roles(session)
        await session.commit()
        for code in NEW_CODES:
            perm = (await session.execute(
                select(Permission).where(Permission.code == code))).scalar_one_or_none()
            assert perm is not None, f"{code} must be in PERMISSION_CATALOG"


@pytest.mark.asyncio
async def test_broad_codes_are_granted_to_every_client_role():
    async with AsyncSessionLocal() as session:
        await seed_permissions_and_system_roles(session)
        await session.commit()
        for role_name in ("org_admin", "facility_manager", "auditor", "executive_viewer"):
            codes = await _granted_codes(session, role_name)
            for code in BROAD_CODES:
                assert code in codes, f"{role_name} must have {code}"


@pytest.mark.asyncio
async def test_org_admin_only_codes_are_restricted():
    async with AsyncSessionLocal() as session:
        await seed_permissions_and_system_roles(session)
        await session.commit()
        admin_codes = await _granted_codes(session, "org_admin")
        for code in ORG_ADMIN_ONLY_CODES:
            assert code in admin_codes
        for role_name in ("facility_manager", "executive_viewer"):
            codes = await _granted_codes(session, role_name)
            for code in ORG_ADMIN_ONLY_CODES:
                assert code not in codes, f"{role_name} must NOT have {code}"


@pytest.mark.asyncio
async def test_audit_logs_read_is_also_granted_to_auditor():
    async with AsyncSessionLocal() as session:
        await seed_permissions_and_system_roles(session)
        await session.commit()
        codes = await _granted_codes(session, "auditor")
        assert "audit_logs.read" in codes


@pytest.mark.asyncio
async def test_platform_admin_role_exists_with_exactly_two_permissions_and_no_client_permissions():
    async with AsyncSessionLocal() as session:
        await seed_permissions_and_system_roles(session)
        await session.commit()
        codes = set(await _granted_codes(session, "platform_admin"))
        assert codes == {"platform.read", "platform.manage"}
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_seed_fase11_permissions.py -x`
Expected: FAIL — `platform_admin` role not found / `reports.read` not in catalog.

**Step 3: Write minimal implementation**

In `backend/app/seed.py`, append to `PERMISSION_CATALOG`:
```python
    ("reports.read", "View executive/technical/audit reports"),
    ("reports.export", "Export a report as PDF, XLSX or CSV"),
    ("benchmarking.read", "View internal benchmarking between comparable units"),
    ("notification_preferences.manage", "View and change your own notification mute preferences"),
    ("audit_logs.read", "Search the organization's activity audit trail"),
    ("organizations.manage", "View and update organization-wide settings"),
    ("roles.read", "View the system roles and their permission catalog"),
    ("platform.read", "View cross-organization platform administration data"),
    ("platform.manage", "Manage cross-organization feature flags"),
```

Extend each client role's list in `SYSTEM_ROLES`:
```python
    "org_admin": [... existing ..., "reports.read", "reports.export", "benchmarking.read",
                  "notification_preferences.manage", "audit_logs.read", "organizations.manage",
                  "roles.read"],
    "facility_manager": [... existing ..., "reports.read", "reports.export", "benchmarking.read",
                          "notification_preferences.manage"],
    "auditor": [... existing ..., "reports.read", "reports.export", "benchmarking.read",
                "notification_preferences.manage", "audit_logs.read"],
    "executive_viewer": [... existing ..., "reports.read", "reports.export", "benchmarking.read",
                          "notification_preferences.manage"],
    "platform_admin": ["platform.read", "platform.manage"],
```
(`platform_admin` is a brand-new key in the `SYSTEM_ROLES` dict — `_get_or_create_system_role`
already handles any new role name with no further change needed.)

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/integration/test_seed_fase11_permissions.py -x`
Expected: PASS

**Step 5: Commit**
`git add backend/app/seed.py backend/tests/integration/test_seed_fase11_permissions.py && git commit -m "feat: add Fase 11 permission catalog and platform_admin system role"`

---

### Task 2: `NotificationPreference` model

**Files:**
- Create: `backend/app/models/notification_preference.py`
- Modify: `backend/app/models/__init__.py`
- Test: `backend/tests/test_models_notification_preference.py`

**Step 1: Write the failing test**
```python
def test_notification_preference_table_has_expected_columns_and_constraints():
    from app.models.notification_preference import NotificationPreference
    cols = {c.name for c in NotificationPreference.__table__.columns}
    assert {"id", "organization_id", "user_id", "muted_severities",
            "created_at", "updated_at"} <= cols
    assert NotificationPreference.__table__.c.organization_id.nullable is False
    assert NotificationPreference.__table__.c.user_id.nullable is False
    pk_cols = list(NotificationPreference.__table__.primary_key.columns)
    assert len(pk_cols) == 1 and pk_cols[0].name == "id"
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/test_models_notification_preference.py -x`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.models.notification_preference'`

**Step 3: Write minimal implementation**
```python
# backend/app/models/notification_preference.py
import uuid
from datetime import datetime
from sqlalchemy import ARRAY, DateTime, ForeignKey, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column
from app.models.base import Base


class NotificationPreference(Base):
    """M9-1: per-user severity muting. `muted_severities` is consulted only at read time by
    `GET /notifications` (ADR-0024) -- no notification-writing job/route ever looks at this
    table, so muting can never silently suppress M9-2's escalation safety net."""
    __tablename__ = "notification_preferences"
    __table_args__ = (
        UniqueConstraint("organization_id", "user_id", name="uq_notification_preferences_org_user"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True,
                                           server_default=func.gen_random_uuid())
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    muted_severities: Mapped[list[str]] = mapped_column(
        ARRAY(Text), nullable=False, server_default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                  server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                  server_default=func.now(),
                                                  onupdate=func.now(), nullable=False)
```
Add to `backend/app/models/__init__.py`:
```python
from app.models.notification_preference import NotificationPreference  # noqa: F401
```

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/test_models_notification_preference.py -x`
Expected: PASS

**Step 5: Commit**
`git add backend/app/models/notification_preference.py backend/app/models/__init__.py backend/tests/test_models_notification_preference.py && git commit -m "feat: add NotificationPreference model"`

---

### Task 3: `notification_preferences` migration (create)

**Files:**
- Create: `backend/migrations/versions/0053_create_notification_preferences.py`
- Test: `backend/tests/integration/test_migration_notification_preferences.py`

**Step 1: Write the failing test**
```python
import uuid
import pytest
from sqlalchemy import text
from app.db import engine


async def _org(conn) -> str:
    return (await conn.execute(text(
        f"INSERT INTO organizations (name) VALUES ('NotifPref Migration Org {uuid.uuid4()}') "
        "RETURNING id"))).scalar()


async def _user(conn, suffix) -> str:
    return (await conn.execute(text(
        f"INSERT INTO users (email) VALUES ('notifpref-{suffix}@test.local') RETURNING id"
    ))).scalar()


@pytest.mark.asyncio
async def test_notification_preferences_accepts_a_valid_row_with_defaults():
    async with engine.begin() as conn:
        suffix = uuid.uuid4()
        org_id = await _org(conn)
        user_id = await _user(conn, suffix)
        row = (await conn.execute(text(
            "INSERT INTO notification_preferences (organization_id, user_id) "
            "VALUES (:o, :u) RETURNING muted_severities"),
            {"o": org_id, "u": user_id})).one()
        assert row.muted_severities == []


@pytest.mark.asyncio
async def test_notification_preferences_enforces_one_row_per_org_and_user():
    async with engine.begin() as conn:
        suffix = uuid.uuid4()
        org_id = await _org(conn)
        user_id = await _user(conn, suffix)
        await conn.execute(text(
            "INSERT INTO notification_preferences (organization_id, user_id) VALUES (:o, :u)"),
            {"o": org_id, "u": user_id})
        with pytest.raises(Exception):
            await conn.execute(text(
                "INSERT INTO notification_preferences (organization_id, user_id) VALUES (:o, :u)"),
                {"o": org_id, "u": user_id})
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_migration_notification_preferences.py -x`
Expected: FAIL — `relation "notification_preferences" does not exist`

**Step 3: Write minimal implementation**
```python
# backend/migrations/versions/0053_create_notification_preferences.py
"""create notification_preferences"""
from alembic import op
import sqlalchemy as sa

revision = "0053"
down_revision = "0052"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "notification_preferences",
        sa.Column("id", sa.dialects.postgresql.UUID(as_uuid=True), primary_key=True,
                   server_default=sa.text("gen_random_uuid()")),
        sa.Column("organization_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("user_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("users.id"), nullable=False),
        sa.Column("muted_severities", sa.ARRAY(sa.Text), nullable=False, server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                   server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False,
                   server_default=sa.text("now()")),
        sa.UniqueConstraint("organization_id", "user_id",
                             name="uq_notification_preferences_org_user"),
    )


def downgrade() -> None:
    op.drop_table("notification_preferences")
```

**Step 4: Run test to verify it passes**
Run: `cd backend && alembic upgrade head && pytest tests/integration/test_migration_notification_preferences.py -x`
Expected: PASS

**Step 5: Commit**
`git add backend/migrations/versions/0053_create_notification_preferences.py backend/tests/integration/test_migration_notification_preferences.py && git commit -m "feat: add notification_preferences table"`

---

### Task 4: `notification_preferences` RLS

**Files:**
- Create: `backend/migrations/versions/0054_rls_notification_preferences.py`
- Test: `backend/tests/integration/test_rls_notification_preferences.py`

**Step 1: Write the failing test**
```python
import uuid
import pytest
from sqlalchemy import text
from app.db import tenant_scoped_session


@pytest.mark.asyncio
async def test_org_a_cannot_read_org_b_notification_preference():
    suffix = uuid.uuid4()
    async for session in tenant_scoped_session(None):
        rows = (await session.execute(text(
            "INSERT INTO organizations (name) VALUES "
            f"('NotifPref Iso A {suffix}'), ('NotifPref Iso B {suffix}') RETURNING id, name"
        ))).all()
        await session.commit()
    by_name = {name: str(oid) for oid, name in rows}
    org_a_id, org_b_id = by_name[f"NotifPref Iso A {suffix}"], by_name[f"NotifPref Iso B {suffix}"]

    async for session in tenant_scoped_session(org_a_id):
        user_id = (await session.execute(text(
            f"INSERT INTO users (email) VALUES ('notifpref-iso-{suffix}@test.local') RETURNING id"
        ))).scalar()
        pref_id = (await session.execute(text(
            "INSERT INTO notification_preferences (organization_id, user_id) "
            "VALUES (:o, :u) RETURNING id"), {"o": org_a_id, "u": user_id})).scalar()
        await session.commit()

    async for session in tenant_scoped_session(org_b_id):
        result = await session.execute(
            text("SELECT id FROM notification_preferences WHERE id = :i"), {"i": pref_id})
        assert result.first() is None
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_rls_notification_preferences.py -x`
Expected: FAIL — row is visible cross-org (no RLS policy yet).

**Step 3: Write minimal implementation**
```python
# backend/migrations/versions/0054_rls_notification_preferences.py
"""enable row-level security on notification_preferences"""
from alembic import op

revision = "0054"
down_revision = "0053"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE notification_preferences ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE notification_preferences FORCE ROW LEVEL SECURITY")
    op.execute("""
        CREATE POLICY notification_preferences_isolation ON notification_preferences
        USING (organization_id = NULLIF(current_setting('app.current_org', true), '')::uuid)
    """)


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS notification_preferences_isolation ON notification_preferences")
    op.execute("ALTER TABLE notification_preferences DISABLE ROW LEVEL SECURITY")
```

**Step 4: Run test to verify it passes**
Run: `cd backend && alembic upgrade head && pytest tests/integration/test_rls_notification_preferences.py -x`
Expected: PASS

**Step 5: Commit**
`git add backend/migrations/versions/0054_rls_notification_preferences.py backend/tests/integration/test_rls_notification_preferences.py && git commit -m "feat: enable RLS on notification_preferences"`

---

### Task 5: Audit-exclude coverage for `NotificationPreference`

**Files:**
- Test: `backend/tests/test_audit_exclude_coverage_m11.py`

**Step 1: Write the failing test**
```python
def test_notification_preference_model_has_a_single_id_primary_key_and_is_not_audit_excluded():
    from app.audit.interceptor import AUDITED_EXCLUDE
    from app.models.notification_preference import NotificationPreference

    pk_cols = list(NotificationPreference.__table__.primary_key.columns)
    assert len(pk_cols) == 1 and pk_cols[0].name == "id"
    assert NotificationPreference not in AUDITED_EXCLUDE
```
(This test is extended with `FeatureFlag` in Task 9, below — written here first for
`NotificationPreference` alone, since `FeatureFlag` does not exist yet.)

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/test_audit_exclude_coverage_m11.py -x`
Expected: PASS already (this is a pure assertion against code from Task 2; included here as its
own bite-sized task per this codebase's own Fase 10 precedent of a dedicated audit-coverage test
per phase — if it unexpectedly fails, `NotificationPreference` was wrongly added to
`AUDITED_EXCLUDE` somewhere).

**Step 3: Write minimal implementation**
No production code change needed — this task only asserts an already-true fact, guarding against
regression.

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/test_audit_exclude_coverage_m11.py -x`
Expected: PASS

**Step 5: Commit**
`git add backend/tests/test_audit_exclude_coverage_m11.py && git commit -m "test: guard NotificationPreference against accidental audit exclusion"`

---

### Task 6: `FeatureFlag` model

**Files:**
- Create: `backend/app/models/feature_flag.py`
- Modify: `backend/app/models/__init__.py`
- Test: `backend/tests/test_models_feature_flag.py`

**Step 1: Write the failing test**
```python
MODULE_KEYS = {
    "m1_energy_monitor", "m2_bill_intelligence", "m3_anomaly_detection", "m4_forecast_engine",
    "m5_efficiency_manager", "m6_measurement_verification", "m7_executive_intelligence",
    "m8_iot_integration_hub", "m9_notification_center", "m10_administration_security",
}


def test_feature_flag_table_has_expected_columns_and_constraints():
    from app.models.feature_flag import FeatureFlag
    cols = {c.name for c in FeatureFlag.__table__.columns}
    assert {"id", "organization_id", "module_key", "enabled", "created_at", "updated_at"} <= cols
    assert FeatureFlag.__table__.c.organization_id.nullable is False
    assert FeatureFlag.__table__.c.module_key.nullable is False
    assert FeatureFlag.__table__.c.enabled.nullable is False
    constraint_names = {c.name for c in FeatureFlag.__table__.constraints}
    assert "ck_feature_flags_module_key" in constraint_names
    ck = next(c for c in FeatureFlag.__table__.constraints
              if c.name == "ck_feature_flags_module_key")
    for key in MODULE_KEYS:
        assert key in str(ck.sqltext)
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/test_models_feature_flag.py -x`
Expected: FAIL — module not found.

**Step 3: Write minimal implementation**
```python
# backend/app/models/feature_flag.py
import uuid
from datetime import datetime
from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column
from app.models.base import Base

MODULE_KEYS = (
    "m1_energy_monitor", "m2_bill_intelligence", "m3_anomaly_detection", "m4_forecast_engine",
    "m5_efficiency_manager", "m6_measurement_verification", "m7_executive_intelligence",
    "m8_iot_integration_hub", "m9_notification_center", "m10_administration_security",
)


class FeatureFlag(Base):
    """M10-4: per-organization module enablement (ADR-0022). Absence of a row for a given
    (organization_id, module_key) means ENABLED (fail-open) -- every pre-existing organization
    has zero rows here and must keep working exactly as before."""
    __tablename__ = "feature_flags"
    __table_args__ = (
        CheckConstraint("module_key IN (" + ",".join(f"'{k}'" for k in MODULE_KEYS) + ")",
                         name="ck_feature_flags_module_key"),
        UniqueConstraint("organization_id", "module_key", name="uq_feature_flags_org_module"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True,
                                           server_default=func.gen_random_uuid())
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False)
    module_key: Mapped[str] = mapped_column(nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                  server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                  server_default=func.now(),
                                                  onupdate=func.now(), nullable=False)
```
Add to `backend/app/models/__init__.py`:
```python
from app.models.feature_flag import FeatureFlag  # noqa: F401
```

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/test_models_feature_flag.py -x`
Expected: PASS

**Step 5: Commit**
`git add backend/app/models/feature_flag.py backend/app/models/__init__.py backend/tests/test_models_feature_flag.py && git commit -m "feat: add FeatureFlag model"`

---

### Task 7: `feature_flags` migration (create)

**Files:**
- Create: `backend/migrations/versions/0055_create_feature_flags.py`
- Test: `backend/tests/integration/test_migration_feature_flags.py`

**Step 1: Write the failing test**
```python
import uuid
import pytest
from sqlalchemy import text
from app.db import engine


async def _org(conn) -> str:
    return (await conn.execute(text(
        f"INSERT INTO organizations (name) VALUES ('FeatureFlag Migration Org {uuid.uuid4()}') "
        "RETURNING id"))).scalar()


@pytest.mark.asyncio
async def test_feature_flags_accepts_a_valid_row_defaulting_to_enabled():
    async with engine.begin() as conn:
        org_id = await _org(conn)
        row = (await conn.execute(text(
            "INSERT INTO feature_flags (organization_id, module_key) "
            "VALUES (:o, 'm8_iot_integration_hub') RETURNING enabled"),
            {"o": org_id})).one()
        assert row.enabled is True


@pytest.mark.asyncio
async def test_feature_flags_rejects_an_unknown_module_key():
    async with engine.begin() as conn:
        org_id = await _org(conn)
        with pytest.raises(Exception):
            await conn.execute(text(
                "INSERT INTO feature_flags (organization_id, module_key) VALUES (:o, 'bogus')"),
                {"o": org_id})


@pytest.mark.asyncio
async def test_feature_flags_enforces_one_row_per_org_and_module():
    async with engine.begin() as conn:
        org_id = await _org(conn)
        await conn.execute(text(
            "INSERT INTO feature_flags (organization_id, module_key) "
            "VALUES (:o, 'm9_notification_center')"), {"o": org_id})
        with pytest.raises(Exception):
            await conn.execute(text(
                "INSERT INTO feature_flags (organization_id, module_key) "
                "VALUES (:o, 'm9_notification_center')"), {"o": org_id})
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_migration_feature_flags.py -x`
Expected: FAIL — `relation "feature_flags" does not exist`

**Step 3: Write minimal implementation**
```python
# backend/migrations/versions/0055_create_feature_flags.py
"""create feature_flags"""
from alembic import op
import sqlalchemy as sa
from app.models.feature_flag import MODULE_KEYS

revision = "0055"
down_revision = "0054"
branch_labels = None
depends_on = None


def upgrade() -> None:
    module_key_check = "module_key IN (" + ",".join(f"'{k}'" for k in MODULE_KEYS) + ")"
    op.create_table(
        "feature_flags",
        sa.Column("id", sa.dialects.postgresql.UUID(as_uuid=True), primary_key=True,
                   server_default=sa.text("gen_random_uuid()")),
        sa.Column("organization_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("module_key", sa.Text, nullable=False),
        sa.Column("enabled", sa.Boolean, nullable=False, server_default="true"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                   server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False,
                   server_default=sa.text("now()")),
        sa.CheckConstraint(module_key_check, name="ck_feature_flags_module_key"),
        sa.UniqueConstraint("organization_id", "module_key", name="uq_feature_flags_org_module"),
    )


def downgrade() -> None:
    op.drop_table("feature_flags")
```

**Step 4: Run test to verify it passes**
Run: `cd backend && alembic upgrade head && pytest tests/integration/test_migration_feature_flags.py -x`
Expected: PASS

**Step 5: Commit**
`git add backend/migrations/versions/0055_create_feature_flags.py backend/tests/integration/test_migration_feature_flags.py && git commit -m "feat: add feature_flags table"`

---

### Task 8: `feature_flags` RLS

**Files:**
- Create: `backend/migrations/versions/0056_rls_feature_flags.py`
- Test: `backend/tests/integration/test_rls_feature_flags.py`

**Step 1: Write the failing test**
```python
import uuid
import pytest
from sqlalchemy import text
from app.db import tenant_scoped_session


@pytest.mark.asyncio
async def test_org_a_cannot_read_org_b_feature_flag():
    suffix = uuid.uuid4()
    async for session in tenant_scoped_session(None):
        rows = (await session.execute(text(
            "INSERT INTO organizations (name) VALUES "
            f"('FeatureFlag Iso A {suffix}'), ('FeatureFlag Iso B {suffix}') RETURNING id, name"
        ))).all()
        await session.commit()
    by_name = {name: str(oid) for oid, name in rows}
    org_a_id = by_name[f"FeatureFlag Iso A {suffix}"]
    org_b_id = by_name[f"FeatureFlag Iso B {suffix}"]

    async for session in tenant_scoped_session(org_a_id):
        flag_id = (await session.execute(text(
            "INSERT INTO feature_flags (organization_id, module_key, enabled) "
            "VALUES (:o, 'm8_iot_integration_hub', false) RETURNING id"),
            {"o": org_a_id})).scalar()
        await session.commit()

    async for session in tenant_scoped_session(org_b_id):
        result = await session.execute(text("SELECT id FROM feature_flags WHERE id = :i"),
                                         {"i": flag_id})
        assert result.first() is None
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_rls_feature_flags.py -x`
Expected: FAIL — row visible cross-org.

**Step 3: Write minimal implementation**
```python
# backend/migrations/versions/0056_rls_feature_flags.py
"""enable row-level security on feature_flags"""
from alembic import op

revision = "0056"
down_revision = "0055"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE feature_flags ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE feature_flags FORCE ROW LEVEL SECURITY")
    op.execute("""
        CREATE POLICY feature_flags_isolation ON feature_flags
        USING (organization_id = NULLIF(current_setting('app.current_org', true), '')::uuid)
    """)


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS feature_flags_isolation ON feature_flags")
    op.execute("ALTER TABLE feature_flags DISABLE ROW LEVEL SECURITY")
```
Note: `voltai_platform` (Task 13) is `BYPASSRLS`, so this single policy is all that is ever needed
— no special-casing for the platform role inside the policy SQL itself.

**Step 4: Run test to verify it passes**
Run: `cd backend && alembic upgrade head && pytest tests/integration/test_rls_feature_flags.py -x`
Expected: PASS

**Step 5: Commit**
`git add backend/migrations/versions/0056_rls_feature_flags.py backend/tests/integration/test_rls_feature_flags.py && git commit -m "feat: enable RLS on feature_flags"`

---

### Task 9: Audit-exclude coverage for `FeatureFlag`

**Files:**
- Modify: `backend/tests/test_audit_exclude_coverage_m11.py`

**Step 1: Write the failing test**
Append to the file created in Task 5:
```python
def test_feature_flag_model_has_a_single_id_primary_key_and_is_not_audit_excluded():
    from app.audit.interceptor import AUDITED_EXCLUDE
    from app.models.feature_flag import FeatureFlag

    pk_cols = list(FeatureFlag.__table__.primary_key.columns)
    assert len(pk_cols) == 1 and pk_cols[0].name == "id"
    assert FeatureFlag not in AUDITED_EXCLUDE
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/test_audit_exclude_coverage_m11.py -x`
Expected: PASS already (same reasoning as Task 5) — a true regression guard, not a currently-red
test.

**Step 3: Write minimal implementation**
None needed.

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/test_audit_exclude_coverage_m11.py -x`
Expected: PASS

**Step 5: Commit**
`git add backend/tests/test_audit_exclude_coverage_m11.py && git commit -m "test: guard FeatureFlag against accidental audit exclusion"`

---

### Task 10: Widen `notifications.type` to allow `'escalation'`

**Files:**
- Create: `backend/migrations/versions/0057_widen_notifications_type_for_escalation.py`
- Modify: `backend/app/models/notification.py`
- Test: `backend/tests/integration/test_migration_notifications_type_widen.py`

**Step 1: Write the failing test**
```python
import uuid
import pytest
from sqlalchemy import text
from app.db import engine


@pytest.mark.asyncio
async def test_notifications_accepts_the_new_escalation_type():
    async with engine.begin() as conn:
        suffix = uuid.uuid4()
        org_id = (await conn.execute(text(
            f"INSERT INTO organizations (name) VALUES ('Escalation Widen Org {suffix}') "
            "RETURNING id"))).scalar()
        user_id = (await conn.execute(text(
            f"INSERT INTO users (email) VALUES ('escalation-widen-{suffix}@test.local') "
            "RETURNING id"))).scalar()
        row = (await conn.execute(text(
            "INSERT INTO notifications (organization_id, user_id, type, severity, title, body) "
            "VALUES (:o, :u, 'escalation', 'critical', 't', 'b') RETURNING type"),
            {"o": org_id, "u": user_id})).one()
        assert row.type == "escalation"


@pytest.mark.asyncio
async def test_notifications_still_rejects_an_unknown_type():
    async with engine.begin() as conn:
        suffix = uuid.uuid4()
        org_id = (await conn.execute(text(
            f"INSERT INTO organizations (name) VALUES ('Escalation Widen Org2 {suffix}') "
            "RETURNING id"))).scalar()
        user_id = (await conn.execute(text(
            f"INSERT INTO users (email) VALUES ('escalation-widen2-{suffix}@test.local') "
            "RETURNING id"))).scalar()
        with pytest.raises(Exception):
            await conn.execute(text(
                "INSERT INTO notifications (organization_id, user_id, type, severity, title, "
                "body) VALUES (:o, :u, 'bogus_type', 'critical', 't', 'b')"),
                {"o": org_id, "u": user_id})
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_migration_notifications_type_widen.py -x`
Expected: FAIL — `CheckViolation` on inserting `type='escalation'`.

**Step 3: Write minimal implementation**
```python
# backend/migrations/versions/0057_widen_notifications_type_for_escalation.py
"""widen notifications.type to additionally allow 'escalation' (M9-2)"""
from alembic import op

revision = "0057"
down_revision = "0056"
branch_labels = None
depends_on = None

OLD_TYPES = "'anomaly_alert','bill_due','action_plan_overdue','integration_down','system'"
NEW_TYPES = OLD_TYPES + ",'escalation'"


def upgrade() -> None:
    op.execute("ALTER TABLE notifications DROP CONSTRAINT ck_notifications_type")
    op.execute(f"ALTER TABLE notifications ADD CONSTRAINT ck_notifications_type "
               f"CHECK (type IN ({NEW_TYPES}))")


def downgrade() -> None:
    op.execute("ALTER TABLE notifications DROP CONSTRAINT ck_notifications_type")
    op.execute(f"ALTER TABLE notifications ADD CONSTRAINT ck_notifications_type "
               f"CHECK (type IN ({OLD_TYPES}))")
```
In `backend/app/models/notification.py`, update the `CheckConstraint` text to match:
```python
        CheckConstraint("type IN ('anomaly_alert','bill_due','action_plan_overdue',"
                         "'integration_down','system','escalation')", name="ck_notifications_type"),
```

**Step 4: Run test to verify it passes**
Run: `cd backend && alembic upgrade head && pytest tests/integration/test_migration_notifications_type_widen.py -x`
Expected: PASS

**Step 5: Commit**
`git add backend/migrations/versions/0057_widen_notifications_type_for_escalation.py backend/app/models/notification.py backend/tests/integration/test_migration_notifications_type_widen.py && git commit -m "feat: additively widen notifications.type to allow 'escalation'"`

---

### Task 11: `organizations.retention_policy` and `organizations.is_platform`

**Files:**
- Create: `backend/migrations/versions/0058_add_organizations_retention_policy_and_is_platform.py`
- Modify: `backend/app/models/organization.py`
- Test: `backend/tests/integration/test_migration_organizations_retention_and_platform.py`

**Step 1: Write the failing test**
```python
import uuid
import pytest
from sqlalchemy import text
from app.db import engine


@pytest.mark.asyncio
async def test_organizations_gets_retention_policy_and_is_platform_with_safe_defaults():
    async with engine.begin() as conn:
        org_id = (await conn.execute(text(
            f"INSERT INTO organizations (name) VALUES ('RetentionPlatform Org {uuid.uuid4()}') "
            "RETURNING id"))).scalar()
        row = (await conn.execute(text(
            "SELECT retention_policy, is_platform FROM organizations WHERE id = :i"),
            {"i": org_id})).one()
        assert row.retention_policy == {}
        assert row.is_platform is False


@pytest.mark.asyncio
async def test_organizations_retention_policy_accepts_arbitrary_json():
    async with engine.begin() as conn:
        org_id = (await conn.execute(text(
            f"INSERT INTO organizations (name) VALUES ('RetentionPolicy Org {uuid.uuid4()}') "
            "RETURNING id"))).scalar()
        await conn.execute(text(
            "UPDATE organizations SET retention_policy = '{\"months\": 60}'::jsonb WHERE id = :i"),
            {"i": org_id})
        row = (await conn.execute(text(
            "SELECT retention_policy FROM organizations WHERE id = :i"), {"i": org_id})).one()
        assert row.retention_policy == {"months": 60}
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_migration_organizations_retention_and_platform.py -x`
Expected: FAIL — `column "retention_policy" does not exist`

**Step 3: Write minimal implementation**
```python
# backend/migrations/versions/0058_add_organizations_retention_policy_and_is_platform.py
"""add organizations.retention_policy and organizations.is_platform (additive)"""
from alembic import op
import sqlalchemy as sa

revision = "0058"
down_revision = "0057"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("organizations", sa.Column(
        "retention_policy", sa.dialects.postgresql.JSONB, nullable=False, server_default="{}"))
    op.add_column("organizations", sa.Column(
        "is_platform", sa.Boolean, nullable=False, server_default="false"))


def downgrade() -> None:
    op.drop_column("organizations", "is_platform")
    op.drop_column("organizations", "retention_policy")
```
In `backend/app/models/organization.py`, add:
```python
from sqlalchemy import Boolean
from sqlalchemy.dialects.postgresql import JSONB
# ...
    retention_policy: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default="{}")
    is_platform: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
```

**Step 4: Run test to verify it passes**
Run: `cd backend && alembic upgrade head && pytest tests/integration/test_migration_organizations_retention_and_platform.py -x`
Expected: PASS

**Step 5: Commit**
`git add backend/migrations/versions/0058_add_organizations_retention_policy_and_is_platform.py backend/app/models/organization.py backend/tests/integration/test_migration_organizations_retention_and_platform.py && git commit -m "feat: add organizations.retention_policy and organizations.is_platform"`

---

### Task 12: ADR-0022 (feature flags V1 scope)

**Files:**
- Create: `docs/decisions/ADR-0022-feature-flags-v1-scope-and-reference-enforcement.md`

**Step 1–4: N/A (documentation task, no test).** Write the ADR file directly, then verify by
reading it back.

**Step 5: Write the ADR**
```markdown
# ADR-0022: Feature flags V1 scope — ten-module catalog, fail-open default, one reference-enforced module

**Status:** Accepted
**Context:** M10-4 asks for "gestão de funcionalidades habilitadas (feature flags por
organização)," with its own acceptance criterion: "desabilitar um módulo esconde a navegação e
bloqueia os endpoints correspondentes (defesa em profundidade, não só UI)." No `feature_flags`
table exists anywhere in `data-model.md` or the codebase before this phase. `architecture.md` §10
already names the intended shape: "cada módulo (1–10) tem uma flag própria... avaliada por
organização."
**Decision:**
1. `feature_flags(organization_id, module_key, enabled)` with `module_key` restricted by `CHECK`
   to the ten slugged module names from `backlog.md`'s own module headers
   (`m1_energy_monitor` … `m10_administration_security`).
2. The absence of a row for a given `(organization_id, module_key)` pair means **enabled**
   (fail-open). Every organization created before this phase has zero rows and must keep working
   unchanged — a fail-closed default would silently break every existing organization's access the
   moment this migration ran.
3. End-to-end enforcement (`require_feature_enabled(module_key)`, Task 30) is wired onto exactly
   one existing module's routes in this phase: `routes_integrations.py`
   (`module_key='m8_iot_integration_hub'`), chosen as the most recently shipped, most
   self-contained module. This is the reference pattern; retrofitting the same dependency onto
   every other route module in the codebase is mechanical, low-risk, repetitive work explicitly
   left to a later pass, not a new design decision this phase needs to make.
**Why not enforce it everywhere now:** this codebase has ~18 route modules; wiring a new
dependency onto every route in a single phase, without regression-testing each one individually,
is exactly the kind of broad, mechanical change this codebase's own task-sizing discipline (2–5
minute, single-purpose tasks) argues against doing in one pass. One fully-tested reference module
proves the mechanism; extending it elsewhere carries no new risk once that mechanism exists.
**Consequences:** only `/integrations`'s routes are actually blocked by a disabled flag today;
every other module's routes remain reachable regardless of its own `feature_flags` row's value
until a later phase extends the dependency to them. This is a documented gap, not a silent one —
`GET /platform/feature-flags` still lets a platform admin toggle every module's flag for any
organization (the data model and the admin UI are complete), only the enforcement side is
partial.
**Revisit when:** a later phase (or this one's own Part E, if time allows) retrofits
`require_feature_enabled(...)` onto the remaining nine modules' route modules, one at a time,
each as its own bite-sized task with its own regression test — never as one bulk, untested change.
```

---

### Task 13: `voltai_platform` database role + `platform_scoped_session`

**Files:**
- Create: `backend/migrations/versions/0059_create_platform_role.py`
- Modify: `backend/app/db.py`
- Test: `backend/tests/integration/test_platform_role_bypasses_rls.py`

**Step 1: Write the failing test**
```python
import uuid
import pytest
from sqlalchemy import text
from app.db import tenant_scoped_session, platform_scoped_session


@pytest.mark.asyncio
async def test_platform_scoped_session_sees_rows_across_organizations():
    suffix = uuid.uuid4()
    async for session in tenant_scoped_session(None):
        rows = (await session.execute(text(
            "INSERT INTO organizations (name) VALUES "
            f"('Platform Role Org A {suffix}'), ('Platform Role Org B {suffix}') "
            "RETURNING id, name"))).all()
        await session.commit()
    by_name = {name: str(oid) for oid, name in rows}
    org_a_id = by_name[f"Platform Role Org A {suffix}"]
    org_b_id = by_name[f"Platform Role Org B {suffix}"]

    async for session in tenant_scoped_session(org_a_id):
        await session.execute(text(
            "INSERT INTO feature_flags (organization_id, module_key, enabled) "
            "VALUES (:o, 'm8_iot_integration_hub', false)"), {"o": org_a_id})
        await session.commit()
    async for session in tenant_scoped_session(org_b_id):
        await session.execute(text(
            "INSERT INTO feature_flags (organization_id, module_key, enabled) "
            "VALUES (:o, 'm9_notification_center', false)"), {"o": org_b_id})
        await session.commit()

    async for session in platform_scoped_session():
        result = (await session.execute(text(
            "SELECT organization_id FROM feature_flags WHERE organization_id IN (:a, :b)"),
            {"a": org_a_id, "b": org_b_id})).scalars().all()
        assert {str(r) for r in result} == {org_a_id, org_b_id}
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_platform_role_bypasses_rls.py -x`
Expected: FAIL — `ImportError: cannot import name 'platform_scoped_session'`

**Step 3: Write minimal implementation**
```python
# backend/migrations/versions/0059_create_platform_role.py
"""create narrowly-scoped voltai_platform BYPASSRLS role (ADR-0023, M10-3)"""
from alembic import op

revision = "0059"
down_revision = "0058"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        DO $$
        BEGIN
          IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'voltai_platform') THEN
            CREATE ROLE voltai_platform LOGIN PASSWORD 'voltai_platform' NOSUPERUSER BYPASSRLS;
          END IF;
        END $$;
    """)
    op.execute("GRANT USAGE ON SCHEMA public TO voltai_platform")
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO voltai_platform")
    op.execute(
        "ALTER DEFAULT PRIVILEGES IN SCHEMA public "
        "GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO voltai_platform"
    )


def downgrade() -> None:
    op.execute("""
        DO $$
        BEGIN
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'voltai_platform') THEN
            REASSIGN OWNED BY voltai_platform TO voltai;
            DROP OWNED BY voltai_platform;
          END IF;
        END $$;
    """)
    op.execute("DROP ROLE IF EXISTS voltai_platform")
```
In `backend/app/db.py`, append:
```python
PLATFORM_ROLE_DATABASE_URL = settings.database_url.replace("voltai:voltai@", "voltai_platform:voltai_platform@")
platform_engine = create_async_engine(PLATFORM_ROLE_DATABASE_URL, pool_pre_ping=True)
PlatformSessionLocal = async_sessionmaker(platform_engine, expire_on_commit=False)


async def platform_scoped_session() -> AsyncGenerator[AsyncSession, None]:
    """M10-3 (ADR-0023): the ONLY session factory in this codebase that bypasses RLS, used
    exclusively by `routes_platform.py`. Never set `app.current_org` here -- voltai_platform's
    BYPASSRLS attribute means every query already sees every organization's rows regardless."""
    async with PlatformSessionLocal() as session:
        async with session.begin():
            yield session
```
Also register the audit interceptor on `PlatformSessionLocal`, mirroring the existing call for
`AppSessionLocal`:
```python
register_audit_interceptor(PlatformSessionLocal)
```

**Step 4: Run test to verify it passes**
Run: `cd backend && alembic upgrade head && pytest tests/integration/test_platform_role_bypasses_rls.py -x`
Expected: PASS

**Step 5: Commit**
`git add backend/migrations/versions/0059_create_platform_role.py backend/app/db.py backend/tests/integration/test_platform_role_bypasses_rls.py && git commit -m "feat: add narrowly-scoped voltai_platform BYPASSRLS role (ADR-0023)"`

---

### Task 14: Seed the "VoltAI Platform" organization and a demo platform admin

**Files:**
- Modify: `backend/app/seed.py`
- Test: `backend/tests/integration/test_seed_platform_org.py`

**Step 1: Write the failing test**
```python
import pytest
from sqlalchemy import select
from app.db import AsyncSessionLocal
from app.models.membership import Membership
from app.models.organization import Organization
from app.models.role import Role
from app.models.user import User
from app.seed import PLATFORM_ADMIN_EMAIL, seed_all


@pytest.mark.asyncio
async def test_seed_creates_a_dedicated_platform_organization():
    async with AsyncSessionLocal() as session:
        await seed_all(session)
        await session.commit()
        org = (await session.execute(
            select(Organization).where(Organization.is_platform.is_(True)))).scalar_one()
        assert org.name == "VoltAI Platform"


@pytest.mark.asyncio
async def test_seed_creates_a_platform_admin_membership_in_the_platform_org():
    async with AsyncSessionLocal() as session:
        await seed_all(session)
        await session.commit()
        org = (await session.execute(
            select(Organization).where(Organization.is_platform.is_(True)))).scalar_one()
        user = (await session.execute(
            select(User).where(User.email == PLATFORM_ADMIN_EMAIL))).scalar_one()
        membership = (await session.execute(
            select(Membership).where(Membership.organization_id == org.id,
                                      Membership.user_id == user.id))).scalar_one()
        role = (await session.execute(select(Role).where(Role.id == membership.role_id))).scalar_one()
        assert role.name == "platform_admin"
        assert membership.status == "active"
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_seed_platform_org.py -x`
Expected: FAIL — `ImportError: cannot import name 'PLATFORM_ADMIN_EMAIL'`

**Step 3: Write minimal implementation**
In `backend/app/seed.py`:
```python
PLATFORM_ADMIN_EMAIL = "platform-admin@voltai.internal"


async def seed_platform_org(session: AsyncSession) -> None:
    org = (await session.execute(
        select(Organization).where(Organization.is_platform.is_(True)))).scalar_one_or_none()
    if org is None:
        org = Organization(name="VoltAI Platform", status="active", is_platform=True)
        session.add(org)
        await session.flush()

    user = (await session.execute(
        select(User).where(User.email == PLATFORM_ADMIN_EMAIL))).scalar_one_or_none()
    if user is None:
        user = User(email=PLATFORM_ADMIN_EMAIL, full_name="VoltAI Platform Admin", status="active")
        session.add(user)
        await session.flush()

    platform_admin_role = (await session.execute(
        select(Role).where(Role.name == "platform_admin", Role.organization_id.is_(None))
    )).scalar_one()

    membership = (await session.execute(
        select(Membership).where(Membership.organization_id == org.id, Membership.user_id == user.id)
    )).scalar_one_or_none()
    if membership is None:
        session.add(Membership(organization_id=org.id, user_id=user.id,
                                role_id=platform_admin_role.id, status="active"))
    await session.flush()


async def seed_all(session: AsyncSession) -> None:
    await seed_permissions_and_system_roles(session)
    await seed_demo_org(session)
    await seed_platform_org(session)
```

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/integration/test_seed_platform_org.py -x`
Expected: PASS

**Step 5: Commit**
`git add backend/app/seed.py backend/tests/integration/test_seed_platform_org.py && git commit -m "feat: seed a dedicated VoltAI Platform organization and demo platform admin"`

---

### Task 15: ADR-0023 (platform admin cross-org role scope)

**Files:**
- Create: `docs/decisions/ADR-0023-platform-admin-cross-organization-role-scope.md`

**Step 5: Write the ADR**
```markdown
# ADR-0023: M10-3's cross-organization read uses a second, narrowly-scoped BYPASSRLS role

**Status:** Accepted
**Context:** ADR-0004 (Fase 2) already named the exact future need: "a platform-level
'superadmin' role genuinely needs legitimate cross-org reads (M10-3); that should get its own
narrowly-scoped role, not reuse of `voltai`/table ownership." M10-3's own acceptance criterion:
"nenhum papel de organização cliente consegue ver dados de outra organização a partir desta
tela."
**Decision:**
1. A new PostgreSQL role, `voltai_platform`, created with `BYPASSRLS` (migration `0059`), used by
   exactly one new session factory, `platform_scoped_session()` (`app/db.py`), which in turn is
   used by exactly one route module, `routes_platform.py`. Every other route in the codebase
   continues to use `tenant_scoped_session`/`get_db_for_session` (`voltai_app`, `NOBYPASSRLS`),
   completely unchanged.
2. A new system role, `platform_admin` (`organization_id IS NULL`), granted exactly
   `platform.read` and `platform.manage` — no client permission at all. This is checked by the
   exact same `require_permission(...)` dependency every other route already uses; no new
   authorization mechanism is introduced.
3. A dedicated "VoltAI Platform" organization (`organizations.is_platform = true`) holds every
   `platform_admin` membership, so the existing login flow (`POST /auth/session`'s own "resolve
   the user's first active membership" logic) needs zero changes to put a platform-staff user's
   session into the platform organization's context.
**Why not widen every RLS policy instead:** adding an `OR current_user = 'voltai_platform'`
clause to ~20 existing RLS policies would be far more invasive (one migration per table) and
harder to audit at a glance than a single, dedicated role with one well-known attribute
(`BYPASSRLS`) used from exactly one code path.
**Consequences:** a bug in `routes_platform.py` is the only way a cross-organization leak could
ever happen through this mechanism — that module must stay small and reviewed carefully.
`voltai_platform` has the same blanket `SELECT/INSERT/UPDATE/DELETE` grants as `voltai_app`
(mirroring migration `0007`'s own shape); it is the application layer (`platform_admin`'s narrow
permission set, `routes_platform.py`'s own small surface), not a narrower `GRANT`, that bounds
what this role is actually used for.
**Revisit when:** the client needs more than one platform-staff role (e.g. "billing support" vs
"full platform admin") — split `platform.read`/`platform.manage` into a finer-grained catalog at
that point, following `integrations.read`/`integrations.manage`'s own read/manage split
precedent.
```

---

# Part B — Pure analytics/reporting logic (DB-free) + ADRs on behavior

### Task 16: `app/analytics/notification_mute.py` — mute-request validation

**Files:**
- Create: `backend/app/analytics/notification_mute.py`
- Test: `backend/tests/test_analytics_notification_mute.py`

**Step 1: Write the failing test**
```python
from app.analytics.notification_mute import validate_mute_request


def test_muting_low_never_requires_confirmation():
    result = validate_mute_request(current=[], requested=["low"], confirm_critical_mute=False)
    assert result.allowed is True
    assert result.muted_severities == ["low"]


def test_muting_warning_never_requires_confirmation():
    result = validate_mute_request(current=[], requested=["warning"], confirm_critical_mute=False)
    assert result.allowed is True


def test_muting_critical_without_confirmation_is_rejected():
    result = validate_mute_request(current=[], requested=["critical"], confirm_critical_mute=False)
    assert result.allowed is False
    assert "confirm" in result.reason.lower()


def test_muting_critical_with_confirmation_is_allowed():
    result = validate_mute_request(current=[], requested=["critical"], confirm_critical_mute=True)
    assert result.allowed is True
    assert result.muted_severities == ["critical"]


def test_unmuting_critical_never_requires_confirmation():
    # Removing 'critical' from an already-muted set makes it LESS silenced, not more --
    # confirmation is only required when critical is being ADDED, never when it is being removed.
    result = validate_mute_request(current=["critical"], requested=[], confirm_critical_mute=False)
    assert result.allowed is True
    assert result.muted_severities == []


def test_rejects_an_unknown_severity():
    result = validate_mute_request(current=[], requested=["bogus"], confirm_critical_mute=False)
    assert result.allowed is False
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/test_analytics_notification_mute.py -x`
Expected: FAIL — module not found.

**Step 3: Write minimal implementation**
```python
# backend/app/analytics/notification_mute.py
from dataclasses import dataclass

KNOWN_SEVERITIES = {"low", "warning", "critical"}


@dataclass
class MuteDecision:
    allowed: bool
    muted_severities: list[str]
    reason: str | None = None


def validate_mute_request(
    current: list[str], requested: list[str], confirm_critical_mute: bool,
) -> MuteDecision:
    """M9-1's own rule: a user may mute 'low'/'warning' freely, but adding 'critical' to the
    muted set requires `confirm_critical_mute=True` in the same request (ADR-0024). Removing
    'critical' never needs confirmation -- confirmation only guards making a severity MORE
    silenced, never less."""
    unknown = set(requested) - KNOWN_SEVERITIES
    if unknown:
        return MuteDecision(allowed=False, muted_severities=current,
                             reason=f"unknown severity: {sorted(unknown)}")

    newly_muted_critical = "critical" in requested and "critical" not in current
    if newly_muted_critical and not confirm_critical_mute:
        return MuteDecision(
            allowed=False, muted_severities=current,
            reason="muting 'critical' requires confirm_critical_mute=true")

    return MuteDecision(allowed=True, muted_severities=sorted(set(requested)))
```

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/test_analytics_notification_mute.py -x`
Expected: PASS

**Step 5: Commit**
`git add backend/app/analytics/notification_mute.py backend/tests/test_analytics_notification_mute.py && git commit -m "feat: add pure notification-mute validation (never mutes critical without confirmation)"`

---

### Task 17: `app/notifications/email_sender.py` — the dev-mode email stand-in

**Files:**
- Create: `backend/app/notifications/__init__.py`
- Create: `backend/app/notifications/email_sender.py`
- Test: `backend/tests/test_notifications_email_sender.py`

**Step 1: Write the failing test**
```python
import logging
from app.notifications.email_sender import EmailSender, LogEmailSender


def test_log_email_sender_is_an_email_sender():
    assert issubclass(LogEmailSender, EmailSender)


def test_log_email_sender_records_every_send_and_logs_it(caplog):
    sender = LogEmailSender()
    with caplog.at_level(logging.INFO, logger="voltai.email_stub"):
        sender.send(to="user@example.com", subject="Alerta crítico", body="Integração caiu")
    assert len(sender.sent) == 1
    assert sender.sent[0] == {
        "to": "user@example.com", "subject": "Alerta crítico", "body": "Integração caiu",
    }
    assert any("user@example.com" in record.message for record in caplog.records)
    assert any("DEV-MODE STUB" in record.message for record in caplog.records)
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/test_notifications_email_sender.py -x`
Expected: FAIL — module not found.

**Step 3: Write minimal implementation**
```python
# backend/app/notifications/email_sender.py
import logging
from abc import ABC, abstractmethod

logger = logging.getLogger("voltai.email_stub")


class EmailSender(ABC):
    """ADR-0024: the real-send boundary. `LogEmailSender` is V1's only implementation -- a
    clearly-labeled, dev-mode stand-in (mirrors `LocalFileStorage`'s own precedent, ADR-0006),
    never a silent no-op. Picking a real SMTP/transactional-email provider remains the client's
    infrastructure decision (unchanged from ADR-0017)."""

    @abstractmethod
    def send(self, to: str, subject: str, body: str) -> None:
        ...


class LogEmailSender(EmailSender):
    def __init__(self) -> None:
        self.sent: list[dict] = []

    def send(self, to: str, subject: str, body: str) -> None:
        logger.info("DEV-MODE STUB email to=%s subject=%r body=%r -- no real SMTP configured "
                    "(ADR-0024)", to, subject, body)
        self.sent.append({"to": to, "subject": subject, "body": body})
```

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/test_notifications_email_sender.py -x`
Expected: PASS

**Step 5: Commit**
`git add backend/app/notifications/__init__.py backend/app/notifications/email_sender.py backend/tests/test_notifications_email_sender.py && git commit -m "feat: add EmailSender interface and LogEmailSender dev-mode stand-in"`

---

### Task 18: ADR-0024 (notification preferences, muting semantics, email stand-in)

**Files:**
- Create: `docs/decisions/ADR-0024-notification-preferences-muting-and-email-standin.md`

**Step 5: Write the ADR**
```markdown
# ADR-0024: Notification preferences are a read-time filter; email delivery is a labeled dev stand-in

**Status:** Accepted
**Context:** M9-1 asks for "alertas internos + e-mail, preferências por usuário," with its own
acceptance criterion: "usuário pode silenciar severidade `low` mas nunca `critical` por engano
sem confirmação explícita." ADR-0017 (Fase 8) explicitly deferred both email delivery and
preferences to this phase, and explicitly named "no SMTP provider configured" as the reason no
email send existed yet.
**Decision:**
1. `notification_preferences.muted_severities` is consulted **only** by `GET /notifications`'s
   own `WHERE severity NOT IN (...)` clause (Task 37), never by any notification-writing
   job/route. This keeps M9-2's escalation (which ages `status='sent'` rows purely on elapsed
   time) fully independent of any user's display preference — muting `low` can never
   accidentally suppress a `critical` escalation's safety net, because escalation never reads
   this table at all.
2. Muting `'critical'` requires `confirm_critical_mute: true` in the same `PATCH` request
   (`app/analytics/notification_mute.py::validate_mute_request`, Task 16) — allowed once
   confirmed, never silently blocked forever, and never required when *removing* `'critical'`
   from an already-muted set.
3. Email delivery is `LogEmailSender` (Task 17) — a labeled, inspectable, dev-mode stand-in
   (`logging.getLogger("voltai.email_stub")` + an in-process `sent` list), never a silent no-op
   and never presented as a real send. This formally supersedes ADR-0017's "no email send in this
   phase" stance, exactly per ADR-0017's own "Revisit when" clause.
4. Only `integration_down` (the only `severity='critical'` producer in this codebase today,
   `app/jobs/integration_polling.py`) is retrofitted to call the email stand-in, via a new shared
   helper `app/notifications/dispatch.py::notify_critical` (Task 32) — chosen specifically so a
   future critical-notification producer can reuse it without new design work.
5. The email stand-in fires **unconditionally** for every critical notification, independent of
   that user's own muted-severities preference (which, per Decision 1, only ever affects what
   `GET /notifications` *displays*, not whether a side effect at creation time runs). A user who
   has muted `'critical'` (with confirmation) still gets a stand-in email logged for it in V1 —
   an explicit, documented asymmetry, not an oversight.
**Why not suppress the write path on mute:** a muted severity that also silently stops being
written would make the underlying data disappear, not just the user's own view of it — this
codebase's own "never let a UI preference silently change the underlying data" discipline
(already visible in `anomalies`' gap handling, `baselines`' append-only history) applies here too.
**Consequences:** per-user muting of the *email* channel specifically (independent of in-app
muting) does not exist in V1 — a future phase can add it without changing this decision's shape,
since `notify_critical` already has a single, well-named call site.
**Revisit when:** the client selects and contracts a real SMTP/transactional-email provider — at
that point, a new `SmtpEmailSender(EmailSender)` implementation (or a direct-API client such as
SendGrid/SES) is added and swapped in behind the same interface; `dispatch.py`'s callers need no
change.
```

---

### Task 19: `app/analytics/notification_escalation.py` — pure staleness check

**Files:**
- Create: `backend/app/analytics/notification_escalation.py`
- Test: `backend/tests/test_analytics_notification_escalation.py`

**Step 1: Write the failing test**
```python
from datetime import datetime, timedelta, timezone
from app.analytics.notification_escalation import ESCALATION_AFTER_HOURS, is_escalation_due


def test_a_fresh_critical_notification_is_not_due_for_escalation():
    now = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)
    created_at = now - timedelta(hours=1)
    assert is_escalation_due(created_at, now) is False


def test_a_notification_older_than_the_threshold_is_due():
    now = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)
    created_at = now - timedelta(hours=ESCALATION_AFTER_HOURS, seconds=1)
    assert is_escalation_due(created_at, now) is True


def test_exactly_at_the_threshold_is_not_yet_due():
    now = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)
    created_at = now - timedelta(hours=ESCALATION_AFTER_HOURS)
    assert is_escalation_due(created_at, now) is False
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/test_analytics_notification_escalation.py -x`
Expected: FAIL — module not found.

**Step 3: Write minimal implementation**
```python
# backend/app/analytics/notification_escalation.py
from datetime import datetime

ESCALATION_AFTER_HOURS = 4  # ADR-0025: a documented, revisable "round number" (ADR-0010's own
# philosophy) -- deliberately faster than Fase 8's daily action-plan-overdue check and distinct
# from Fase 10's 15-minute heartbeat threshold; a critical, unacknowledged alert warrants its own,
# faster backstop.


def is_escalation_due(created_at: datetime, now: datetime) -> bool:
    """M9-2: a critical notification still `status='sent'` for longer than
    ESCALATION_AFTER_HOURS is due for escalation. Strictly greater-than -- exactly at the
    threshold is not yet due, mirroring `is_integration_stale`'s own boundary convention."""
    return (now - created_at).total_seconds() > ESCALATION_AFTER_HOURS * 3600
```

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/test_analytics_notification_escalation.py -x`
Expected: PASS

**Step 5: Commit**
`git add backend/app/analytics/notification_escalation.py backend/tests/test_analytics_notification_escalation.py && git commit -m "feat: add pure escalation-staleness check (ESCALATION_AFTER_HOURS=4)"`

---

### Task 20: ADR-0025 (escalation V1: hierarchy, threshold, idempotency, new type)

**Files:**
- Create: `docs/decisions/ADR-0025-notification-escalation-v1-scope.md`

**Step 5: Write the ADR**
```markdown
# ADR-0025: Escalation V1 — org_admin as "hierarquia superior," 4-hour threshold, state-transition idempotency

**Status:** Accepted
**Context:** M9-2 asks for "atribuição de responsável e confirmação de recebimento," with its own
acceptance criterion: "notificação crítica sem confirmação em N horas escala automaticamente para
o responsável hierárquico superior." No manager/reports-to column exists anywhere in
`data-model.md`.
**Decision:**
1. "Responsável hierárquico superior" is operationalized as the organization's `org_admin`
   population — specifically, the `org_admin` membership with the earliest `joined_at` among
   active memberships, chosen deterministically. This mirrors Fase 10's own Assumption 4
   (`integration_down` notifying every active `org_admin`) exactly, extended here to a single,
   deterministic recipient rather than "every admin," since this is an *assignment*
   (`escalated_to_user_id`), not a broadcast.
2. `ESCALATION_AFTER_HOURS = 4` (Task 19), a documented, revisable constant.
3. Idempotency is a pure state transition (`WHERE status = 'sent'`), Fase 8's own precedent:
   once a notification's `status` flips to `'escalated'` inside a job run, it no longer matches
   that same `WHERE` clause on a later run. This differs from Fase 10's `integration_down` dedup
   (an explicit existence check) because escalation is a one-time event per original notification
   (a notification is never "re-staled" the way an integration can stay down across many runs).
4. Escalating writes a **second** `notifications` row, addressed to the escalated-to user, with
   `type='escalation'` (the new value migration `0057` additively allows) — the original row's
   own `status`/`escalated_to_user_id` columns flipping is not by itself visible to anyone whose
   `GET /notifications` filters `WHERE user_id = <self>`.
**Why not pick the original recipient's own role/some other heuristic:** nothing in this
codebase's data model distinguishes "my manager" from "any admin" — `org_admin` is the only role
with plausible authority to act on an unactioned critical alert, the same reasoning this
codebase has already used once.
**Consequences:** an organization with zero active `org_admin` memberships (should not happen in
practice — `seed_demo_org` always creates one, and `POST /memberships` requires an existing
membership to create another) has nowhere to escalate to; the job skips that organization's
otherwise-due notifications and logs nothing silently wrong — documented as an edge case, not
handled with a fabricated recipient.
**Revisit when:** `data-model.md` grows an explicit manager/reports-to relationship — at that
point, escalation should prefer that relationship over the `org_admin` population, falling back
to it only when the reports-to chain is itself empty.
```

---

### Task 21: `app/analytics/benchmarking.py` — comparability + ranking

**Files:**
- Create: `backend/app/analytics/benchmarking.py`
- Test: `backend/tests/test_analytics_benchmarking.py`

**Step 1: Write the failing test**
```python
from decimal import Decimal
from app.analytics.benchmarking import SiteBenchmarkInput, compare_comparable_sites


def _site(site_id, name, site_type, area_m2, consumption_kwh, occupancy_profile):
    return SiteBenchmarkInput(
        site_id=site_id, site_name=name, site_type=site_type, area_m2=area_m2,
        total_consumption_kwh=consumption_kwh, occupancy_profile=occupancy_profile,
    )


def test_two_retail_sites_with_occupancy_profiles_are_ranked_together():
    sites = [
        _site("1", "Loja A", "retail", Decimal("100"), Decimal("1000"), {"occupants": 10}),
        _site("2", "Loja B", "retail", Decimal("200"), Decimal("1500"), {"occupants": 20}),
    ]
    result = compare_comparable_sites(sites)
    assert len(result.groups) == 1
    group = result.groups[0]
    assert group.site_type == "retail"
    assert [r.site_id for r in group.ranked] == ["1", "2"]  # 10 kWh/m2 < 7.5 kWh/m2... ranked ascending by kwh_per_m2
    assert result.excluded == []


def test_a_retail_site_and_a_hospital_are_never_compared_to_each_other():
    sites = [
        _site("1", "Loja A", "retail", Decimal("100"), Decimal("1000"), {"occupants": 10}),
        _site("2", "Hospital B", "hospital", Decimal("500"), Decimal("9000"), {"occupants": 200}),
    ]
    result = compare_comparable_sites(sites)
    assert {g.site_type for g in result.groups} == {"retail", "hospital"}
    for g in result.groups:
        assert len(g.ranked) == 1


def test_a_site_with_no_occupancy_profile_is_excluded_not_silently_compared():
    sites = [
        _site("1", "Loja A", "retail", Decimal("100"), Decimal("1000"), {"occupants": 10}),
        _site("2", "Loja C", "retail", Decimal("150"), Decimal("1200"), None),
    ]
    result = compare_comparable_sites(sites)
    assert len(result.excluded) == 1
    assert result.excluded[0].site_id == "2"
    assert "occupancy_profile" in result.excluded[0].reason
    assert len(result.groups) == 1
    assert len(result.groups[0].ranked) == 1


def test_a_lone_site_in_its_type_still_forms_its_own_single_member_group():
    sites = [_site("1", "Fábrica Única", "industrial", Decimal("1000"), Decimal("50000"),
                    {"shifts": 2})]
    result = compare_comparable_sites(sites)
    assert len(result.groups) == 1
    assert len(result.groups[0].ranked) == 1
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/test_analytics_benchmarking.py -x`
Expected: FAIL — module not found.

**Step 3: Write minimal implementation**
```python
# backend/app/analytics/benchmarking.py
from dataclasses import dataclass
from decimal import Decimal


@dataclass
class SiteBenchmarkInput:
    site_id: str
    site_name: str
    site_type: str
    area_m2: Decimal
    total_consumption_kwh: Decimal
    occupancy_profile: dict | None


@dataclass
class RankedBenchmarkSite:
    rank: int
    site_id: str
    site_name: str
    kwh_per_m2: Decimal


@dataclass
class BenchmarkGroup:
    site_type: str
    ranked: list[RankedBenchmarkSite]


@dataclass
class ExcludedSite:
    site_id: str
    site_name: str
    reason: str


@dataclass
class BenchmarkResult:
    groups: list[BenchmarkGroup]
    excluded: list[ExcludedSite]


def compare_comparable_sites(sites: list[SiteBenchmarkInput]) -> BenchmarkResult:
    """M7-3: compares units only within the same `site_type`, AND only when both have a
    non-empty `occupancy_profile` -- ADR-0026's own, deliberately narrow comparability rule.
    No cross-type normalization is attempted; a site missing either precondition is reported in
    `excluded`, never silently folded into a group anyway."""
    excluded: list[ExcludedSite] = []
    comparable: list[SiteBenchmarkInput] = []
    for site in sites:
        if not site.occupancy_profile:
            excluded.append(ExcludedSite(
                site_id=site.site_id, site_name=site.site_name,
                reason="no occupancy_profile recorded -- cannot confirm a compatible profile"))
            continue
        comparable.append(site)

    groups_by_type: dict[str, list[SiteBenchmarkInput]] = {}
    for site in comparable:
        groups_by_type.setdefault(site.site_type, []).append(site)

    groups: list[BenchmarkGroup] = []
    for site_type, members in sorted(groups_by_type.items()):
        scored = sorted(
            ((m, m.total_consumption_kwh / m.area_m2) for m in members),
            key=lambda pair: (pair[1], pair[0].site_name),
        )
        ranked = [
            RankedBenchmarkSite(rank=i + 1, site_id=m.site_id, site_name=m.site_name,
                                 kwh_per_m2=kwh_per_m2)
            for i, (m, kwh_per_m2) in enumerate(scored)
        ]
        groups.append(BenchmarkGroup(site_type=site_type, ranked=ranked))

    return BenchmarkResult(groups=groups, excluded=excluded)
```

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/test_analytics_benchmarking.py -x`
Expected: PASS

**Step 5: Commit**
`git add backend/app/analytics/benchmarking.py backend/tests/test_analytics_benchmarking.py && git commit -m "feat: add pure benchmarking comparability + ranking (same type + explicit occupancy profile only)"`

---

### Task 22: `app/reporting/report_builder.py` — traceable report lines

**Files:**
- Create: `backend/app/reporting/__init__.py`
- Create: `backend/app/reporting/report_builder.py`
- Test: `backend/tests/test_reporting_report_builder.py`

**Step 1: Write the failing test**
```python
from decimal import Decimal
from app.reporting.report_builder import (
    ReportLine, build_executive_report_lines, build_technical_report_lines,
)


def test_every_executive_report_line_carries_its_own_source_table_and_ids():
    bill_rows = [
        {"id": "b1", "site_name": "Loja A", "total_amount": Decimal("1000.00"),
         "total_consumption": Decimal("500.000")},
    ]
    savings_rows = [
        {"id": "s1", "site_name": "Loja A", "verified_savings": Decimal("50.000")},
    ]
    lines = build_executive_report_lines(bill_rows, savings_rows)
    assert all(isinstance(line, ReportLine) for line in lines)
    assert all(line.source_ids for line in lines)  # never an empty list
    bill_line = next(l for l in lines if l.source_table == "energy_bills")
    assert bill_line.source_ids == ["b1"]
    savings_line = next(l for l in lines if l.source_table == "savings_measurements")
    assert savings_line.source_ids == ["s1"]


def test_executive_report_with_no_rows_produces_no_lines_never_a_fabricated_zero():
    lines = build_executive_report_lines([], [])
    assert lines == []


def test_technical_report_includes_anomaly_and_audit_lines_with_traceable_sources():
    anomaly_rows = [{"id": "a1", "site_name": "Loja A", "severity": "high",
                      "estimated_impact_amount": Decimal("200.00")}]
    audit_rows = [{"id": "l1", "action": "update", "entity_type": "energy_bills",
                   "entity_id": "b1"}]
    lines = build_technical_report_lines(anomaly_rows, audit_rows)
    anomaly_line = next(l for l in lines if l.source_table == "anomalies")
    assert anomaly_line.source_ids == ["a1"]
    audit_line = next(l for l in lines if l.source_table == "audit_logs")
    assert audit_line.source_ids == ["l1"]
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/test_reporting_report_builder.py -x`
Expected: FAIL — module not found.

**Step 3: Write minimal implementation**
```python
# backend/app/reporting/report_builder.py
from dataclasses import dataclass, field


@dataclass
class ReportLine:
    """ADR-0026 / Jornada 5's own acceptance criterion: every number this report shows carries
    its own `source_table`/`source_ids`, never just a bare value -- a line with an empty
    `source_ids` can never be constructed from real rows below."""
    label: str
    value: str
    unit: str
    source_table: str
    source_ids: list[str] = field(default_factory=list)


def build_executive_report_lines(bill_rows: list[dict], savings_rows: list[dict]) -> list[ReportLine]:
    lines: list[ReportLine] = []
    for row in bill_rows:
        lines.append(ReportLine(
            label=f"Custo auditado -- {row['site_name']}", value=str(row["total_amount"]),
            unit="BRL", source_table="energy_bills", source_ids=[row["id"]]))
        lines.append(ReportLine(
            label=f"Consumo auditado -- {row['site_name']}", value=str(row["total_consumption"]),
            unit="kWh", source_table="energy_bills", source_ids=[row["id"]]))
    for row in savings_rows:
        lines.append(ReportLine(
            label=f"Economia verificada -- {row['site_name']}", value=str(row["verified_savings"]),
            unit="kWh", source_table="savings_measurements", source_ids=[row["id"]]))
    return lines


def build_technical_report_lines(anomaly_rows: list[dict], audit_rows: list[dict]) -> list[ReportLine]:
    lines: list[ReportLine] = []
    for row in anomaly_rows:
        lines.append(ReportLine(
            label=f"Anomalia {row['severity']} -- {row['site_name']}",
            value=str(row["estimated_impact_amount"]), unit="BRL",
            source_table="anomalies", source_ids=[row["id"]]))
    for row in audit_rows:
        lines.append(ReportLine(
            label=f"Auditoria: {row['action']} em {row['entity_type']}",
            value=row["entity_id"], unit="entity_id",
            source_table="audit_logs", source_ids=[row["id"]]))
    return lines
```

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/test_reporting_report_builder.py -x`
Expected: PASS

**Step 5: Commit**
`git add backend/app/reporting/__init__.py backend/app/reporting/report_builder.py backend/tests/test_reporting_report_builder.py && git commit -m "feat: add traceable report-line builder (every line carries source_table/source_ids)"`

---

### Task 23: `app/reporting/export_csv.py`

**Files:**
- Create: `backend/app/reporting/export_csv.py`
- Test: `backend/tests/test_reporting_export_csv.py`

**Step 1: Write the failing test**
```python
import csv
import io
from app.reporting.report_builder import ReportLine
from app.reporting.export_csv import export_csv


def test_export_csv_includes_a_source_column_for_every_line():
    lines = [
        ReportLine(label="Custo -- Loja A", value="1000.00", unit="BRL",
                   source_table="energy_bills", source_ids=["b1"]),
    ]
    content = export_csv(lines)
    rows = list(csv.reader(io.StringIO(content.decode("utf-8"))))
    assert rows[0] == ["label", "value", "unit", "source_table", "source_ids"]
    assert rows[1] == ["Custo -- Loja A", "1000.00", "BRL", "energy_bills", "b1"]


def test_export_csv_of_an_empty_report_still_has_a_header_row():
    content = export_csv([])
    rows = list(csv.reader(io.StringIO(content.decode("utf-8"))))
    assert rows == [["label", "value", "unit", "source_table", "source_ids"]]
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/test_reporting_export_csv.py -x`
Expected: FAIL — module not found.

**Step 3: Write minimal implementation**
```python
# backend/app/reporting/export_csv.py
import csv
import io
from app.reporting.report_builder import ReportLine

CSV_HEADER = ["label", "value", "unit", "source_table", "source_ids"]


def export_csv(lines: list[ReportLine]) -> bytes:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(CSV_HEADER)
    for line in lines:
        writer.writerow([line.label, line.value, line.unit, line.source_table,
                          ";".join(line.source_ids)])
    return buf.getvalue().encode("utf-8")
```

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/test_reporting_export_csv.py -x`
Expected: PASS

**Step 5: Commit**
`git add backend/app/reporting/export_csv.py backend/tests/test_reporting_export_csv.py && git commit -m "feat: add CSV report export with a source_table/source_ids column"`

---

### Task 24: `app/reporting/export_xlsx.py`

**Files:**
- Modify: `backend/requirements.txt` (add `openpyxl==3.1.5`)
- Create: `backend/app/reporting/export_xlsx.py`
- Test: `backend/tests/test_reporting_export_xlsx.py`

**Step 1: Write the failing test**
```python
import io
from openpyxl import load_workbook
from app.reporting.report_builder import ReportLine
from app.reporting.export_xlsx import export_xlsx


def test_export_xlsx_includes_a_source_column_for_every_line():
    lines = [
        ReportLine(label="Custo -- Loja A", value="1000.00", unit="BRL",
                   source_table="energy_bills", source_ids=["b1", "b2"]),
    ]
    content = export_xlsx(lines)
    wb = load_workbook(io.BytesIO(content))
    sheet = wb.active
    header = [cell.value for cell in sheet[1]]
    assert header == ["label", "value", "unit", "source_table", "source_ids"]
    data_row = [cell.value for cell in sheet[2]]
    assert data_row == ["Custo -- Loja A", "1000.00", "BRL", "energy_bills", "b1;b2"]
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pip install openpyxl==3.1.5 && pytest tests/test_reporting_export_xlsx.py -x`
Expected: FAIL — module not found.

**Step 3: Write minimal implementation**
Append to `backend/requirements.txt`:
```
openpyxl==3.1.5
```
```python
# backend/app/reporting/export_xlsx.py
import io
from openpyxl import Workbook
from app.reporting.report_builder import ReportLine

XLSX_HEADER = ["label", "value", "unit", "source_table", "source_ids"]


def export_xlsx(lines: list[ReportLine]) -> bytes:
    wb = Workbook()
    sheet = wb.active
    sheet.append(XLSX_HEADER)
    for line in lines:
        sheet.append([line.label, line.value, line.unit, line.source_table,
                       ";".join(line.source_ids)])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
```

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/test_reporting_export_xlsx.py -x`
Expected: PASS

**Step 5: Commit**
`git add backend/requirements.txt backend/app/reporting/export_xlsx.py backend/tests/test_reporting_export_xlsx.py && git commit -m "feat: add XLSX report export (openpyxl)"`

---

### Task 25: `app/reporting/export_pdf.py`

**Files:**
- Modify: `backend/requirements.txt` (add `reportlab==4.2.5`)
- Create: `backend/app/reporting/export_pdf.py`
- Test: `backend/tests/test_reporting_export_pdf.py`

**Step 1: Write the failing test**
```python
from pypdf import PdfReader
import io
from app.reporting.report_builder import ReportLine
from app.reporting.export_pdf import export_pdf


def test_export_pdf_produces_a_valid_pdf_mentioning_every_line_and_its_source():
    lines = [
        ReportLine(label="Custo -- Loja A", value="1000.00", unit="BRL",
                   source_table="energy_bills", source_ids=["b1"]),
    ]
    content = export_pdf(lines, title="Relatório Executivo")
    reader = PdfReader(io.BytesIO(content))
    text = "\n".join(page.extract_text() for page in reader.pages)
    assert "Relatório Executivo" in text
    assert "Custo -- Loja A" in text
    assert "energy_bills" in text
    assert "b1" in text
```
(`pypdf` is a lightweight, already-common PDF-reading library used only by this test to assert on
the generated bytes — add `pypdf==5.0.1` to `backend/requirements.txt` as a test-time-only
convenience import; it is not used by any production module.)

**Step 2: Run test to verify it fails**
Run: `cd backend && pip install reportlab==4.2.5 pypdf==5.0.1 && pytest tests/test_reporting_export_pdf.py -x`
Expected: FAIL — module not found.

**Step 3: Write minimal implementation**
Append to `backend/requirements.txt`:
```
reportlab==4.2.5
pypdf==5.0.1
```
```python
# backend/app/reporting/export_pdf.py
import io
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas
from app.reporting.report_builder import ReportLine


def export_pdf(lines: list[ReportLine], title: str) -> bytes:
    buf = io.BytesIO()
    pdf = canvas.Canvas(buf, pagesize=A4)
    width, height = A4
    y = height - 50
    pdf.setFont("Helvetica-Bold", 14)
    pdf.drawString(40, y, title)
    y -= 30
    pdf.setFont("Helvetica", 9)
    for line in lines:
        if y < 50:
            pdf.showPage()
            pdf.setFont("Helvetica", 9)
            y = height - 50
        text = (f"{line.label}: {line.value} {line.unit} "
                f"[{line.source_table}:{';'.join(line.source_ids)}]")
        pdf.drawString(40, y, text)
        y -= 16
    pdf.save()
    return buf.getvalue()
```

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/test_reporting_export_pdf.py -x`
Expected: PASS

**Step 5: Commit**
`git add backend/requirements.txt backend/app/reporting/export_pdf.py backend/tests/test_reporting_export_pdf.py && git commit -m "feat: add PDF report export (reportlab)"`

---

### Task 26: ADR-0026 (reports & benchmarking V1 scope)

**Files:**
- Create: `docs/decisions/ADR-0026-reports-and-benchmarking-v1-scope.md`

**Step 5: Write the ADR**
```markdown
# ADR-0026: Reports V1 — two screens, three export libraries, mandatory per-line traceability; benchmarking V1 — exact type match + explicit occupancy profile only

**Status:** Accepted
**Context:** M7-2 asks for "relatórios gerenciais/técnicos/auditoria com export PDF/XLSX/CSV"
across "telas 20–21," with Jornada 5's own acceptance criterion: "todo número do relatório
executivo é rastreável até uma linha em `energy_bills`, `meter_readings` ou
`savings_measurements`." M7-3 asks for benchmarking "apenas unidades com `type` e perfil de
ocupação compatíveis, nunca... sem normalização explícita" — the backlog's own text already names
the exact two conditions this ADR encodes.
**Decision:**
1. Two screens, not three: tela 20 (executive/managerial) and tela 21 (technical + audit,
   selected via a `report_type` query parameter), reusing one `app/reporting/report_builder.py`
   and one set of three exporters for both (Assumption 3).
2. Every `ReportLine` carries `source_table`/`source_ids`; every exporter (CSV/XLSX/PDF) renders
   them as their own column/line, never hidden metadata (Task 22's own tests already assert no
   line is ever constructed with an empty `source_ids`).
3. Export libraries: `openpyxl` (XLSX), `reportlab` (PDF), stdlib `csv` (CSV) — pure-Python,
   no system dependency, the same "no new infra negotiation" precedent ADR-0006 set for file
   storage.
4. Benchmarking (M7-3) compares only sites sharing the exact same `type`, AND only when **both**
   have a non-empty `occupancy_profile` recorded — no numeric normalization across occupancy
   shapes is attempted (`app/analytics/benchmarking.py`, Task 21). A site failing either
   condition is reported in a separate `excluded` list with an explicit reason, never silently
   folded into a group.
5. M7-3 has no dedicated tela — delivered as a new section on the existing tela 4 (`/portfolio`),
   per Assumption 2's own accounting of `implementation-plan.md`'s 8-tela budget for this phase.
**Why not a fuzzier occupancy match:** `occupancy_profile` is a free-form jsonb column with no
shared shape across site types (`data-model.md` never defines one) — any numeric
cross-type/cross-shape normalization this phase invented would be an unreviewed guess at exactly
the kind of comparison the backlog's own wording warns against ("nunca uma loja com um hospital
sem normalização explícita").
**Consequences:** two sites of the same `type` with genuinely different occupancy densities
(e.g. a 24h flagship store vs. a small weekday-only outlet, both `type='retail'`) are still
compared today, since "has an occupancy_profile recorded" is the only check, not "has a similar
one" — an honest, narrower-than-ideal V1, not a false precision this plan cannot actually back up.
**Revisit when:** the client defines a canonical occupancy-normalization formula (e.g.
kWh per occupant-hour) across site types — at that point, `compare_comparable_sites` gains an
additional, explicit normalization step, still excluding (never guessing for) any site that
cannot be normalized.
```

---

# Part C — Feature-flag enforcement, email/escalation wiring, and new routes

### Task 27: `app/tenancy/feature_flags.py::is_module_enabled`

**Files:**
- Create: `backend/app/tenancy/feature_flags.py`
- Test: `backend/tests/integration/test_tenancy_feature_flags.py`

**Step 1: Write the failing test**
```python
import uuid
import pytest
from app.db import AsyncSessionLocal, tenant_scoped_session
from app.models.organization import Organization
from app.tenancy.feature_flags import is_module_enabled


@pytest.mark.asyncio
async def test_a_module_with_no_flag_row_is_enabled_by_default():
    async with AsyncSessionLocal() as session:
        org = Organization(name=f"FeatureFlagHelper NoRow {uuid.uuid4()}")
        session.add(org)
        await session.commit()
        org_id = str(org.id)

    async for db in tenant_scoped_session(org_id):
        enabled = await is_module_enabled(db, org_id, "m8_iot_integration_hub")
        assert enabled is True


@pytest.mark.asyncio
async def test_a_module_explicitly_disabled_returns_false():
    from sqlalchemy import text
    async with AsyncSessionLocal() as session:
        org = Organization(name=f"FeatureFlagHelper Disabled {uuid.uuid4()}")
        session.add(org)
        await session.commit()
        org_id = str(org.id)

    async for db in tenant_scoped_session(org_id):
        await db.execute(text(
            "INSERT INTO feature_flags (organization_id, module_key, enabled) "
            "VALUES (:o, 'm8_iot_integration_hub', false)"), {"o": org_id})
        await db.commit()

    async for db in tenant_scoped_session(org_id):
        enabled = await is_module_enabled(db, org_id, "m8_iot_integration_hub")
        assert enabled is False
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_tenancy_feature_flags.py -x`
Expected: FAIL — module not found.

**Step 3: Write minimal implementation**
```python
# backend/app/tenancy/feature_flags.py
import uuid
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.feature_flag import FeatureFlag


async def is_module_enabled(db: AsyncSession, organization_id, module_key: str) -> bool:
    """ADR-0022: a missing row means ENABLED (fail-open) -- every organization created before
    this phase has zero feature_flags rows and must keep working unchanged."""
    org_uuid = organization_id if isinstance(organization_id, uuid.UUID) else uuid.UUID(str(organization_id))
    flag = (await db.execute(
        select(FeatureFlag).where(FeatureFlag.organization_id == org_uuid,
                                   FeatureFlag.module_key == module_key)
    )).scalar_one_or_none()
    return True if flag is None else flag.enabled
```

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/integration/test_tenancy_feature_flags.py -x`
Expected: PASS

**Step 5: Commit**
`git add backend/app/tenancy/feature_flags.py backend/tests/integration/test_tenancy_feature_flags.py && git commit -m "feat: add is_module_enabled (fail-open when no feature_flags row exists)"`

---

### Task 28: `require_feature_enabled(module_key)` dependency

**Files:**
- Modify: `backend/app/auth/dependencies.py`
- Test: `backend/tests/integration/test_require_feature_enabled.py`

**Step 1: Write the failing test**
```python
import uuid
import pytest
from fastapi import Depends, FastAPI
from httpx import ASGITransport, AsyncClient
from app.auth.dependencies import require_feature_enabled
from app.auth.cookies import COOKIE_NAME, sign_session_id
from app.auth.session import SessionStore
from app.core.redis import get_redis
from app.db import AsyncSessionLocal
from app.models.organization import Organization
from app.models.user import User


test_app = FastAPI()


@test_app.get("/_test/feature-gated")
async def _gated(_: dict = Depends(require_feature_enabled("m8_iot_integration_hub"))):
    return {"ok": True}


@pytest.mark.asyncio
async def test_require_feature_enabled_allows_when_no_flag_row_exists(monkeypatch):
    from fakeredis.aioredis import FakeRedis
    from app.auth import dependencies

    async with AsyncSessionLocal() as session:
        org = Organization(name=f"RequireFeature Allow {uuid.uuid4()}")
        session.add(org)
        await session.flush()
        user = User(email=f"require-feature-{uuid.uuid4()}@test.local")
        session.add(user)
        await session.commit()
        org_id, user_id = str(org.id), str(user.id)

    fake = FakeRedis()
    monkeypatch.setattr(dependencies, "get_redis", lambda: fake)
    store = SessionStore(fake)
    session_id = await store.create({"user_id": user_id, "organization_id": org_id})
    cookie = sign_session_id(session_id)

    async with AsyncClient(transport=ASGITransport(app=test_app), base_url="http://test") as client:
        resp = await client.get("/_test/feature-gated", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 200


@pytest.mark.asyncio
async def test_require_feature_enabled_rejects_when_flag_is_disabled(monkeypatch):
    from fakeredis.aioredis import FakeRedis
    from sqlalchemy import text
    from app.auth import dependencies
    from app.db import tenant_scoped_session

    async with AsyncSessionLocal() as session:
        org = Organization(name=f"RequireFeature Deny {uuid.uuid4()}")
        session.add(org)
        await session.flush()
        user = User(email=f"require-feature-deny-{uuid.uuid4()}@test.local")
        session.add(user)
        await session.commit()
        org_id, user_id = str(org.id), str(user.id)

    async for db in tenant_scoped_session(org_id):
        await db.execute(text(
            "INSERT INTO feature_flags (organization_id, module_key, enabled) "
            "VALUES (:o, 'm8_iot_integration_hub', false)"), {"o": org_id})
        await db.commit()

    fake = FakeRedis()
    monkeypatch.setattr(dependencies, "get_redis", lambda: fake)
    store = SessionStore(fake)
    session_id = await store.create({"user_id": user_id, "organization_id": org_id})
    cookie = sign_session_id(session_id)

    async with AsyncClient(transport=ASGITransport(app=test_app), base_url="http://test") as client:
        resp = await client.get("/_test/feature-gated", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 403
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_require_feature_enabled.py -x`
Expected: FAIL — `ImportError: cannot import name 'require_feature_enabled'`

**Step 3: Write minimal implementation**
Append to `backend/app/auth/dependencies.py`:
```python
def require_feature_enabled(module_key: str):
    """M10-4 (ADR-0022): defense-in-depth endpoint-level gate, composed alongside
    require_permission(...), never in place of it."""
    from app.db import get_db_for_session
    from app.tenancy.feature_flags import is_module_enabled

    async def _dependency(
        session: dict = Depends(get_current_session),
        db: AsyncSession = Depends(get_db_for_session),
    ) -> dict:
        organization_id = session.get("organization_id")
        enabled = await is_module_enabled(db, organization_id, module_key)
        if not enabled:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN,
                                 detail=f"module disabled for this organization: {module_key}")
        return session
    return _dependency
```

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/integration/test_require_feature_enabled.py -x`
Expected: PASS

**Step 5: Commit**
`git add backend/app/auth/dependencies.py backend/tests/integration/test_require_feature_enabled.py && git commit -m "feat: add require_feature_enabled defense-in-depth dependency"`

---

### Task 29: Wire feature-flag enforcement onto `routes_integrations.py` (reference module)

**Files:**
- Modify: `backend/app/api/routes_integrations.py`
- Test: `backend/tests/integration/test_integrations_route_feature_flag_gating.py`

**Step 1: Write the failing test**
```python
import pytest
from httpx import ASGITransport, AsyncClient
from app.main import app
from app.auth.cookies import COOKIE_NAME
from app.db import tenant_scoped_session
from tests.integration.test_meters_route_create import _admin_cookie


@pytest.mark.asyncio
async def test_disabling_m8_blocks_list_and_create_integrations_endpoints(monkeypatch):
    from sqlalchemy import text
    cookie, org_id = await _admin_cookie(monkeypatch)

    async for db in tenant_scoped_session(org_id):
        await db.execute(text(
            "INSERT INTO feature_flags (organization_id, module_key, enabled) "
            "VALUES (:o, 'm8_iot_integration_hub', false) "
            "ON CONFLICT (organization_id, module_key) DO UPDATE SET enabled = false"),
            {"o": org_id})
        await db.commit()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        list_resp = await client.get("/integrations", cookies={COOKIE_NAME: cookie})
        create_resp = await client.post(
            "/integrations", json={"type": "modbus_tcp", "name": "Gateway"},
            cookies={COOKIE_NAME: cookie})

    assert list_resp.status_code == 403
    assert create_resp.status_code == 403


@pytest.mark.asyncio
async def test_integrations_endpoints_work_normally_with_no_flag_row(monkeypatch):
    cookie, _ = await _admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/integrations", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 200
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_integrations_route_feature_flag_gating.py -x`
Expected: FAIL — disabling the flag has no effect yet (200 instead of 403).

**Step 3: Write minimal implementation**
In `backend/app/api/routes_integrations.py`, add the import and a second `Depends(...)` to every
route (list shown for `create_integration`/`list_integrations`; `get_integration`,
`test_integration_connection`, and `activate_integration` get the identical addition):
```python
from app.auth.dependencies import require_feature_enabled, require_permission

M8_MODULE_KEY = "m8_iot_integration_hub"


@router.post("/integrations", status_code=status.HTTP_201_CREATED)
async def create_integration(
    payload: CreateIntegrationRequest,
    session: dict = Depends(require_permission("integrations.manage")),
    _feature: dict = Depends(require_feature_enabled(M8_MODULE_KEY)),
    db: AsyncSession = Depends(get_db_for_session),
):
    ...  # unchanged body


@router.get("/integrations")
async def list_integrations(
    session: dict = Depends(require_permission("integrations.read")),
    _feature: dict = Depends(require_feature_enabled(M8_MODULE_KEY)),
    db: AsyncSession = Depends(get_db_for_session),
):
    ...  # unchanged body
```
(Apply the same `_feature: dict = Depends(require_feature_enabled(M8_MODULE_KEY))` parameter to
`get_integration`, `test_integration_connection`, and `activate_integration`.)

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/integration/test_integrations_route_feature_flag_gating.py -x`
Expected: PASS. Also re-run the full M8 suite to confirm no regression:
`cd backend && pytest tests/ -k integrations -x`
Expected: PASS (every pre-existing integrations test still passes — none of them ever set a
`feature_flags` row, so they all exercise the fail-open default).

**Step 5: Commit**
`git add backend/app/api/routes_integrations.py backend/tests/integration/test_integrations_route_feature_flag_gating.py && git commit -m "feat: enforce m8_iot_integration_hub feature flag on /integrations routes (reference pattern)"`

---

### Task 30: `GET /feature-flags/me` — self-scoped flag check for the frontend

**Files:**
- Create: `backend/app/api/routes_feature_flags.py`
- Modify: `backend/app/main.py`
- Test: `backend/tests/integration/test_feature_flags_me_route.py`

**Step 1: Write the failing test**
```python
import pytest
from httpx import ASGITransport, AsyncClient
from app.main import app
from app.auth.cookies import COOKIE_NAME
from app.db import tenant_scoped_session
from tests.integration.test_meters_route_create import _admin_cookie


@pytest.mark.asyncio
async def test_feature_flags_me_defaults_every_module_to_enabled(monkeypatch):
    cookie, _ = await _admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/feature-flags/me", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 200
    flags = resp.json()["flags"]
    assert flags["m8_iot_integration_hub"] is True
    assert len(flags) == 10


@pytest.mark.asyncio
async def test_feature_flags_me_reflects_a_disabled_module(monkeypatch):
    from sqlalchemy import text
    cookie, org_id = await _admin_cookie(monkeypatch)
    async for db in tenant_scoped_session(org_id):
        await db.execute(text(
            "INSERT INTO feature_flags (organization_id, module_key, enabled) "
            "VALUES (:o, 'm9_notification_center', false) "
            "ON CONFLICT (organization_id, module_key) DO UPDATE SET enabled = false"),
            {"o": org_id})
        await db.commit()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/feature-flags/me", cookies={COOKIE_NAME: cookie})
    assert resp.json()["flags"]["m9_notification_center"] is False
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_feature_flags_me_route.py -x`
Expected: FAIL — `404 Not Found`

**Step 3: Write minimal implementation**
```python
# backend/app/api/routes_feature_flags.py
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from app.auth.dependencies import get_current_session
from app.db import get_db_for_session
from app.models.feature_flag import MODULE_KEYS
from app.tenancy.feature_flags import is_module_enabled

router = APIRouter(tags=["feature-flags"])


@router.get("/feature-flags/me")
async def get_my_feature_flags(
    session: dict = Depends(get_current_session),
    db: AsyncSession = Depends(get_db_for_session),
):
    # No dedicated permission: knowing your OWN organization's module availability is not
    # sensitive -- any authenticated member of the org may read it, used by the frontend to
    # decide what to show in navigation (M10-4's own "esconde a navegação" half).
    organization_id = session["organization_id"]
    flags = {key: await is_module_enabled(db, organization_id, key) for key in MODULE_KEYS}
    return {"flags": flags}
```
In `backend/app/main.py`, add the import and `include_router` call.

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/integration/test_feature_flags_me_route.py -x`
Expected: PASS

**Step 5: Commit**
`git add backend/app/api/routes_feature_flags.py backend/app/main.py backend/tests/integration/test_feature_flags_me_route.py && git commit -m "feat: add GET /feature-flags/me self-scoped check for frontend navigation"`

---

### Task 31: `app/notifications/dispatch.py::notify_critical`

**Files:**
- Create: `backend/app/notifications/dispatch.py`
- Test: `backend/tests/integration/test_notifications_dispatch.py`

**Step 1: Write the failing test**
```python
import uuid
import pytest
from sqlalchemy import select
from app.db import AsyncSessionLocal, tenant_scoped_session
from app.models.notification import Notification
from app.models.organization import Organization
from app.models.user import User
from app.notifications.dispatch import notify_critical
from app.notifications.email_sender import LogEmailSender


@pytest.mark.asyncio
async def test_notify_critical_writes_an_in_app_row_and_an_email_row_and_sends_the_stub():
    async with AsyncSessionLocal() as session:
        org = Organization(name=f"NotifyCritical {uuid.uuid4()}")
        session.add(org)
        await session.flush()
        user = User(email=f"notify-critical-{uuid.uuid4()}@test.local")
        session.add(user)
        await session.commit()
        org_id, user_id = org.id, user.id

    sender = LogEmailSender()
    related_id = uuid.uuid4()
    async for db in tenant_scoped_session(str(org_id)):
        await notify_critical(
            db, email_sender=sender, organization_id=org_id, user_id=user_id,
            user_email="notify-critical-recipient@test.local",
            type_="integration_down", title="Integração sem comunicação", body="...",
            related_entity_type="integrations", related_entity_id=related_id,
        )
        await db.commit()

    async for db in tenant_scoped_session(str(org_id)):
        rows = (await db.execute(
            select(Notification).where(Notification.related_entity_id == related_id)
        )).scalars().all()
    channels = {r.channel for r in rows}
    assert channels == {"in_app", "email"}
    assert all(r.severity == "critical" for r in rows)
    assert len(sender.sent) == 1
    assert sender.sent[0]["to"] == "notify-critical-recipient@test.local"
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_notifications_dispatch.py -x`
Expected: FAIL — module not found.

**Step 3: Write minimal implementation**
```python
# backend/app/notifications/dispatch.py
import uuid
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.notification import Notification
from app.notifications.email_sender import EmailSender


async def notify_critical(
    db: AsyncSession, email_sender: EmailSender, *, organization_id: uuid.UUID,
    user_id: uuid.UUID, user_email: str, type_: str, title: str, body: str,
    related_entity_type: str, related_entity_id: uuid.UUID,
) -> None:
    """ADR-0024: every critical notification gets an in_app row (unchanged UI behavior) PLUS an
    email-channel row whose creation unconditionally triggers the (dev-mode) email stand-in --
    independent of any per-user mute preference, which only ever affects what GET /notifications
    *displays* (Assumption 7)."""
    db.add(Notification(
        organization_id=organization_id, user_id=user_id, type=type_, severity="critical",
        title=title, body=body, related_entity_type=related_entity_type,
        related_entity_id=related_entity_id, channel="in_app", status="sent",
    ))
    email_sender.send(to=user_email, subject=title, body=body)
    db.add(Notification(
        organization_id=organization_id, user_id=user_id, type=type_, severity="critical",
        title=title, body=body, related_entity_type=related_entity_type,
        related_entity_id=related_entity_id, channel="email", status="sent",
    ))
```

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/integration/test_notifications_dispatch.py -x`
Expected: PASS

**Step 5: Commit**
`git add backend/app/notifications/dispatch.py backend/tests/integration/test_notifications_dispatch.py && git commit -m "feat: add notify_critical shared dispatch helper (in_app + email stub)"`

---

### Task 32: Wire `notify_critical` into `integration_polling.py`

**Files:**
- Modify: `backend/app/jobs/integration_polling.py`
- Test: `backend/tests/integration/test_run_integration_polling_job.py` (extend)

**Step 1: Write the failing test**
Append a new test function to the existing file:
```python
@pytest.mark.asyncio
async def test_integration_down_notification_also_gets_an_email_row(monkeypatch):
    from app.jobs import integration_polling
    from app.notifications.email_sender import LogEmailSender

    sender = LogEmailSender()
    monkeypatch.setattr(integration_polling, "_email_sender", sender)

    # ... reuse this file's own existing setup helper to create a stale integration with an
    # active org_admin membership, then call poll_integrations_for_organization exactly as the
    # existing "writes an integration_down notification" test above does ...

    rows = (await db.execute(
        select(Notification).where(Notification.type == "integration_down")
    )).scalars().all()
    channels = {r.channel for r in rows}
    assert channels == {"in_app", "email"}
    assert len(sender.sent) >= 1
```
(Write this using this file's own existing fixtures/session setup exactly — do not duplicate the
whole stale-integration setup; reuse the helper function the existing
`test_integration_down_notification_is_created_when_stale` test already uses.)

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_run_integration_polling_job.py -x`
Expected: FAIL — only an `in_app` row exists.

**Step 3: Write minimal implementation**
In `backend/app/jobs/integration_polling.py`, replace the direct `Notification(...)` construction
for `integration_down` with a call to `notify_critical`:
```python
from app.notifications.dispatch import notify_critical
from app.notifications.email_sender import LogEmailSender

_email_sender = LogEmailSender()  # module-level singleton; tests monkeypatch this attribute,
# mirroring connector_factory's own "looked up by name at call time" pattern.

# ... inside the loop that currently does `session.add(Notification(...))` for integration_down:
        await notify_critical(
            session, email_sender=_email_sender, organization_id=integration.organization_id,
            user_id=user_id, user_email=user_email,
            type_=INTEGRATION_DOWN_NOTIFICATION_TYPE,
            title="Integração sem comunicação",
            body=f"A integração '{integration.name}' está sem leituras há mais que o intervalo "
                 f"esperado.",
            related_entity_type="integrations", related_entity_id=integration.id,
        )
```
(`user_email` must be fetched alongside `user_id` wherever the existing code resolves
`_org_admin_user_ids` — extend that helper, or a sibling lookup, to also return each admin's
email; the existing dedup-by-unacknowledged-existence check, Assumption 5 of ADR-0021, is
unchanged — it still checks for an existing **in_app** `integration_down` notification before
calling `notify_critical` at all, so no double-dispatch happens across runs.)

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/integration/test_run_integration_polling_job.py -x`
Expected: PASS. Re-run the full M8-3/M8-4 suite:
`cd backend && pytest tests/ -k "integration_polling or m8_4" -x`
Expected: PASS (no regression).

**Step 5: Commit**
`git add backend/app/jobs/integration_polling.py backend/tests/integration/test_run_integration_polling_job.py && git commit -m "feat: dispatch integration_down notifications through notify_critical (email stub)"`

---

### Task 33: `app/jobs/notification_escalation.py`

**Files:**
- Create: `backend/app/jobs/notification_escalation.py`
- Test: `backend/tests/integration/test_run_notification_escalation_job.py`

**Step 1: Write the failing test**
```python
import uuid
from datetime import datetime, timedelta, timezone
import pytest
from sqlalchemy import select, update
from app.db import AsyncSessionLocal, tenant_scoped_session
from app.jobs.notification_escalation import escalate_stale_critical_notifications_for_organization
from app.models.membership import Membership
from app.models.notification import Notification
from app.models.organization import Organization
from app.models.role import Role
from app.models.user import User


async def _org_admin_setup(suffix):
    async with AsyncSessionLocal() as session:
        org = Organization(name=f"Escalation Org {suffix}")
        session.add(org)
        await session.flush()
        role = (await session.execute(
            select(Role).where(Role.name == "org_admin", Role.organization_id.is_(None))
        )).scalar_one()
        recipient = User(email=f"escalation-recipient-{suffix}@test.local")
        admin = User(email=f"escalation-admin-{suffix}@test.local")
        session.add_all([recipient, admin])
        await session.flush()
        session.add(Membership(organization_id=org.id, user_id=admin.id, role_id=role.id,
                                status="active"))
        await session.commit()
        return org.id, recipient.id, admin.id


@pytest.mark.asyncio
async def test_a_stale_critical_notification_escalates_to_an_org_admin():
    suffix = uuid.uuid4()
    org_id, recipient_id, admin_id = await _org_admin_setup(suffix)
    stale_created_at = datetime.now(timezone.utc) - timedelta(hours=5)

    async for session in tenant_scoped_session(str(org_id)):
        notif = Notification(
            organization_id=org_id, user_id=recipient_id, type="integration_down",
            severity="critical", title="t", body="b", channel="in_app", status="sent",
        )
        session.add(notif)
        await session.flush()
        await session.execute(
            update(Notification).where(Notification.id == notif.id)
            .values(created_at=stale_created_at))
        await session.commit()
        notif_id = notif.id

    escalated = await escalate_stale_critical_notifications_for_organization(str(org_id))
    assert escalated == 1

    async for session in tenant_scoped_session(str(org_id)):
        original = (await session.execute(
            select(Notification).where(Notification.id == notif_id))).scalar_one()
        assert original.status == "escalated"
        assert original.escalated_to_user_id == admin_id

        escalation_rows = (await session.execute(
            select(Notification).where(Notification.type == "escalation",
                                        Notification.user_id == admin_id))).scalars().all()
        assert len(escalation_rows) == 1


@pytest.mark.asyncio
async def test_a_fresh_critical_notification_does_not_escalate():
    suffix = uuid.uuid4()
    org_id, recipient_id, _ = await _org_admin_setup(suffix)
    async for session in tenant_scoped_session(str(org_id)):
        session.add(Notification(
            organization_id=org_id, user_id=recipient_id, type="integration_down",
            severity="critical", title="t", body="b", channel="in_app", status="sent",
        ))
        await session.commit()

    escalated = await escalate_stale_critical_notifications_for_organization(str(org_id))
    assert escalated == 0


@pytest.mark.asyncio
async def test_escalation_is_idempotent_across_runs():
    suffix = uuid.uuid4()
    org_id, recipient_id, _ = await _org_admin_setup(suffix)
    stale_created_at = datetime.now(timezone.utc) - timedelta(hours=5)
    async for session in tenant_scoped_session(str(org_id)):
        notif = Notification(
            organization_id=org_id, user_id=recipient_id, type="integration_down",
            severity="critical", title="t", body="b", channel="in_app", status="sent",
        )
        session.add(notif)
        await session.flush()
        await session.execute(
            update(Notification).where(Notification.id == notif.id)
            .values(created_at=stale_created_at))
        await session.commit()

    first = await escalate_stale_critical_notifications_for_organization(str(org_id))
    second = await escalate_stale_critical_notifications_for_organization(str(org_id))
    assert first == 1
    assert second == 0  # already 'escalated', no longer matches WHERE status='sent'
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_run_notification_escalation_job.py -x`
Expected: FAIL — module not found.

**Step 3: Write minimal implementation**
```python
# backend/app/jobs/notification_escalation.py
from datetime import datetime, timezone
from sqlalchemy import select
from app.analytics.notification_escalation import is_escalation_due
from app.db import tenant_scoped_session
from app.models.membership import Membership
from app.models.notification import Notification
from app.models.role import Role

ESCALATION_NOTIFICATION_TYPE = "escalation"


async def _earliest_org_admin_user_id(session, organization_id):
    role = (await session.execute(
        select(Role).where(Role.name == "org_admin", Role.organization_id.is_(None))
    )).scalar_one_or_none()
    if role is None:
        return None
    membership = (await session.execute(
        select(Membership).where(
            Membership.organization_id == organization_id, Membership.role_id == role.id,
            Membership.status == "active",
        ).order_by(Membership.joined_at.asc().nullsfirst())
    )).scalars().first()
    return membership.user_id if membership else None


async def escalate_stale_critical_notifications_for_organization(organization_id: str) -> int:
    """M9-2: walks every `critical`, still-`status='sent'` notification older than
    ESCALATION_AFTER_HOURS, flips it to `status='escalated'`/`escalated_to_user_id`, and writes a
    fresh `type='escalation'` notification addressed to that admin (ADR-0025). Idempotent by
    construction: once a row's own status flips to 'escalated' inside this run, it no longer
    matches this function's own WHERE clause on a later run."""
    now = datetime.now(timezone.utc)
    escalated_count = 0
    async for session in tenant_scoped_session(organization_id):
        admin_user_id = await _earliest_org_admin_user_id(session, organization_id)
        if admin_user_id is None:
            return 0  # nowhere to escalate to -- documented edge case (ADR-0025), skip silently.

        candidates = (await session.execute(
            select(Notification).where(
                Notification.organization_id == organization_id,
                Notification.severity == "critical", Notification.status == "sent",
            )
        )).scalars().all()
        for notif in candidates:
            if not is_escalation_due(notif.created_at, now):
                continue
            notif.status = "escalated"
            notif.escalated_to_user_id = admin_user_id
            session.add(Notification(
                organization_id=organization_id, user_id=admin_user_id,
                type=ESCALATION_NOTIFICATION_TYPE, severity="critical",
                title=f"Escalonado: {notif.title}",
                body=f"Notificação crítica sem confirmação há mais de 4h: {notif.body}",
                related_entity_type=notif.related_entity_type,
                related_entity_id=notif.related_entity_id,
                channel="in_app", status="sent",
            ))
            escalated_count += 1
        await session.commit()
    return escalated_count
```

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/integration/test_run_notification_escalation_job.py -x`
Expected: PASS

**Step 5: Commit**
`git add backend/app/jobs/notification_escalation.py backend/tests/integration/test_run_notification_escalation_job.py && git commit -m "feat: add notification escalation job (M9-2)"`

---

### Task 34: `scripts/run_notification_escalation.py` CLI wrapper

**Files:**
- Create: `backend/scripts/run_notification_escalation.py`
- Test: `backend/tests/test_run_notification_escalation_script.py`

**Step 1: Write the failing test**
```python
import asyncio
from unittest.mock import AsyncMock, patch


def test_main_calls_the_job_for_every_organization():
    from scripts.run_notification_escalation import main
    with patch("scripts.run_notification_escalation.list_organization_ids",
               new=AsyncMock(return_value=["org-1", "org-2"])), \
         patch("scripts.run_notification_escalation.escalate_stale_critical_notifications_for_organization",
               new=AsyncMock(return_value=0)) as mock_escalate:
        asyncio.run(main())
    assert mock_escalate.await_count == 2
```
(Mirrors `scripts/run_integration_polling.py`'s own existing test shape exactly — check that
file's test for the precise `list_organization_ids` helper name already shared across scripts
and reuse it rather than inventing a new one.)

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/test_run_notification_escalation_script.py -x`
Expected: FAIL — module not found.

**Step 3: Write minimal implementation**
```python
# backend/scripts/run_notification_escalation.py
import asyncio
from app.jobs.notification_escalation import escalate_stale_critical_notifications_for_organization
from scripts._shared import list_organization_ids  # existing helper shared by every job script


async def main() -> None:
    for org_id in await list_organization_ids():
        await escalate_stale_critical_notifications_for_organization(org_id)


if __name__ == "__main__":
    asyncio.run(main())
```
(If `scripts/_shared.py::list_organization_ids` does not already exist under that exact name,
inspect `scripts/run_integration_polling.py`/`scripts/run_action_plan_overdue.py` first and reuse
whatever shared helper they already call — never duplicate an "every organization" query inline.)

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/test_run_notification_escalation_script.py -x`
Expected: PASS

**Step 5: Commit**
`git add backend/scripts/run_notification_escalation.py backend/tests/test_run_notification_escalation_script.py && git commit -m "feat: add run_notification_escalation CLI wrapper"`

---

### Task 35: `GET`/`PATCH /notification-preferences`

**Files:**
- Modify: `backend/app/api/routes_notifications.py`
- Test: `backend/tests/integration/test_notification_preferences_route.py`

**Step 1: Write the failing test**
```python
import pytest
from httpx import ASGITransport, AsyncClient
from app.main import app
from app.auth.cookies import COOKIE_NAME
from tests.integration.test_meters_route_create import _admin_cookie


@pytest.mark.asyncio
async def test_get_notification_preferences_defaults_to_no_muted_severities(monkeypatch):
    cookie, _ = await _admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/notification-preferences", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 200
    assert resp.json()["muted_severities"] == []


@pytest.mark.asyncio
async def test_patch_can_mute_low_without_confirmation(monkeypatch):
    cookie, _ = await _admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.patch(
            "/notification-preferences", json={"muted_severities": ["low"]},
            cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 200
    assert resp.json()["muted_severities"] == ["low"]


@pytest.mark.asyncio
async def test_patch_rejects_muting_critical_without_confirmation(monkeypatch):
    cookie, _ = await _admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.patch(
            "/notification-preferences", json={"muted_severities": ["critical"]},
            cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_patch_allows_muting_critical_with_confirmation(monkeypatch):
    cookie, _ = await _admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.patch(
            "/notification-preferences",
            json={"muted_severities": ["critical"], "confirm_critical_mute": True},
            cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 200
    assert resp.json()["muted_severities"] == ["critical"]
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_notification_preferences_route.py -x`
Expected: FAIL — `404 Not Found`

**Step 3: Write minimal implementation**
Append to `backend/app/api/routes_notifications.py`:
```python
from pydantic import BaseModel
from app.analytics.notification_mute import validate_mute_request
from app.models.notification_preference import NotificationPreference


async def _get_or_create_preference(db, organization_id, user_id) -> NotificationPreference:
    pref = (await db.execute(
        select(NotificationPreference).where(
            NotificationPreference.organization_id == organization_id,
            NotificationPreference.user_id == user_id)
    )).scalar_one_or_none()
    if pref is None:
        pref = NotificationPreference(organization_id=organization_id, user_id=user_id,
                                        muted_severities=[])
        db.add(pref)
        await db.flush()
    return pref


@router.get("/notification-preferences")
async def get_notification_preferences(
    session: dict = Depends(require_permission("notification_preferences.manage")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    user_id = uuid.UUID(session["user_id"])
    pref = await _get_or_create_preference(db, organization_id, user_id)
    await db.commit()
    return {"muted_severities": pref.muted_severities}


class PatchNotificationPreferencesRequest(BaseModel):
    muted_severities: list[str]
    confirm_critical_mute: bool = False


@router.patch("/notification-preferences")
async def patch_notification_preferences(
    payload: PatchNotificationPreferencesRequest,
    session: dict = Depends(require_permission("notification_preferences.manage")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    user_id = uuid.UUID(session["user_id"])
    pref = await _get_or_create_preference(db, organization_id, user_id)

    decision = validate_mute_request(
        current=pref.muted_severities, requested=payload.muted_severities,
        confirm_critical_mute=payload.confirm_critical_mute)
    if not decision.allowed:
        raise HTTPException(status_code=422, detail=decision.reason)

    pref.muted_severities = decision.muted_severities
    await db.commit()
    return {"muted_severities": pref.muted_severities}
```

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/integration/test_notification_preferences_route.py -x`
Expected: PASS

**Step 5: Commit**
`git add backend/app/api/routes_notifications.py backend/tests/integration/test_notification_preferences_route.py && git commit -m "feat: add GET/PATCH /notification-preferences"`

---

### Task 36: `GET /notifications` respects muted severities by default

**Files:**
- Modify: `backend/app/api/routes_notifications.py`
- Test: `backend/tests/integration/test_notifications_mute_filter.py`

**Step 1: Write the failing test**
```python
import pytest
from httpx import ASGITransport, AsyncClient
from app.main import app
from app.auth.cookies import COOKIE_NAME
from app.db import tenant_scoped_session
from app.models.notification import Notification
from tests.integration.test_meters_route_create import _admin_cookie
from app.db import AsyncSessionLocal
from sqlalchemy import select
from app.models.membership import Membership
from app.models.user import User
from app.seed import DEMO_USER_EMAIL


@pytest.mark.asyncio
async def test_a_muted_severity_is_excluded_by_default_and_included_with_include_muted(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)

    async with AsyncSessionLocal() as session:
        admin = (await session.execute(select(User).where(User.email == DEMO_USER_EMAIL))).scalar_one()
        admin_id = admin.id

    async for db in tenant_scoped_session(org_id):
        db.add(Notification(
            organization_id=org_id, user_id=admin_id, type="system", severity="low",
            title="low severity test", body="b", channel="in_app", status="sent"))
        await db.commit()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        await client.patch("/notification-preferences", json={"muted_severities": ["low"]},
                            cookies={COOKIE_NAME: cookie})
        default_resp = await client.get("/notifications", cookies={COOKIE_NAME: cookie})
        included_resp = await client.get("/notifications?include_muted=true",
                                          cookies={COOKIE_NAME: cookie})

    default_titles = [n["title"] for n in default_resp.json()["notifications"]]
    included_titles = [n["title"] for n in included_resp.json()["notifications"]]
    assert "low severity test" not in default_titles
    assert "low severity test" in included_titles
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_notifications_mute_filter.py -x`
Expected: FAIL — the muted notification still shows up by default.

**Step 3: Write minimal implementation**
In `backend/app/api/routes_notifications.py`'s `list_notifications`, add an `include_muted` query
parameter and filter by the caller's own `NotificationPreference.muted_severities` when it is
`False`:
```python
@router.get("/notifications")
async def list_notifications(
    status_filter: str | None = Query(default=None, alias="status"),
    include_muted: bool = Query(default=False),
    session: dict = Depends(require_permission("notifications.read")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    user_id = uuid.UUID(session["user_id"])
    query = select(Notification).where(
        Notification.organization_id == organization_id, Notification.user_id == user_id)
    if status_filter is not None:
        query = query.where(Notification.status == status_filter)
    if not include_muted:
        pref = (await db.execute(
            select(NotificationPreference).where(
                NotificationPreference.organization_id == organization_id,
                NotificationPreference.user_id == user_id)
        )).scalar_one_or_none()
        if pref and pref.muted_severities:
            query = query.where(Notification.severity.notin_(pref.muted_severities))
    rows = (await db.execute(query.order_by(Notification.created_at.desc()))).scalars().all()
    if not rows:
        return {"is_empty": True, "notifications": []}
    return {"is_empty": False, "notifications": [_notification_to_dict(n) for n in rows]}
```

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/integration/test_notifications_mute_filter.py -x`
Expected: PASS. Re-run the full notifications suite to confirm no regression:
`cd backend && pytest tests/ -k notifications -x`

**Step 5: Commit**
`git add backend/app/api/routes_notifications.py backend/tests/integration/test_notifications_mute_filter.py && git commit -m "feat: GET /notifications excludes muted severities by default (?include_muted=true to override)"`

---

### Task 37: `GET /memberships` enriched with user/role info

**Files:**
- Modify: `backend/app/api/routes_memberships.py`
- Test: `backend/tests/integration/test_memberships_list_enriched.py`

**Step 1: Write the failing test**
```python
import pytest
from httpx import ASGITransport, AsyncClient
from app.main import app
from app.auth.cookies import COOKIE_NAME
from tests.integration.test_meters_route_create import _admin_cookie


@pytest.mark.asyncio
async def test_list_memberships_includes_user_email_and_role_name(monkeypatch):
    cookie, _ = await _admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/memberships", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 200
    rows = resp.json()
    admin_row = next(r for r in rows if r["role_name"] == "org_admin")
    assert "@" in admin_row["user_email"]
    assert admin_row["status"] == "active"
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_memberships_list_enriched.py -x`
Expected: FAIL — `KeyError: 'role_name'`

**Step 3: Write minimal implementation**
Replace `list_memberships` in `backend/app/api/routes_memberships.py`:
```python
from app.models.role import Role
from app.models.user import User


@router.get("/memberships")
async def list_memberships(
    session: dict = Depends(require_permission("users.manage")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    rows = (await db.execute(
        select(Membership, User.email, User.full_name, Role.name)
        .join(User, User.id == Membership.user_id)
        .join(Role, Role.id == Membership.role_id)
        .where(Membership.organization_id == organization_id)
    )).all()
    return [
        {"id": str(m.id), "user_id": str(m.user_id), "user_email": email,
         "user_full_name": full_name, "role_id": str(m.role_id), "role_name": role_name,
         "status": m.status}
        for m, email, full_name, role_name in rows
    ]
```

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/integration/test_memberships_list_enriched.py -x`
Expected: PASS. Re-run `pytest tests/ -k memberships -x` to confirm no regression against the
existing `test_memberships_route_rbac.py`/`test_memberships_route_enforces_rls.py`.

**Step 5: Commit**
`git add backend/app/api/routes_memberships.py backend/tests/integration/test_memberships_list_enriched.py && git commit -m "feat: enrich GET /memberships with user email/name and role name"`

---

### Task 38: `PATCH /memberships/{id}` — change role or deactivate a user

**Files:**
- Modify: `backend/app/api/routes_memberships.py`
- Test: `backend/tests/integration/test_memberships_patch_route.py`

**Step 1: Write the failing test**
```python
import uuid
import pytest
from httpx import ASGITransport, AsyncClient
from app.main import app
from app.auth.cookies import COOKIE_NAME
from app.db import AsyncSessionLocal
from app.models.membership import Membership
from app.models.role import Role
from app.models.user import User
from tests.integration.test_meters_route_create import _admin_cookie


@pytest.mark.asyncio
async def test_patch_memberships_deactivates_a_user(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    suffix = uuid.uuid4()
    async with AsyncSessionLocal() as session:
        role = (await session.execute(
            select_role := __import__("sqlalchemy").select(Role).where(
                Role.name == "facility_manager", Role.organization_id.is_(None)))
        ).scalar_one()
        user = User(email=f"patch-membership-{suffix}@test.local")
        session.add(user)
        await session.flush()
        membership = Membership(organization_id=uuid.UUID(org_id), user_id=user.id,
                                  role_id=role.id, status="active")
        session.add(membership)
        await session.commit()
        membership_id = membership.id

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.patch(
            f"/memberships/{membership_id}", json={"status": "removed"},
            cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 200
    assert resp.json()["status"] == "removed"


@pytest.mark.asyncio
async def test_patch_memberships_changes_role(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    suffix = uuid.uuid4()
    from sqlalchemy import select as sa_select
    async with AsyncSessionLocal() as session:
        old_role = (await session.execute(
            sa_select(Role).where(Role.name == "facility_manager", Role.organization_id.is_(None))
        )).scalar_one()
        new_role = (await session.execute(
            sa_select(Role).where(Role.name == "auditor", Role.organization_id.is_(None))
        )).scalar_one()
        user = User(email=f"patch-role-{suffix}@test.local")
        session.add(user)
        await session.flush()
        membership = Membership(organization_id=uuid.UUID(org_id), user_id=user.id,
                                  role_id=old_role.id, status="active")
        session.add(membership)
        await session.commit()
        membership_id, new_role_id = membership.id, new_role.id

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.patch(
            f"/memberships/{membership_id}", json={"role_id": str(new_role_id)},
            cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 200
    assert resp.json()["role_id"] == str(new_role_id)


@pytest.mark.asyncio
async def test_patch_memberships_from_another_org_is_rejected_with_404(monkeypatch):
    cookie, _ = await _admin_cookie(monkeypatch)
    from app.models.organization import Organization
    suffix = uuid.uuid4()
    from sqlalchemy import select as sa_select
    async with AsyncSessionLocal() as session:
        org_b = Organization(name=f"Membership Patch Iso B {suffix}")
        session.add(org_b)
        await session.flush()
        role = (await session.execute(
            sa_select(Role).where(Role.name == "auditor", Role.organization_id.is_(None))
        )).scalar_one()
        user_b = User(email=f"patch-membership-isob-{suffix}@test.local")
        session.add(user_b)
        await session.flush()
        membership_b = Membership(organization_id=org_b.id, user_id=user_b.id, role_id=role.id,
                                    status="active")
        session.add(membership_b)
        await session.commit()
        membership_b_id = membership_b.id

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.patch(
            f"/memberships/{membership_b_id}", json={"status": "removed"},
            cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 404
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_memberships_patch_route.py -x`
Expected: FAIL — `404/405 Method Not Allowed` for `PATCH /memberships/{id}`.

**Step 3: Write minimal implementation**
Append to `backend/app/api/routes_memberships.py`:
```python
class PatchMembershipRequest(BaseModel):
    role_id: uuid.UUID | None = None
    status: str | None = None


@router.patch("/memberships/{membership_id}")
async def patch_membership(
    membership_id: uuid.UUID,
    payload: PatchMembershipRequest,
    session: dict = Depends(require_permission("users.manage")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    membership = (await db.execute(
        select(Membership).where(Membership.id == membership_id,
                                  Membership.organization_id == organization_id)
    )).scalar_one_or_none()
    if membership is None:
        raise HTTPException(status_code=404, detail="membership not found")
    if payload.role_id is not None:
        membership.role_id = payload.role_id
    if payload.status is not None:
        membership.status = payload.status
    await db.commit()
    return {"id": str(membership.id), "user_id": str(membership.user_id),
            "role_id": str(membership.role_id), "status": membership.status}
```

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/integration/test_memberships_patch_route.py -x`
Expected: PASS

**Step 5: Commit**
`git add backend/app/api/routes_memberships.py backend/tests/integration/test_memberships_patch_route.py && git commit -m "feat: add PATCH /memberships/{id} for role change and deactivation"`

---

### Task 39: `GET /roles` — read-only permission catalog (tela 25)

**Files:**
- Create: `backend/app/api/routes_roles.py`
- Modify: `backend/app/main.py`
- Test: `backend/tests/integration/test_roles_route.py`

**Step 1: Write the failing test**
```python
import pytest
from httpx import ASGITransport, AsyncClient
from app.main import app
from app.auth.cookies import COOKIE_NAME
from tests.integration.test_meters_route_create import _admin_cookie


@pytest.mark.asyncio
async def test_get_roles_lists_every_system_role_with_its_permissions(monkeypatch):
    cookie, _ = await _admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/roles", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 200
    roles_by_name = {r["name"]: r for r in resp.json()}
    assert "org_admin" in roles_by_name
    assert "integrations.manage" in roles_by_name["org_admin"]["permissions"]
    assert "integrations.manage" not in roles_by_name["facility_manager"]["permissions"]
    # platform_admin is a system role too but is never relevant to a client-org admin's own
    # screen -- it is still returned here (roles.read has no organization scoping of its own,
    # since roles/permissions are global catalog data), but this test only asserts the four
    # client roles are present and correctly scoped.


@pytest.mark.asyncio
async def test_get_roles_requires_roles_read_permission(monkeypatch):
    # facility_manager does not have roles.read (org_admin-only, Assumption 23)
    from app.db import AsyncSessionLocal
    from sqlalchemy import select
    from app.models.membership import Membership
    from app.models.user import User
    from app.seed import DEMO_USER_EMAIL
    cookie, org_id = await _admin_cookie(monkeypatch)
    # Demote the demo admin's role to facility_manager for this test only, via a throwaway
    # second membership on a second user, mirroring this codebase's own cross-role test pattern.
    import uuid
    from fakeredis.aioredis import FakeRedis
    from app.auth import dependencies
    from app.auth.session import SessionStore
    from app.auth.cookies import sign_session_id
    from app.models.role import Role

    suffix = uuid.uuid4()
    async with AsyncSessionLocal() as session:
        role = (await session.execute(
            select(Role).where(Role.name == "facility_manager", Role.organization_id.is_(None))
        )).scalar_one()
        user = User(email=f"roles-route-fm-{suffix}@test.local")
        session.add(user)
        await session.flush()
        session.add(Membership(organization_id=uuid.UUID(org_id), user_id=user.id,
                                role_id=role.id, status="active"))
        await session.commit()
        user_id = user.id

    fake = FakeRedis()
    monkeypatch.setattr(dependencies, "get_redis", lambda: fake)
    store = SessionStore(fake)
    session_id = await store.create({"user_id": str(user_id), "organization_id": org_id})
    fm_cookie = sign_session_id(session_id)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/roles", cookies={COOKIE_NAME: fm_cookie})
    assert resp.status_code == 403
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_roles_route.py -x`
Expected: FAIL — `404 Not Found`

**Step 3: Write minimal implementation**
```python
# backend/app/api/routes_roles.py
from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.auth.dependencies import require_permission
from app.db import get_db_for_session
from app.models.permission import Permission
from app.models.role import Role
from app.models.role_permission import RolePermission

router = APIRouter(tags=["roles"])


@router.get("/roles")
async def list_roles(
    session: dict = Depends(require_permission("roles.read")),
    db: AsyncSession = Depends(get_db_for_session),
):
    # Roles/permissions are global catalog data (organization_id IS NULL for every system role),
    # so this is not organization-scoped the way most routes are -- roles.read itself is what
    # gates who may view the catalog at all.
    roles = (await db.execute(select(Role).where(Role.organization_id.is_(None)))).scalars().all()
    result = []
    for role in roles:
        codes = (await db.execute(
            select(Permission.code)
            .join(RolePermission, RolePermission.permission_id == Permission.id)
            .where(RolePermission.role_id == role.id)
        )).scalars().all()
        result.append({"id": str(role.id), "name": role.name, "permissions": sorted(codes)})
    return result
```
Add the router to `backend/app/main.py`.

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/integration/test_roles_route.py -x`
Expected: PASS

**Step 5: Commit**
`git add backend/app/api/routes_roles.py backend/app/main.py backend/tests/integration/test_roles_route.py && git commit -m "feat: add GET /roles read-only permission catalog (tela 25)"`

---

### Task 40: `GET`/`PATCH /organizations/me` (tela 26)

**Files:**
- Create: `backend/app/api/routes_organizations.py`
- Modify: `backend/app/main.py`
- Test: `backend/tests/integration/test_organizations_me_route.py`

**Step 1: Write the failing test**
```python
import pytest
from httpx import ASGITransport, AsyncClient
from app.main import app
from app.auth.cookies import COOKIE_NAME
from tests.integration.test_meters_route_create import _admin_cookie


@pytest.mark.asyncio
async def test_get_organizations_me_returns_current_org_settings(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/organizations/me", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 200
    assert resp.json()["id"] == org_id
    assert "timezone" in resp.json()
    assert resp.json()["retention_policy"] == {}


@pytest.mark.asyncio
async def test_patch_organizations_me_updates_timezone_and_retention_policy(monkeypatch):
    cookie, _ = await _admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.patch(
            "/organizations/me",
            json={"timezone": "America/Recife", "retention_policy": {"months": 36}},
            cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 200
    assert resp.json()["timezone"] == "America/Recife"
    assert resp.json()["retention_policy"] == {"months": 36}
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_organizations_me_route.py -x`
Expected: FAIL — `404 Not Found`

**Step 3: Write minimal implementation**
```python
# backend/app/api/routes_organizations.py
import uuid
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.auth.dependencies import require_permission
from app.db import get_db_for_session
from app.models.organization import Organization

router = APIRouter(tags=["organizations"])


def _org_to_dict(org: Organization) -> dict:
    return {"id": str(org.id), "name": org.name, "legal_id": org.legal_id, "sector": org.sector,
            "status": org.status, "timezone": org.timezone,
            "retention_policy": org.retention_policy}


async def _get_my_org(db: AsyncSession, organization_id: uuid.UUID) -> Organization:
    org = (await db.execute(
        select(Organization).where(Organization.id == organization_id))).scalar_one_or_none()
    if org is None:
        raise HTTPException(status_code=404, detail="organization not found")
    return org


@router.get("/organizations/me")
async def get_my_organization(
    session: dict = Depends(require_permission("organizations.manage")),
    db: AsyncSession = Depends(get_db_for_session),
):
    org = await _get_my_org(db, uuid.UUID(session["organization_id"]))
    return _org_to_dict(org)


class PatchOrganizationRequest(BaseModel):
    timezone: str | None = None
    retention_policy: dict | None = None


@router.patch("/organizations/me")
async def patch_my_organization(
    payload: PatchOrganizationRequest,
    session: dict = Depends(require_permission("organizations.manage")),
    db: AsyncSession = Depends(get_db_for_session),
):
    org = await _get_my_org(db, uuid.UUID(session["organization_id"]))
    if payload.timezone is not None:
        org.timezone = payload.timezone
    if payload.retention_policy is not None:
        org.retention_policy = payload.retention_policy
    await db.commit()
    return _org_to_dict(org)
```
Add the router to `backend/app/main.py`.

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/integration/test_organizations_me_route.py -x`
Expected: PASS

**Step 5: Commit**
`git add backend/app/api/routes_organizations.py backend/app/main.py backend/tests/integration/test_organizations_me_route.py && git commit -m "feat: add GET/PATCH /organizations/me (tela 26)"`

---

### Task 41: `GET /audit-logs` (tela 27)

**Files:**
- Create: `backend/app/api/routes_audit.py`
- Modify: `backend/app/main.py`
- Test: `backend/tests/integration/test_audit_logs_route.py`

**Step 1: Write the failing test**
```python
import uuid
import pytest
from httpx import ASGITransport, AsyncClient
from app.main import app
from app.auth.cookies import COOKIE_NAME
from tests.integration.test_meters_route_create import _admin_cookie


@pytest.mark.asyncio
async def test_audit_logs_lists_entries_for_the_callers_own_organization(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    suffix = uuid.uuid4()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        await client.post("/sites", json={"name": f"Audit Route Site {suffix}", "area_m2": 10},
                           cookies={COOKIE_NAME: cookie})
        resp = await client.get("/audit-logs?entity_type=sites", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 200
    rows = resp.json()["audit_logs"]
    assert any(r["entity_type"] == "sites" and r["action"] == "create" for r in rows)


@pytest.mark.asyncio
async def test_audit_logs_never_shows_platform_level_null_org_rows(monkeypatch):
    # audit_logs.organization_id IS NULL for platform-level actions (data-model.md); the route's
    # own WHERE organization_id = <caller's org> clause naturally excludes NULL rows -- no
    # special-casing needed, but asserted explicitly here as a regression guard.
    cookie, _ = await _admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/audit-logs", cookies={COOKIE_NAME: cookie})
    assert all(r["organization_id"] is not None for r in resp.json()["audit_logs"])


@pytest.mark.asyncio
async def test_audit_logs_filters_by_period(monkeypatch):
    cookie, _ = await _admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get(
            "/audit-logs?start=2099-01-01&end=2099-12-31", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 200
    assert resp.json()["audit_logs"] == []  # nothing happened in the year 2099 yet
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_audit_logs_route.py -x`
Expected: FAIL — `404 Not Found`

**Step 3: Write minimal implementation**
```python
# backend/app/api/routes_audit.py
import uuid
from datetime import date
from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.auth.dependencies import require_permission
from app.db import get_db_for_session
from app.models.audit_log import AuditLog

router = APIRouter(tags=["audit"])


@router.get("/audit-logs")
async def list_audit_logs(
    user_id: uuid.UUID | None = Query(default=None),
    entity_type: str | None = Query(default=None),
    entity_id: uuid.UUID | None = Query(default=None),
    start: date | None = Query(default=None),
    end: date | None = Query(default=None),
    session: dict = Depends(require_permission("audit_logs.read")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    query = select(AuditLog).where(AuditLog.organization_id == organization_id)
    if user_id is not None:
        query = query.where(AuditLog.user_id == user_id)
    if entity_type is not None:
        query = query.where(AuditLog.entity_type == entity_type)
    if entity_id is not None:
        query = query.where(AuditLog.entity_id == entity_id)
    if start is not None:
        query = query.where(AuditLog.created_at >= start)
    if end is not None:
        query = query.where(AuditLog.created_at < end)
    rows = (await db.execute(query.order_by(AuditLog.created_at.desc()))).scalars().all()
    return {"audit_logs": [
        {"id": str(r.id), "organization_id": str(r.organization_id) if r.organization_id else None,
         "user_id": str(r.user_id) if r.user_id else None, "action": r.action,
         "entity_type": r.entity_type, "entity_id": str(r.entity_id),
         "created_at": r.created_at.isoformat()}
        for r in rows
    ]}
```
Add the router to `backend/app/main.py`. This is a pure `SELECT`-only route — no write path, per
M10-2's own "somente leitura" acceptance criterion; `audit_logs`' own append-only DB policy
(migration `0011`, Fase 2) already prevents any mutation regardless.

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/integration/test_audit_logs_route.py -x`
Expected: PASS

**Step 5: Commit**
`git add backend/app/api/routes_audit.py backend/app/main.py backend/tests/integration/test_audit_logs_route.py && git commit -m "feat: add GET /audit-logs read-only search (tela 27)"`

---

### Task 42: `GET /benchmarking` (M7-3)

**Files:**
- Create: `backend/app/api/routes_benchmarking.py`
- Modify: `backend/app/main.py`
- Test: `backend/tests/integration/test_benchmarking_route.py`

**Step 1: Write the failing test**
```python
import uuid
import pytest
from httpx import ASGITransport, AsyncClient
from app.main import app
from app.auth.cookies import COOKIE_NAME
from tests.integration.test_meters_route_create import _admin_cookie


@pytest.mark.asyncio
async def test_benchmarking_groups_sites_by_type_and_excludes_sites_without_occupancy_profile(monkeypatch):
    cookie, _ = await _admin_cookie(monkeypatch)
    suffix = uuid.uuid4()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        await client.post("/sites", json={
            "name": f"Bench Retail A {suffix}", "area_m2": 100, "type": "retail",
            "occupancy_profile": {"occupants": 10}}, cookies={COOKIE_NAME: cookie})
        await client.post("/sites", json={
            "name": f"Bench Retail B {suffix}", "area_m2": 200, "type": "retail"},
            cookies={COOKIE_NAME: cookie})  # no occupancy_profile -- must be excluded
        resp = await client.get("/benchmarking", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 200
    body = resp.json()
    excluded_names = [e["site_name"] for e in body["excluded"]]
    assert f"Bench Retail B {suffix}" in excluded_names
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_benchmarking_route.py -x`
Expected: FAIL — `404 Not Found`

**Step 3: Write minimal implementation**
```python
# backend/app/api/routes_benchmarking.py
import uuid
from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.analytics.benchmarking import SiteBenchmarkInput, compare_comparable_sites
from app.auth.dependencies import require_permission
from app.db import get_db_for_session
from app.models.energy_bill import EnergyBill
from app.models.site import Site
from app.models.utility_account import UtilityAccount

router = APIRouter(tags=["benchmarking"])


@router.get("/benchmarking")
async def get_benchmarking(
    session: dict = Depends(require_permission("benchmarking.read")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    sites = (await db.execute(select(Site).where(Site.organization_id == organization_id))).scalars().all()
    inputs = []
    for site in sites:
        total_consumption = (await db.execute(
            select(func.sum(EnergyBill.total_consumption))
            .join(UtilityAccount, UtilityAccount.id == EnergyBill.utility_account_id)
            .where(UtilityAccount.site_id == site.id, EnergyBill.status == "audited")
        )).scalar_one() or 0
        inputs.append(SiteBenchmarkInput(
            site_id=str(site.id), site_name=site.name, site_type=site.type,
            area_m2=site.area_m2, total_consumption_kwh=total_consumption,
            occupancy_profile=site.occupancy_profile))

    result = compare_comparable_sites(inputs)
    return {
        "groups": [
            {"site_type": g.site_type,
             "ranked": [{"rank": r.rank, "site_id": r.site_id, "site_name": r.site_name,
                         "kwh_per_m2": str(r.kwh_per_m2)} for r in g.ranked]}
            for g in result.groups
        ],
        "excluded": [{"site_id": e.site_id, "site_name": e.site_name, "reason": e.reason}
                      for e in result.excluded],
    }
```
Add the router to `backend/app/main.py`.

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/integration/test_benchmarking_route.py -x`
Expected: PASS

**Step 5: Commit**
`git add backend/app/api/routes_benchmarking.py backend/app/main.py backend/tests/integration/test_benchmarking_route.py && git commit -m "feat: add GET /benchmarking (M7-3)"`

---

### Task 43: `GET /reports/executive` (tela 20)

**Files:**
- Create: `backend/app/api/routes_reports.py`
- Modify: `backend/app/main.py`
- Test: `backend/tests/integration/test_reports_executive_route.py`

**Step 1: Write the failing test**
```python
import pytest
from httpx import ASGITransport, AsyncClient
from app.main import app
from app.auth.cookies import COOKIE_NAME
from tests.integration.test_meters_route_create import _admin_cookie


@pytest.mark.asyncio
async def test_executive_report_with_no_audited_bills_is_empty_not_fabricated(monkeypatch):
    cookie, _ = await _admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/reports/executive", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 200
    assert resp.json()["lines"] == []


@pytest.mark.asyncio
async def test_executive_report_lines_each_carry_a_traceable_source(monkeypatch):
    # Reuses this codebase's own existing audited-bill fixture helper (see
    # test_dashboard_executive_route.py for the exact audited-bill creation pattern) to produce
    # at least one audited energy_bills row, then asserts every returned line's source_ids is
    # non-empty -- never a fabricated number with no origin.
    cookie, _ = await _admin_cookie(monkeypatch)
    # ... create an audited bill exactly as test_dashboard_executive_route.py already does ...
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/reports/executive", cookies={COOKIE_NAME: cookie})
    for line in resp.json()["lines"]:
        assert line["source_ids"], f"line {line['label']!r} has no traceable source"
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_reports_executive_route.py -x`
Expected: FAIL — `404 Not Found`

**Step 3: Write minimal implementation**
```python
# backend/app/api/routes_reports.py
import uuid
from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.auth.dependencies import require_permission
from app.db import get_db_for_session
from app.models.energy_bill import EnergyBill
from app.models.savings_measurement import SavingsMeasurement
from app.models.site import Site
from app.models.utility_account import UtilityAccount
from app.reporting.report_builder import build_executive_report_lines

router = APIRouter(tags=["reports"])


def _line_to_dict(line) -> dict:
    return {"label": line.label, "value": line.value, "unit": line.unit,
            "source_table": line.source_table, "source_ids": line.source_ids}


@router.get("/reports/executive")
async def get_executive_report(
    session: dict = Depends(require_permission("reports.read")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    bill_rows = (await db.execute(
        select(EnergyBill.id, Site.name.label("site_name"), EnergyBill.total_amount,
               EnergyBill.total_consumption)
        .join(UtilityAccount, UtilityAccount.id == EnergyBill.utility_account_id)
        .join(Site, Site.id == UtilityAccount.site_id)
        .where(EnergyBill.organization_id == organization_id, EnergyBill.status == "audited")
    )).all()
    savings_rows = (await db.execute(
        select(SavingsMeasurement.id, Site.name.label("site_name"),
               SavingsMeasurement.verified_savings)
        .where(SavingsMeasurement.organization_id == organization_id,
               SavingsMeasurement.verified_savings.is_not(None))
    )).all()
    lines = build_executive_report_lines(
        [dict(id=str(r.id), site_name=r.site_name, total_amount=r.total_amount,
              total_consumption=r.total_consumption) for r in bill_rows],
        [dict(id=str(r.id), site_name=r.site_name, verified_savings=r.verified_savings)
         for r in savings_rows],
    )
    return {"lines": [_line_to_dict(l) for l in lines]}
```
Add the router to `backend/app/main.py`.

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/integration/test_reports_executive_route.py -x`
Expected: PASS

**Step 5: Commit**
`git add backend/app/api/routes_reports.py backend/app/main.py backend/tests/integration/test_reports_executive_route.py && git commit -m "feat: add GET /reports/executive with traceable lines (tela 20)"`

---

### Task 44: `GET /reports/technical` (tela 21)

**Files:**
- Modify: `backend/app/api/routes_reports.py`
- Test: `backend/tests/integration/test_reports_technical_route.py`

**Step 1: Write the failing test**
```python
import pytest
from httpx import ASGITransport, AsyncClient
from app.main import app
from app.auth.cookies import COOKIE_NAME
from tests.integration.test_meters_route_create import _admin_cookie


@pytest.mark.asyncio
async def test_technical_report_with_no_anomalies_or_audit_rows_is_empty(monkeypatch):
    cookie, _ = await _admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/reports/technical", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 200
    assert resp.json()["lines"] == []


@pytest.mark.asyncio
async def test_technical_report_includes_an_audit_line_for_a_recent_write(monkeypatch):
    cookie, _ = await _admin_cookie(monkeypatch)
    import uuid
    suffix = uuid.uuid4()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        await client.post("/sites", json={"name": f"Tech Report Site {suffix}", "area_m2": 10},
                           cookies={COOKIE_NAME: cookie})
        resp = await client.get("/reports/technical", cookies={COOKIE_NAME: cookie})
    assert any(l["source_table"] == "audit_logs" for l in resp.json()["lines"])
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_reports_technical_route.py -x`
Expected: FAIL — `404 Not Found`

**Step 3: Write minimal implementation**
Append to `backend/app/api/routes_reports.py`:
```python
from app.models.anomaly import Anomaly
from app.models.audit_log import AuditLog
from app.reporting.report_builder import build_technical_report_lines


@router.get("/reports/technical")
async def get_technical_report(
    session: dict = Depends(require_permission("reports.read")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    anomaly_rows = (await db.execute(
        select(Anomaly.id, Site.name.label("site_name"), Anomaly.severity,
               Anomaly.estimated_impact_amount)
        .join(Site, Site.id == Anomaly.site_id)
        .where(Anomaly.organization_id == organization_id)
    )).all()
    audit_rows = (await db.execute(
        select(AuditLog.id, AuditLog.action, AuditLog.entity_type, AuditLog.entity_id)
        .where(AuditLog.organization_id == organization_id)
        .order_by(AuditLog.created_at.desc()).limit(200)
    )).all()
    lines = build_technical_report_lines(
        [dict(id=str(r.id), site_name=r.site_name, severity=r.severity,
              estimated_impact_amount=r.estimated_impact_amount or 0) for r in anomaly_rows],
        [dict(id=str(r.id), action=r.action, entity_type=r.entity_type, entity_id=str(r.entity_id))
         for r in audit_rows],
    )
    return {"lines": [_line_to_dict(l) for l in lines]}
```

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/integration/test_reports_technical_route.py -x`
Expected: PASS

**Step 5: Commit**
`git add backend/app/api/routes_reports.py backend/tests/integration/test_reports_technical_route.py && git commit -m "feat: add GET /reports/technical (tela 21)"`

---

### Task 45: `POST /reports/{report_type}/export`

**Files:**
- Modify: `backend/app/api/routes_reports.py`
- Test: `backend/tests/integration/test_reports_export_route.py`

**Step 1: Write the failing test**
```python
import pytest
from httpx import ASGITransport, AsyncClient
from app.main import app
from app.auth.cookies import COOKIE_NAME
from tests.integration.test_meters_route_create import _admin_cookie


@pytest.mark.asyncio
async def test_export_executive_report_as_csv_persists_a_file_row(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(
            "/reports/executive/export?format=csv", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 201
    body = resp.json()
    assert body["organization_id"] == org_id
    assert body["purpose"] == "export"
    assert body["mime_type"] == "text/csv"


@pytest.mark.asyncio
async def test_export_executive_report_as_xlsx_and_pdf(monkeypatch):
    cookie, _ = await _admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        xlsx_resp = await client.post(
            "/reports/executive/export?format=xlsx", cookies={COOKIE_NAME: cookie})
        pdf_resp = await client.post(
            "/reports/executive/export?format=pdf", cookies={COOKIE_NAME: cookie})
    assert xlsx_resp.json()["mime_type"].endswith("sheet")
    assert pdf_resp.json()["mime_type"] == "application/pdf"


@pytest.mark.asyncio
async def test_export_rejects_an_unsupported_format(monkeypatch):
    cookie, _ = await _admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(
            "/reports/executive/export?format=docx", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_export_rejects_an_unsupported_report_type(monkeypatch):
    cookie, _ = await _admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(
            "/reports/bogus/export?format=csv", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 422
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_reports_export_route.py -x`
Expected: FAIL — `404 Not Found`

**Step 3: Write minimal implementation**
Append to `backend/app/api/routes_reports.py`:
```python
from fastapi import HTTPException, status
from app.models.file import File
from app.reporting.export_csv import export_csv
from app.reporting.export_pdf import export_pdf
from app.reporting.export_xlsx import export_xlsx
from app.storage import get_file_storage

SUPPORTED_REPORT_TYPES = ("executive", "technical")
EXPORTERS = {
    "csv": (export_csv, "text/csv", "csv"),
    "xlsx": (export_xlsx, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "xlsx"),
}


async def _lines_for(report_type: str, organization_id, db) -> list:
    if report_type == "executive":
        return (await get_executive_report(
            session={"organization_id": str(organization_id)}, db=db))["lines"]
    return (await get_technical_report(
        session={"organization_id": str(organization_id)}, db=db))["lines"]
    # NOTE: calling the route functions directly re-executes `require_permission(...)`'s own
    # Depends() wiring is bypassed here -- this helper is only ever called from inside another
    # route that has ALREADY checked `reports.export` (which implies `reports.read`'s own data
    # access), so this is safe reuse, not a permission bypass. A future cleanup could factor the
    # query logic into a shared, dependency-free function instead of calling route handlers
    # directly; left as a known simplification opportunity.


@router.post("/reports/{report_type}/export", status_code=status.HTTP_201_CREATED)
async def export_report(
    report_type: str,
    format: str = Query(...),
    session: dict = Depends(require_permission("reports.export")),
    db: AsyncSession = Depends(get_db_for_session),
):
    if report_type not in SUPPORTED_REPORT_TYPES:
        raise HTTPException(status_code=422, detail=f"unsupported report_type: {report_type!r}")
    organization_id = uuid.UUID(session["organization_id"])
    from app.reporting.report_builder import ReportLine
    line_dicts = await _lines_for(report_type, organization_id, db)
    lines = [ReportLine(**d) for d in line_dicts]

    if format == "pdf":
        content = export_pdf(lines, title=f"Relatório {report_type}")
        mime_type, ext = "application/pdf", "pdf"
    elif format in EXPORTERS:
        exporter, mime_type, ext = EXPORTERS[format]
        content = exporter(lines)
    else:
        raise HTTPException(status_code=422, detail=f"unsupported format: {format!r}")

    storage = get_file_storage()
    bucket_key = f"{organization_id}/reports/{report_type}-{uuid.uuid4()}.{ext}"
    storage.save(bucket_key, content)
    file_row = File(
        organization_id=organization_id, bucket_key=bucket_key,
        original_filename=f"{report_type}.{ext}", mime_type=mime_type, size_bytes=len(content),
        purpose="export",
    )
    db.add(file_row)
    await db.commit()
    return {"id": str(file_row.id), "organization_id": str(file_row.organization_id),
            "purpose": file_row.purpose, "mime_type": file_row.mime_type,
            "original_filename": file_row.original_filename}
```

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/integration/test_reports_export_route.py -x`
Expected: PASS

**Step 5: Commit**
`git add backend/app/api/routes_reports.py backend/tests/integration/test_reports_export_route.py && git commit -m "feat: add POST /reports/{report_type}/export (CSV/XLSX/PDF)"`

---

### Task 46: `GET /reports/exports/{file_id}/download`

**Files:**
- Modify: `backend/app/api/routes_reports.py`
- Test: `backend/tests/integration/test_reports_download_route.py`

**Step 1: Write the failing test**
```python
import pytest
from httpx import ASGITransport, AsyncClient
from app.main import app
from app.auth.cookies import COOKIE_NAME
from tests.integration.test_meters_route_create import _admin_cookie


@pytest.mark.asyncio
async def test_download_a_just_exported_report(monkeypatch):
    cookie, _ = await _admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        export_resp = await client.post(
            "/reports/executive/export?format=csv", cookies={COOKIE_NAME: cookie})
        file_id = export_resp.json()["id"]
        download_resp = await client.get(
            f"/reports/exports/{file_id}/download", cookies={COOKIE_NAME: cookie})
    assert download_resp.status_code == 200
    assert download_resp.headers["content-type"] == "text/csv"
    assert b"label,value,unit,source_table,source_ids" in download_resp.content


@pytest.mark.asyncio
async def test_downloading_a_non_export_file_is_rejected(monkeypatch):
    # Only files with purpose='export' are servable through this route -- a bill_source/evidence
    # file needs a different, more tightly-scoped download path (out of this phase's scope),
    # never this generic reports endpoint.
    cookie, org_id = await _admin_cookie(monkeypatch)
    from app.db import AsyncSessionLocal
    from app.models.file import File
    import uuid
    async with AsyncSessionLocal() as session:
        f = File(organization_id=uuid.UUID(org_id), bucket_key="x/y.csv",
                  original_filename="y.csv", mime_type="text/csv", size_bytes=1,
                  purpose="evidence")
        session.add(f)
        await session.commit()
        file_id = f.id

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get(f"/reports/exports/{file_id}/download", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_downloading_another_orgs_export_404s(monkeypatch):
    cookie, _ = await _admin_cookie(monkeypatch)
    import uuid
    from sqlalchemy import select
    from app.db import AsyncSessionLocal
    from app.models.file import File
    from app.models.organization import Organization

    suffix = uuid.uuid4()
    async with AsyncSessionLocal() as session:
        org_b = Organization(name=f"Reports Download Iso B {suffix}")
        session.add(org_b)
        await session.flush()
        f = File(organization_id=org_b.id, bucket_key="x/y.csv", original_filename="y.csv",
                  mime_type="text/csv", size_bytes=1, purpose="export")
        session.add(f)
        await session.commit()
        file_id = f.id

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get(f"/reports/exports/{file_id}/download", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 404
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_reports_download_route.py -x`
Expected: FAIL — `404` for a real reason now, but the happy-path test also 404s (no route yet).

**Step 3: Write minimal implementation**
Append to `backend/app/api/routes_reports.py`:
```python
from fastapi import Response


@router.get("/reports/exports/{file_id}/download")
async def download_report_export(
    file_id: uuid.UUID,
    session: dict = Depends(require_permission("reports.read")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    file_row = (await db.execute(
        select(File).where(File.id == file_id, File.organization_id == organization_id,
                            File.purpose == "export")
    )).scalar_one_or_none()
    if file_row is None:
        raise HTTPException(status_code=404, detail="export not found")
    storage = get_file_storage()
    content = storage.load(file_row.bucket_key)
    return Response(content=content, media_type=file_row.mime_type)
```

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/integration/test_reports_download_route.py -x`
Expected: PASS

**Step 5: Commit**
`git add backend/app/api/routes_reports.py backend/tests/integration/test_reports_download_route.py && git commit -m "feat: add GET /reports/exports/{file_id}/download, scoped to purpose='export'"`

---

### Task 47: `GET /platform/organizations` (tela 28, M10-3)

**Files:**
- Create: `backend/app/api/routes_platform.py`
- Modify: `backend/app/main.py`
- Test: `backend/tests/integration/test_platform_organizations_route.py`

**Step 1: Write the failing test**
```python
import pytest
from httpx import ASGITransport, AsyncClient
from app.main import app
from app.auth.cookies import COOKIE_NAME
from app.db import AsyncSessionLocal
from sqlalchemy import select
from app.models.membership import Membership
from app.models.user import User
from app.seed import PLATFORM_ADMIN_EMAIL, seed_all
from tests.integration.test_meters_route_create import _admin_cookie


async def _platform_admin_cookie(monkeypatch):
    from fakeredis.aioredis import FakeRedis
    from app.auth import dependencies
    from app.auth.session import SessionStore
    from app.auth.cookies import sign_session_id

    async with AsyncSessionLocal() as session:
        await seed_all(session)
        await session.commit()
        admin = (await session.execute(
            select(User).where(User.email == PLATFORM_ADMIN_EMAIL))).scalar_one()
        membership = (await session.execute(
            select(Membership).where(Membership.user_id == admin.id))).scalar_one()

    fake = FakeRedis()
    monkeypatch.setattr(dependencies, "get_redis", lambda: fake)
    store = SessionStore(fake)
    session_id = await store.create(
        {"user_id": str(admin.id), "organization_id": str(membership.organization_id)})
    return sign_session_id(session_id)


@pytest.mark.asyncio
async def test_platform_admin_sees_multiple_organizations(monkeypatch):
    cookie = await _platform_admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/platform/organizations", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 200
    names = [o["name"] for o in resp.json()["organizations"]]
    assert "VoltAI Demo Org" in names
    assert "VoltAI Platform" in names  # the platform org itself is also just a row in the table


@pytest.mark.asyncio
async def test_a_client_org_admin_cannot_reach_the_platform_screen(monkeypatch):
    cookie, _ = await _admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/platform/organizations", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 403
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_platform_organizations_route.py -x`
Expected: FAIL — `404 Not Found`

**Step 3: Write minimal implementation**
```python
# backend/app/api/routes_platform.py
import uuid
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from app.auth.dependencies import require_permission
from app.db import platform_scoped_session
from app.models.feature_flag import MODULE_KEYS, FeatureFlag
from app.models.organization import Organization

router = APIRouter(tags=["platform"])


@router.get("/platform/organizations")
async def list_all_organizations(
    session: dict = Depends(require_permission("platform.read")),
):
    async for db in platform_scoped_session():
        rows = (await db.execute(select(Organization))).scalars().all()
    return {"organizations": [
        {"id": str(o.id), "name": o.name, "status": o.status, "is_platform": o.is_platform}
        for o in rows
    ]}
```
Add the router to `backend/app/main.py`.

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/integration/test_platform_organizations_route.py -x`
Expected: PASS

**Step 5: Commit**
`git add backend/app/api/routes_platform.py backend/app/main.py backend/tests/integration/test_platform_organizations_route.py && git commit -m "feat: add GET /platform/organizations, platform_admin-only cross-org view (tela 28)"`

---

### Task 48: `GET`/`PATCH /platform/feature-flags` (M10-4 management surface)

**Files:**
- Modify: `backend/app/api/routes_platform.py`
- Test: `backend/tests/integration/test_platform_feature_flags_route.py`

**Step 1: Write the failing test**
```python
import pytest
from httpx import ASGITransport, AsyncClient
from app.main import app
from app.auth.cookies import COOKIE_NAME
from tests.integration.test_platform_organizations_route import _platform_admin_cookie
from tests.integration.test_meters_route_create import _admin_cookie


@pytest.mark.asyncio
async def test_platform_admin_can_disable_a_module_for_any_organization(monkeypatch):
    platform_cookie = await _platform_admin_cookie(monkeypatch)
    _, target_org_id = await _admin_cookie(monkeypatch)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        patch_resp = await client.patch(
            "/platform/feature-flags",
            json={"organization_id": target_org_id, "module_key": "m8_iot_integration_hub",
                  "enabled": False},
            cookies={COOKIE_NAME: platform_cookie})
        get_resp = await client.get(
            f"/platform/feature-flags?organization_id={target_org_id}",
            cookies={COOKIE_NAME: platform_cookie})
    assert patch_resp.status_code == 200
    flags = {f["module_key"]: f["enabled"] for f in get_resp.json()["flags"]}
    assert flags["m8_iot_integration_hub"] is False


@pytest.mark.asyncio
async def test_a_client_org_admin_cannot_toggle_feature_flags(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.patch(
            "/platform/feature-flags",
            json={"organization_id": org_id, "module_key": "m8_iot_integration_hub",
                  "enabled": False},
            cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 403
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_platform_feature_flags_route.py -x`
Expected: FAIL — `404 Not Found`

**Step 3: Write minimal implementation**
Append to `backend/app/api/routes_platform.py`:
```python
@router.get("/platform/feature-flags")
async def get_feature_flags_for_organization(
    organization_id: uuid.UUID,
    session: dict = Depends(require_permission("platform.read")),
):
    async for db in platform_scoped_session():
        rows = (await db.execute(
            select(FeatureFlag).where(FeatureFlag.organization_id == organization_id)
        )).scalars().all()
    by_key = {r.module_key: r.enabled for r in rows}
    return {"flags": [{"module_key": key, "enabled": by_key.get(key, True)}
                        for key in MODULE_KEYS]}


class PatchFeatureFlagRequest(BaseModel):
    organization_id: uuid.UUID
    module_key: str
    enabled: bool


@router.patch("/platform/feature-flags")
async def patch_feature_flag(
    payload: PatchFeatureFlagRequest,
    session: dict = Depends(require_permission("platform.manage")),
):
    if payload.module_key not in MODULE_KEYS:
        raise HTTPException(status_code=422, detail=f"unknown module_key: {payload.module_key!r}")
    async for db in platform_scoped_session():
        flag = (await db.execute(
            select(FeatureFlag).where(FeatureFlag.organization_id == payload.organization_id,
                                       FeatureFlag.module_key == payload.module_key)
        )).scalar_one_or_none()
        if flag is None:
            flag = FeatureFlag(organization_id=payload.organization_id,
                                module_key=payload.module_key, enabled=payload.enabled)
            db.add(flag)
        else:
            flag.enabled = payload.enabled
        await db.commit()
    return {"organization_id": str(payload.organization_id), "module_key": payload.module_key,
            "enabled": payload.enabled}
```

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/integration/test_platform_feature_flags_route.py -x`
Expected: PASS

**Step 5: Commit**
`git add backend/app/api/routes_platform.py backend/tests/integration/test_platform_feature_flags_route.py && git commit -m "feat: add GET/PATCH /platform/feature-flags, platform_admin-only (M10-4)"`

---

### Task 49: Wire every new router into `main.py`

**Files:**
- Modify: `backend/app/main.py`
- Test: `backend/tests/test_app.py` (extend)

**Step 1: Write the failing test**
Append to `backend/tests/test_app.py` (or confirm an equivalent assertion already exists for
every included router — if `test_app.py` already enumerates all registered route paths, extend
that same assertion list rather than writing a parallel one):
```python
def test_all_fase11_routers_are_registered():
    from app.main import app
    paths = {route.path for route in app.routes}
    for expected in ("/feature-flags/me", "/notification-preferences", "/roles",
                      "/organizations/me", "/audit-logs", "/benchmarking",
                      "/reports/executive", "/reports/technical", "/platform/organizations",
                      "/platform/feature-flags"):
        assert expected in paths, f"{expected} is not registered on the app"
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/test_app.py -x`
Expected: FAIL if any router from Tasks 30/39/40/41/42/43/47/48 was not yet added to `main.py`
(each of those tasks already included its own `main.py` edit — this task is a final, explicit
cross-check, not new route code).

**Step 3: Write minimal implementation**
Confirm `backend/app/main.py` imports and `include_router`s every one of:
`routes_feature_flags`, `routes_roles`, `routes_organizations`, `routes_audit`,
`routes_benchmarking`, `routes_reports`, `routes_platform` (in addition to every router already
present before this phase). Add any missing import/`include_router` line.

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/test_app.py -x`
Expected: PASS

**Step 5: Commit**
`git add backend/app/main.py backend/tests/test_app.py && git commit -m "test: assert every Fase 11 router is registered on the app"`

---

# Part D — Frontend: telas 20, 21, 22, 24–28, and a new /portfolio section

### Task 50: `lib/notifications.ts`

**Files:**
- Create: `frontend/lib/notifications.ts`
- Test: `frontend/lib/notifications.test.ts`

**Step 1: Write the failing test**
```typescript
// frontend/lib/notifications.test.ts
import { describe, it, expect, vi, afterEach } from "vitest";
import * as api from "./api";
import {
  acknowledgeNotification, getNotificationPreferences, listNotifications,
  patchNotificationPreferences,
} from "./notifications";

afterEach(() => vi.restoreAllMocks());

describe("notifications lib", () => {
  it("listNotifications calls GET /notifications with include_muted when requested", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ is_empty: true, notifications: [] });
    await listNotifications({ includeMuted: true });
    expect(spy).toHaveBeenCalledWith("/notifications?include_muted=true");
  });

  it("acknowledgeNotification posts to the acknowledge endpoint", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ id: "n1", status: "acknowledged" });
    await acknowledgeNotification("n1");
    expect(spy).toHaveBeenCalledWith("/notifications/n1/acknowledge", { method: "POST" });
  });

  it("getNotificationPreferences calls GET /notification-preferences", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ muted_severities: [] });
    await getNotificationPreferences();
    expect(spy).toHaveBeenCalledWith("/notification-preferences");
  });

  it("patchNotificationPreferences sends the mute request", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ muted_severities: ["low"] });
    await patchNotificationPreferences({ mutedSeverities: ["low"], confirmCriticalMute: false });
    expect(spy).toHaveBeenCalledWith("/notification-preferences", {
      method: "PATCH", json: { muted_severities: ["low"], confirm_critical_mute: false },
    });
  });
});
```

**Step 2: Run test to verify it fails**
Run: `cd frontend && npm test -- lib/notifications.test.ts`
Expected: FAIL — module not found.

**Step 3: Write minimal implementation**
```typescript
// frontend/lib/notifications.ts
import { apiFetch } from "./api";

export interface Notification {
  id: string; organization_id: string; user_id: string; type: string; severity: string;
  title: string; body: string; related_entity_type: string | null;
  related_entity_id: string | null; channel: string; status: string;
  acknowledged_at: string | null;
}

export interface NotificationListResult {
  is_empty: boolean;
  notifications: Notification[];
}

export function listNotifications(opts: { includeMuted?: boolean } = {}): Promise<NotificationListResult> {
  const query = opts.includeMuted ? "?include_muted=true" : "";
  return apiFetch<NotificationListResult>(`/notifications${query}`);
}

export function acknowledgeNotification(id: string): Promise<Notification> {
  return apiFetch<Notification>(`/notifications/${id}/acknowledge`, { method: "POST" });
}

export interface NotificationPreferences {
  muted_severities: string[];
}

export function getNotificationPreferences(): Promise<NotificationPreferences> {
  return apiFetch<NotificationPreferences>("/notification-preferences");
}

export function patchNotificationPreferences(
  opts: { mutedSeverities: string[]; confirmCriticalMute: boolean },
): Promise<NotificationPreferences> {
  return apiFetch<NotificationPreferences>("/notification-preferences", {
    method: "PATCH",
    json: { muted_severities: opts.mutedSeverities, confirm_critical_mute: opts.confirmCriticalMute },
  });
}
```

**Step 4: Run test to verify it passes**
Run: `cd frontend && npm test -- lib/notifications.test.ts`
Expected: PASS

**Step 5: Commit**
`git add frontend/lib/notifications.ts frontend/lib/notifications.test.ts && git commit -m "feat: add notifications lib client"`

---

### Task 51: `components/NotificationCenter.tsx` (tela 22)

**Files:**
- Create: `frontend/components/NotificationCenter.tsx`
- Test: `frontend/components/NotificationCenter.test.tsx`

**Step 1: Write the failing test**
```typescript
// frontend/components/NotificationCenter.test.tsx
import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import * as notificationsApi from "../lib/notifications";
import { NotificationCenter } from "./NotificationCenter";

afterEach(() => vi.restoreAllMocks());

const CRITICAL = {
  id: "n1", organization_id: "o1", user_id: "u1", type: "integration_down",
  severity: "critical", title: "Integração caiu", body: "...", related_entity_type: null,
  related_entity_id: null, channel: "in_app", status: "sent", acknowledged_at: null,
};

describe("NotificationCenter", () => {
  it("shows an empty state with zero notifications", async () => {
    vi.spyOn(notificationsApi, "listNotifications").mockResolvedValue({ is_empty: true, notifications: [] });
    vi.spyOn(notificationsApi, "getNotificationPreferences").mockResolvedValue({ muted_severities: [] });
    render(<NotificationCenter />);
    expect(await screen.findByText(/nenhuma notificação/i)).toBeInTheDocument();
  });

  it("acknowledging a notification refreshes the list", async () => {
    vi.spyOn(notificationsApi, "listNotifications")
      .mockResolvedValueOnce({ is_empty: false, notifications: [CRITICAL] })
      .mockResolvedValueOnce({ is_empty: false, notifications: [{ ...CRITICAL, status: "acknowledged" }] });
    vi.spyOn(notificationsApi, "getNotificationPreferences").mockResolvedValue({ muted_severities: [] });
    const ackSpy = vi.spyOn(notificationsApi, "acknowledgeNotification").mockResolvedValue({
      ...CRITICAL, status: "acknowledged",
    });
    render(<NotificationCenter />);
    await waitFor(() => expect(screen.getByText("Integração caiu")).toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: "Confirmar recebimento" }));
    await waitFor(() => expect(ackSpy).toHaveBeenCalledWith("n1"));
    await waitFor(() => expect(screen.getByText("acknowledged")).toBeInTheDocument());
  });

  it("muting critical without checking the confirm box shows a validation error, never silently fails", async () => {
    vi.spyOn(notificationsApi, "listNotifications").mockResolvedValue({ is_empty: true, notifications: [] });
    vi.spyOn(notificationsApi, "getNotificationPreferences").mockResolvedValue({ muted_severities: [] });
    vi.spyOn(notificationsApi, "patchNotificationPreferences").mockRejectedValue(
      new Error("API request to /notification-preferences failed with 422: muting 'critical' requires confirm_critical_mute=true"));
    render(<NotificationCenter />);
    await waitFor(() => expect(screen.getByLabelText("critical")).toBeInTheDocument());
    fireEvent.click(screen.getByLabelText("critical"));
    fireEvent.click(screen.getByRole("button", { name: "Salvar preferências" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/confirm_critical_mute/i);
  });

  it("muting critical with the confirm box checked succeeds", async () => {
    vi.spyOn(notificationsApi, "listNotifications").mockResolvedValue({ is_empty: true, notifications: [] });
    vi.spyOn(notificationsApi, "getNotificationPreferences").mockResolvedValue({ muted_severities: [] });
    const patchSpy = vi.spyOn(notificationsApi, "patchNotificationPreferences").mockResolvedValue({
      muted_severities: ["critical"],
    });
    render(<NotificationCenter />);
    await waitFor(() => expect(screen.getByLabelText("critical")).toBeInTheDocument());
    fireEvent.click(screen.getByLabelText("critical"));
    fireEvent.click(screen.getByLabelText(/confirmo que entendo/i));
    fireEvent.click(screen.getByRole("button", { name: "Salvar preferências" }));
    await waitFor(() => expect(patchSpy).toHaveBeenCalledWith({
      mutedSeverities: ["critical"], confirmCriticalMute: true,
    }));
  });
});
```

**Step 2: Run test to verify it fails**
Run: `cd frontend && npm test -- components/NotificationCenter.test.tsx`
Expected: FAIL — module not found.

**Step 3: Write minimal implementation**
```typescript
// frontend/components/NotificationCenter.tsx
"use client";
import { useEffect, useState } from "react";
import {
  acknowledgeNotification, getNotificationPreferences, listNotifications,
  Notification, patchNotificationPreferences,
} from "../lib/notifications";

const SEVERITIES = ["low", "warning", "critical"];

export function NotificationCenter() {
  const [notifications, setNotifications] = useState<Notification[] | null>(null);
  const [muted, setMuted] = useState<string[]>([]);
  const [confirmCritical, setConfirmCritical] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function refresh() {
    const [list, prefs] = await Promise.all([listNotifications(), getNotificationPreferences()]);
    setNotifications(list.notifications);
    setMuted(prefs.muted_severities);
  }

  useEffect(() => { refresh(); }, []);

  async function handleAcknowledge(id: string) {
    await acknowledgeNotification(id);
    await refresh();
  }

  function toggleSeverity(severity: string) {
    setMuted((prev) => prev.includes(severity) ? prev.filter((s) => s !== severity) : [...prev, severity]);
  }

  async function handleSavePreferences() {
    setError(null);
    try {
      await patchNotificationPreferences({ mutedSeverities: muted, confirmCriticalMute: confirmCritical });
    } catch (err) {
      setError((err as Error).message);
    }
  }

  if (notifications === null) return <p>Carregando...</p>;

  return (
    <div>
      <h2>Preferências de notificação</h2>
      {error && <p role="alert">{error}</p>}
      {SEVERITIES.map((severity) => (
        <label key={severity}>
          <input type="checkbox" aria-label={severity} checked={muted.includes(severity)}
                 onChange={() => toggleSeverity(severity)} />
          {severity}
        </label>
      ))}
      <label>
        <input type="checkbox" aria-label="confirmo que entendo o risco de silenciar críticas"
               checked={confirmCritical} onChange={(e) => setConfirmCritical(e.target.checked)} />
        Confirmo que entendo o risco de silenciar notificações críticas
      </label>
      <button type="button" onClick={handleSavePreferences}>Salvar preferências</button>

      <h2>Notificações</h2>
      {notifications.length === 0 ? (
        <p>Nenhuma notificação.</p>
      ) : (
        <ul>
          {notifications.map((n) => (
            <li key={n.id}>
              <strong>{n.title}</strong> ({n.severity}) — {n.status}
              {n.status === "escalated" && <span> — escalonada</span>}
              {n.status !== "acknowledged" && (
                <button type="button" onClick={() => handleAcknowledge(n.id)}>
                  Confirmar recebimento
                </button>
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
```

**Step 4: Run test to verify it passes**
Run: `cd frontend && npm test -- components/NotificationCenter.test.tsx`
Expected: PASS

**Step 5: Commit**
`git add frontend/components/NotificationCenter.tsx frontend/components/NotificationCenter.test.tsx && git commit -m "feat: add NotificationCenter (list/acknowledge/mute preferences, tela 22)"`

---

### Task 52: `app/notifications/page.tsx` (tela 22)

**Files:**
- Create: `frontend/app/notifications/page.tsx`
- Test: `frontend/app/notifications/page.test.tsx`

**Step 1: Write the failing test**
```typescript
// frontend/app/notifications/page.test.tsx
import { describe, it, expect, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import * as notificationsApi from "../../lib/notifications";
import NotificationsPage from "./page";

describe("NotificationsPage", () => {
  it("renders the heading and the NotificationCenter", async () => {
    vi.spyOn(notificationsApi, "listNotifications").mockResolvedValue({ is_empty: true, notifications: [] });
    vi.spyOn(notificationsApi, "getNotificationPreferences").mockResolvedValue({ muted_severities: [] });
    render(<NotificationsPage />);
    expect(screen.getByRole("heading", { name: /central de notificações/i })).toBeInTheDocument();
  });
});
```

**Step 2: Run test to verify it fails**
Run: `cd frontend && npm test -- app/notifications/page.test.tsx`
Expected: FAIL — module not found.

**Step 3: Write minimal implementation**
```typescript
// frontend/app/notifications/page.tsx
"use client";
import { NotificationCenter } from "../../components/NotificationCenter";

export default function NotificationsPage() {
  return (
    <main>
      <h1>Central de notificações</h1>
      <NotificationCenter />
    </main>
  );
}
```

**Step 4: Run test to verify it passes**
Run: `cd frontend && npm test -- app/notifications/page.test.tsx`
Expected: PASS

**Step 5: Commit**
`git add frontend/app/notifications/page.tsx frontend/app/notifications/page.test.tsx && git commit -m "feat: add /notifications page (tela 22)"`

---

### Task 53: `lib/memberships.ts` and `lib/roles.ts`

**Files:**
- Create: `frontend/lib/memberships.ts`
- Create: `frontend/lib/roles.ts`
- Test: `frontend/lib/memberships.test.ts`
- Test: `frontend/lib/roles.test.ts`

**Step 1: Write the failing test**
```typescript
// frontend/lib/memberships.test.ts
import { describe, it, expect, vi, afterEach } from "vitest";
import * as api from "./api";
import { listMemberships, patchMembership } from "./memberships";

afterEach(() => vi.restoreAllMocks());

describe("memberships lib", () => {
  it("listMemberships calls GET /memberships", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue([]);
    await listMemberships();
    expect(spy).toHaveBeenCalledWith("/memberships");
  });

  it("patchMembership sends role_id and status", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ id: "m1", status: "removed" });
    await patchMembership("m1", { status: "removed" });
    expect(spy).toHaveBeenCalledWith("/memberships/m1", { method: "PATCH", json: { status: "removed" } });
  });
});
```
```typescript
// frontend/lib/roles.test.ts
import { describe, it, expect, vi, afterEach } from "vitest";
import * as api from "./api";
import { listRoles } from "./roles";

afterEach(() => vi.restoreAllMocks());

describe("roles lib", () => {
  it("listRoles calls GET /roles", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue([]);
    await listRoles();
    expect(spy).toHaveBeenCalledWith("/roles");
  });
});
```

**Step 2: Run test to verify it fails**
Run: `cd frontend && npm test -- lib/memberships.test.ts lib/roles.test.ts`
Expected: FAIL — modules not found.

**Step 3: Write minimal implementation**
```typescript
// frontend/lib/memberships.ts
import { apiFetch } from "./api";

export interface MembershipRow {
  id: string; user_id: string; user_email: string; user_full_name: string | null;
  role_id: string; role_name: string; status: string;
}

export function listMemberships(): Promise<MembershipRow[]> {
  return apiFetch<MembershipRow[]>("/memberships");
}

export interface PatchMembershipPayload {
  role_id?: string;
  status?: string;
}

export function patchMembership(id: string, payload: PatchMembershipPayload): Promise<MembershipRow> {
  return apiFetch<MembershipRow>(`/memberships/${id}`, { method: "PATCH", json: payload });
}
```
```typescript
// frontend/lib/roles.ts
import { apiFetch } from "./api";

export interface RoleCatalogEntry {
  id: string;
  name: string;
  permissions: string[];
}

export function listRoles(): Promise<RoleCatalogEntry[]> {
  return apiFetch<RoleCatalogEntry[]>("/roles");
}
```

**Step 4: Run test to verify it passes**
Run: `cd frontend && npm test -- lib/memberships.test.ts lib/roles.test.ts`
Expected: PASS

**Step 5: Commit**
`git add frontend/lib/memberships.ts frontend/lib/roles.ts frontend/lib/memberships.test.ts frontend/lib/roles.test.ts && git commit -m "feat: add memberships/roles lib clients"`

---

### Task 54: `components/UsersAdmin.tsx` (tela 24)

**Files:**
- Create: `frontend/components/UsersAdmin.tsx`
- Test: `frontend/components/UsersAdmin.test.tsx`

**Step 1: Write the failing test**
```typescript
// frontend/components/UsersAdmin.test.tsx
import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import * as membershipsApi from "../lib/memberships";
import { UsersAdmin } from "./UsersAdmin";

afterEach(() => vi.restoreAllMocks());

const ROW = {
  id: "m1", user_id: "u1", user_email: "ana@demo.local", user_full_name: "Ana",
  role_id: "r-fm", role_name: "facility_manager", status: "active",
};

describe("UsersAdmin", () => {
  it("lists each user's email and role", async () => {
    vi.spyOn(membershipsApi, "listMemberships").mockResolvedValue([ROW]);
    render(<UsersAdmin />);
    await waitFor(() => expect(screen.getByText("ana@demo.local")).toBeInTheDocument());
    expect(screen.getByText("facility_manager")).toBeInTheDocument();
  });

  it("deactivating a user calls PATCH with status=removed and refreshes", async () => {
    vi.spyOn(membershipsApi, "listMemberships")
      .mockResolvedValueOnce([ROW])
      .mockResolvedValueOnce([{ ...ROW, status: "removed" }]);
    const patchSpy = vi.spyOn(membershipsApi, "patchMembership").mockResolvedValue({
      ...ROW, status: "removed",
    });
    render(<UsersAdmin />);
    await waitFor(() => expect(screen.getByText("ana@demo.local")).toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: "Desativar" }));
    await waitFor(() => expect(patchSpy).toHaveBeenCalledWith("m1", { status: "removed" }));
    await waitFor(() => expect(screen.getByText("removed")).toBeInTheDocument());
  });
});
```

**Step 2: Run test to verify it fails**
Run: `cd frontend && npm test -- components/UsersAdmin.test.tsx`
Expected: FAIL — module not found.

**Step 3: Write minimal implementation**
```typescript
// frontend/components/UsersAdmin.tsx
"use client";
import { useEffect, useState } from "react";
import { listMemberships, MembershipRow, patchMembership } from "../lib/memberships";

export function UsersAdmin() {
  const [rows, setRows] = useState<MembershipRow[] | null>(null);

  async function refresh() {
    setRows(await listMemberships());
  }

  useEffect(() => { refresh(); }, []);

  async function handleDeactivate(id: string) {
    await patchMembership(id, { status: "removed" });
    await refresh();
  }

  if (rows === null) return <p>Carregando...</p>;

  return (
    <table>
      <thead><tr><th>E-mail</th><th>Nome</th><th>Papel</th><th>Status</th><th>Ações</th></tr></thead>
      <tbody>
        {rows.map((row) => (
          <tr key={row.id}>
            <td>{row.user_email}</td>
            <td>{row.user_full_name ?? "-"}</td>
            <td>{row.role_name}</td>
            <td>{row.status}</td>
            <td>
              {row.status !== "removed" && (
                <button type="button" onClick={() => handleDeactivate(row.id)}>Desativar</button>
              )}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
```

**Step 4: Run test to verify it passes**
Run: `cd frontend && npm test -- components/UsersAdmin.test.tsx`
Expected: PASS

**Step 5: Commit**
`git add frontend/components/UsersAdmin.tsx frontend/components/UsersAdmin.test.tsx && git commit -m "feat: add UsersAdmin component (tela 24)"`

---

### Task 55: `app/admin/users/page.tsx` (tela 24)

**Files:**
- Create: `frontend/app/admin/users/page.tsx`
- Test: `frontend/app/admin/users/page.test.tsx`

**Step 1: Write the failing test**
```typescript
// frontend/app/admin/users/page.test.tsx
import { describe, it, expect, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import * as membershipsApi from "../../../lib/memberships";
import UsersAdminPage from "./page";

describe("UsersAdminPage", () => {
  it("renders the heading", async () => {
    vi.spyOn(membershipsApi, "listMemberships").mockResolvedValue([]);
    render(<UsersAdminPage />);
    expect(screen.getByRole("heading", { name: /gestão de usuários/i })).toBeInTheDocument();
  });
});
```

**Step 2: Run test to verify it fails**
Run: `cd frontend && npm test -- app/admin/users/page.test.tsx`
Expected: FAIL — module not found.

**Step 3: Write minimal implementation**
```typescript
// frontend/app/admin/users/page.tsx
"use client";
import { UsersAdmin } from "../../../components/UsersAdmin";

export default function UsersAdminPage() {
  return (
    <main>
      <h1>Gestão de usuários</h1>
      <UsersAdmin />
    </main>
  );
}
```

**Step 4: Run test to verify it passes**
Run: `cd frontend && npm test -- app/admin/users/page.test.tsx`
Expected: PASS

**Step 5: Commit**
`git add frontend/app/admin/users/page.tsx frontend/app/admin/users/page.test.tsx && git commit -m "feat: add /admin/users page (tela 24)"`

---

### Task 56: `components/RolesAdmin.tsx` (tela 25)

**Files:**
- Create: `frontend/components/RolesAdmin.tsx`
- Test: `frontend/components/RolesAdmin.test.tsx`

**Step 1: Write the failing test**
```typescript
// frontend/components/RolesAdmin.test.tsx
import { describe, it, expect, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import * as rolesApi from "../lib/roles";
import { RolesAdmin } from "./RolesAdmin";

describe("RolesAdmin", () => {
  it("lists each system role and its permissions, read-only", async () => {
    vi.spyOn(rolesApi, "listRoles").mockResolvedValue([
      { id: "r1", name: "org_admin", permissions: ["integrations.manage", "users.manage"] },
      { id: "r2", name: "facility_manager", permissions: ["users.view"] },
    ]);
    render(<RolesAdmin />);
    await waitFor(() => expect(screen.getByText("org_admin")).toBeInTheDocument());
    expect(screen.getByText("integrations.manage")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /criar papel/i })).not.toBeInTheDocument();
  });
});
```

**Step 2: Run test to verify it fails**
Run: `cd frontend && npm test -- components/RolesAdmin.test.tsx`
Expected: FAIL — module not found.

**Step 3: Write minimal implementation**
```typescript
// frontend/components/RolesAdmin.tsx
"use client";
import { useEffect, useState } from "react";
import { listRoles, RoleCatalogEntry } from "../lib/roles";

export function RolesAdmin() {
  const [roles, setRoles] = useState<RoleCatalogEntry[] | null>(null);

  useEffect(() => { listRoles().then(setRoles); }, []);

  if (roles === null) return <p>Carregando...</p>;

  return (
    <div>
      <p>Catálogo de papéis do sistema (somente leitura -- V1 não cria papéis customizados).</p>
      {roles.map((role) => (
        <section key={role.id}>
          <h3>{role.name}</h3>
          <ul>
            {role.permissions.map((code) => <li key={code}>{code}</li>)}
          </ul>
        </section>
      ))}
    </div>
  );
}
```

**Step 4: Run test to verify it passes**
Run: `cd frontend && npm test -- components/RolesAdmin.test.tsx`
Expected: PASS

**Step 5: Commit**
`git add frontend/components/RolesAdmin.tsx frontend/components/RolesAdmin.test.tsx && git commit -m "feat: add RolesAdmin read-only permission catalog view (tela 25)"`

---

### Task 57: `app/admin/roles/page.tsx` (tela 25)

**Files:**
- Create: `frontend/app/admin/roles/page.tsx`
- Test: `frontend/app/admin/roles/page.test.tsx`

**Step 1: Write the failing test**
```typescript
// frontend/app/admin/roles/page.test.tsx
import { describe, it, expect, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import * as rolesApi from "../../../lib/roles";
import RolesAdminPage from "./page";

describe("RolesAdminPage", () => {
  it("renders the heading", async () => {
    vi.spyOn(rolesApi, "listRoles").mockResolvedValue([]);
    render(<RolesAdminPage />);
    expect(screen.getByRole("heading", { name: /equipes e permissões/i })).toBeInTheDocument();
  });
});
```

**Step 2: Run test to verify it fails**
Run: `cd frontend && npm test -- app/admin/roles/page.test.tsx`
Expected: FAIL — module not found.

**Step 3: Write minimal implementation**
```typescript
// frontend/app/admin/roles/page.tsx
"use client";
import { RolesAdmin } from "../../../components/RolesAdmin";

export default function RolesAdminPage() {
  return (
    <main>
      <h1>Gestão de equipes e permissões</h1>
      <RolesAdmin />
    </main>
  );
}
```

**Step 4: Run test to verify it passes**
Run: `cd frontend && npm test -- app/admin/roles/page.test.tsx`
Expected: PASS

**Step 5: Commit**
`git add frontend/app/admin/roles/page.tsx frontend/app/admin/roles/page.test.tsx && git commit -m "feat: add /admin/roles page (tela 25)"`

---

### Task 58: `lib/organizations.ts` and `components/OrganizationSettings.tsx` (tela 26)

**Files:**
- Create: `frontend/lib/organizations.ts`
- Create: `frontend/components/OrganizationSettings.tsx`
- Test: `frontend/lib/organizations.test.ts`
- Test: `frontend/components/OrganizationSettings.test.tsx`

**Step 1: Write the failing test**
```typescript
// frontend/lib/organizations.test.ts
import { describe, it, expect, vi, afterEach } from "vitest";
import * as api from "./api";
import { getMyOrganization, patchMyOrganization } from "./organizations";

afterEach(() => vi.restoreAllMocks());

describe("organizations lib", () => {
  it("getMyOrganization calls GET /organizations/me", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ id: "o1" });
    await getMyOrganization();
    expect(spy).toHaveBeenCalledWith("/organizations/me");
  });

  it("patchMyOrganization sends timezone and retention_policy", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ id: "o1" });
    await patchMyOrganization({ timezone: "America/Recife", retentionPolicy: { months: 36 } });
    expect(spy).toHaveBeenCalledWith("/organizations/me", {
      method: "PATCH", json: { timezone: "America/Recife", retention_policy: { months: 36 } },
    });
  });
});
```
```typescript
// frontend/components/OrganizationSettings.test.tsx
import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import * as orgApi from "../lib/organizations";
import { OrganizationSettings } from "./OrganizationSettings";

afterEach(() => vi.restoreAllMocks());

describe("OrganizationSettings", () => {
  it("loads and saves the timezone", async () => {
    vi.spyOn(orgApi, "getMyOrganization").mockResolvedValue({
      id: "o1", name: "Demo", legal_id: null, sector: null, status: "active",
      timezone: "America/Sao_Paulo", retention_policy: {},
    });
    const patchSpy = vi.spyOn(orgApi, "patchMyOrganization").mockResolvedValue({
      id: "o1", name: "Demo", legal_id: null, sector: null, status: "active",
      timezone: "America/Recife", retention_policy: {},
    });
    render(<OrganizationSettings />);
    await waitFor(() => expect(screen.getByDisplayValue("America/Sao_Paulo")).toBeInTheDocument());
    fireEvent.change(screen.getByLabelText(/fuso horário/i), { target: { value: "America/Recife" } });
    fireEvent.click(screen.getByRole("button", { name: /salvar/i }));
    await waitFor(() => expect(patchSpy).toHaveBeenCalledWith(
      expect.objectContaining({ timezone: "America/Recife" })));
  });
});
```

**Step 2: Run test to verify it fails**
Run: `cd frontend && npm test -- lib/organizations.test.ts components/OrganizationSettings.test.tsx`
Expected: FAIL — modules not found.

**Step 3: Write minimal implementation**
```typescript
// frontend/lib/organizations.ts
import { apiFetch } from "./api";

export interface Organization {
  id: string; name: string; legal_id: string | null; sector: string | null; status: string;
  timezone: string; retention_policy: Record<string, unknown>;
}

export function getMyOrganization(): Promise<Organization> {
  return apiFetch<Organization>("/organizations/me");
}

export function patchMyOrganization(
  opts: { timezone?: string; retentionPolicy?: Record<string, unknown> },
): Promise<Organization> {
  const json: Record<string, unknown> = {};
  if (opts.timezone !== undefined) json.timezone = opts.timezone;
  if (opts.retentionPolicy !== undefined) json.retention_policy = opts.retentionPolicy;
  return apiFetch<Organization>("/organizations/me", { method: "PATCH", json });
}
```
```typescript
// frontend/components/OrganizationSettings.tsx
"use client";
import { useEffect, useState } from "react";
import { getMyOrganization, Organization, patchMyOrganization } from "../lib/organizations";

export function OrganizationSettings() {
  const [org, setOrg] = useState<Organization | null>(null);
  const [timezone, setTimezone] = useState("");

  useEffect(() => {
    getMyOrganization().then((o) => { setOrg(o); setTimezone(o.timezone); });
  }, []);

  async function handleSave() {
    const updated = await patchMyOrganization({ timezone });
    setOrg(updated);
  }

  if (org === null) return <p>Carregando...</p>;

  return (
    <div>
      <label>
        Fuso horário
        <input aria-label="Fuso horário" value={timezone} onChange={(e) => setTimezone(e.target.value)} />
      </label>
      <button type="button" onClick={handleSave}>Salvar</button>
    </div>
  );
}
```

**Step 4: Run test to verify it passes**
Run: `cd frontend && npm test -- lib/organizations.test.ts components/OrganizationSettings.test.tsx`
Expected: PASS

**Step 5: Commit**
`git add frontend/lib/organizations.ts frontend/components/OrganizationSettings.tsx frontend/lib/organizations.test.ts frontend/components/OrganizationSettings.test.tsx && git commit -m "feat: add organization settings lib + component (tela 26)"`

---

### Task 59: `app/admin/organization/page.tsx` (tela 26)

**Files:**
- Create: `frontend/app/admin/organization/page.tsx`
- Test: `frontend/app/admin/organization/page.test.tsx`

**Step 1: Write the failing test**
```typescript
// frontend/app/admin/organization/page.test.tsx
import { describe, it, expect, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import * as orgApi from "../../../lib/organizations";
import OrganizationSettingsPage from "./page";

describe("OrganizationSettingsPage", () => {
  it("renders the heading", async () => {
    vi.spyOn(orgApi, "getMyOrganization").mockResolvedValue({
      id: "o1", name: "Demo", legal_id: null, sector: null, status: "active",
      timezone: "America/Sao_Paulo", retention_policy: {},
    });
    render(<OrganizationSettingsPage />);
    expect(screen.getByRole("heading", { name: /configurações da organização/i })).toBeInTheDocument();
  });
});
```

**Step 2: Run test to verify it fails**
Run: `cd frontend && npm test -- app/admin/organization/page.test.tsx`
Expected: FAIL — module not found.

**Step 3: Write minimal implementation**
```typescript
// frontend/app/admin/organization/page.tsx
"use client";
import { OrganizationSettings } from "../../../components/OrganizationSettings";

export default function OrganizationSettingsPage() {
  return (
    <main>
      <h1>Configurações da organização</h1>
      <OrganizationSettings />
    </main>
  );
}
```

**Step 4: Run test to verify it passes**
Run: `cd frontend && npm test -- app/admin/organization/page.test.tsx`
Expected: PASS

**Step 5: Commit**
`git add frontend/app/admin/organization/page.tsx frontend/app/admin/organization/page.test.tsx && git commit -m "feat: add /admin/organization page (tela 26)"`

---

### Task 60: `lib/audit.ts` and `components/AuditLogViewer.tsx` (tela 27)

**Files:**
- Create: `frontend/lib/audit.ts`
- Create: `frontend/components/AuditLogViewer.tsx`
- Test: `frontend/lib/audit.test.ts`
- Test: `frontend/components/AuditLogViewer.test.tsx`

**Step 1: Write the failing test**
```typescript
// frontend/lib/audit.test.ts
import { describe, it, expect, vi, afterEach } from "vitest";
import * as api from "./api";
import { listAuditLogs } from "./audit";

afterEach(() => vi.restoreAllMocks());

describe("audit lib", () => {
  it("listAuditLogs builds a query string from the given filters", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ audit_logs: [] });
    await listAuditLogs({ entityType: "sites", start: "2026-01-01" });
    expect(spy).toHaveBeenCalledWith("/audit-logs?entity_type=sites&start=2026-01-01");
  });

  it("listAuditLogs with no filters calls the bare endpoint", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ audit_logs: [] });
    await listAuditLogs({});
    expect(spy).toHaveBeenCalledWith("/audit-logs");
  });
});
```
```typescript
// frontend/components/AuditLogViewer.test.tsx
import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import * as auditApi from "../lib/audit";
import { AuditLogViewer } from "./AuditLogViewer";

afterEach(() => vi.restoreAllMocks());

describe("AuditLogViewer", () => {
  it("lists audit entries and re-queries when a filter changes", async () => {
    const spy = vi.spyOn(auditApi, "listAuditLogs")
      .mockResolvedValueOnce({ audit_logs: [{ id: "l1", organization_id: "o1", user_id: "u1",
        action: "create", entity_type: "sites", entity_id: "s1", created_at: "2026-01-01T00:00:00Z" }] })
      .mockResolvedValueOnce({ audit_logs: [] });
    render(<AuditLogViewer />);
    await waitFor(() => expect(screen.getByText("sites")).toBeInTheDocument());
    fireEvent.change(screen.getByLabelText(/entidade/i), { target: { value: "meters" } });
    await waitFor(() => expect(spy).toHaveBeenLastCalledWith(
      expect.objectContaining({ entityType: "meters" })));
  });
});
```

**Step 2: Run test to verify it fails**
Run: `cd frontend && npm test -- lib/audit.test.ts components/AuditLogViewer.test.tsx`
Expected: FAIL — modules not found.

**Step 3: Write minimal implementation**
```typescript
// frontend/lib/audit.ts
import { apiFetch } from "./api";

export interface AuditLogEntry {
  id: string; organization_id: string | null; user_id: string | null; action: string;
  entity_type: string; entity_id: string; created_at: string;
}

export interface AuditLogFilters {
  userId?: string;
  entityType?: string;
  entityId?: string;
  start?: string;
  end?: string;
}

export function listAuditLogs(filters: AuditLogFilters): Promise<{ audit_logs: AuditLogEntry[] }> {
  const params = new URLSearchParams();
  if (filters.userId) params.set("user_id", filters.userId);
  if (filters.entityType) params.set("entity_type", filters.entityType);
  if (filters.entityId) params.set("entity_id", filters.entityId);
  if (filters.start) params.set("start", filters.start);
  if (filters.end) params.set("end", filters.end);
  const query = params.toString();
  return apiFetch(`/audit-logs${query ? `?${query}` : ""}`);
}
```
```typescript
// frontend/components/AuditLogViewer.tsx
"use client";
import { useEffect, useState } from "react";
import { AuditLogEntry, listAuditLogs } from "../lib/audit";

export function AuditLogViewer() {
  const [entityType, setEntityType] = useState("");
  const [entries, setEntries] = useState<AuditLogEntry[] | null>(null);

  useEffect(() => {
    listAuditLogs({ entityType: entityType || undefined }).then((r) => setEntries(r.audit_logs));
  }, [entityType]);

  return (
    <div>
      <label>
        Entidade
        <input aria-label="Entidade" value={entityType} onChange={(e) => setEntityType(e.target.value)} />
      </label>
      {entries === null ? (
        <p>Carregando...</p>
      ) : entries.length === 0 ? (
        <p>Nenhum registro de auditoria encontrado.</p>
      ) : (
        <table>
          <thead><tr><th>Quando</th><th>Ação</th><th>Entidade</th><th>Id da entidade</th></tr></thead>
          <tbody>
            {entries.map((e) => (
              <tr key={e.id}>
                <td>{e.created_at}</td><td>{e.action}</td><td>{e.entity_type}</td><td>{e.entity_id}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}
```

**Step 4: Run test to verify it passes**
Run: `cd frontend && npm test -- lib/audit.test.ts components/AuditLogViewer.test.tsx`
Expected: PASS

**Step 5: Commit**
`git add frontend/lib/audit.ts frontend/components/AuditLogViewer.tsx frontend/lib/audit.test.ts frontend/components/AuditLogViewer.test.tsx && git commit -m "feat: add audit log lib + viewer (tela 27)"`

---

### Task 61: `app/admin/audit-log/page.tsx` (tela 27)

**Files:**
- Create: `frontend/app/admin/audit-log/page.tsx`
- Test: `frontend/app/admin/audit-log/page.test.tsx`

**Step 1: Write the failing test**
```typescript
// frontend/app/admin/audit-log/page.test.tsx
import { describe, it, expect, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import * as auditApi from "../../../lib/audit";
import AuditLogPage from "./page";

describe("AuditLogPage", () => {
  it("renders the heading", async () => {
    vi.spyOn(auditApi, "listAuditLogs").mockResolvedValue({ audit_logs: [] });
    render(<AuditLogPage />);
    expect(screen.getByRole("heading", { name: /auditoria e histórico de atividades/i })).toBeInTheDocument();
  });
});
```

**Step 2: Run test to verify it fails**
Run: `cd frontend && npm test -- app/admin/audit-log/page.test.tsx`
Expected: FAIL — module not found.

**Step 3: Write minimal implementation**
```typescript
// frontend/app/admin/audit-log/page.tsx
"use client";
import { AuditLogViewer } from "../../../components/AuditLogViewer";

export default function AuditLogPage() {
  return (
    <main>
      <h1>Auditoria e histórico de atividades</h1>
      <AuditLogViewer />
    </main>
  );
}
```

**Step 4: Run test to verify it passes**
Run: `cd frontend && npm test -- app/admin/audit-log/page.test.tsx`
Expected: PASS

**Step 5: Commit**
`git add frontend/app/admin/audit-log/page.tsx frontend/app/admin/audit-log/page.test.tsx && git commit -m "feat: add /admin/audit-log page (tela 27)"`

---

### Task 62: `lib/platform.ts` and `components/PlatformAdminPanel.tsx` (tela 28)

**Files:**
- Create: `frontend/lib/platform.ts`
- Create: `frontend/components/PlatformAdminPanel.tsx`
- Test: `frontend/lib/platform.test.ts`
- Test: `frontend/components/PlatformAdminPanel.test.tsx`

**Step 1: Write the failing test**
```typescript
// frontend/lib/platform.test.ts
import { describe, it, expect, vi, afterEach } from "vitest";
import * as api from "./api";
import { listPlatformOrganizations, getFeatureFlagsForOrganization, setFeatureFlag } from "./platform";

afterEach(() => vi.restoreAllMocks());

describe("platform lib", () => {
  it("listPlatformOrganizations calls GET /platform/organizations", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ organizations: [] });
    await listPlatformOrganizations();
    expect(spy).toHaveBeenCalledWith("/platform/organizations");
  });

  it("getFeatureFlagsForOrganization passes organization_id as a query param", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ flags: [] });
    await getFeatureFlagsForOrganization("o1");
    expect(spy).toHaveBeenCalledWith("/platform/feature-flags?organization_id=o1");
  });

  it("setFeatureFlag PATCHes the flag", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ organization_id: "o1", module_key: "m8_iot_integration_hub", enabled: false });
    await setFeatureFlag({ organizationId: "o1", moduleKey: "m8_iot_integration_hub", enabled: false });
    expect(spy).toHaveBeenCalledWith("/platform/feature-flags", {
      method: "PATCH",
      json: { organization_id: "o1", module_key: "m8_iot_integration_hub", enabled: false },
    });
  });
});
```
```typescript
// frontend/components/PlatformAdminPanel.test.tsx
import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import * as platformApi from "../lib/platform";
import { PlatformAdminPanel } from "./PlatformAdminPanel";

afterEach(() => vi.restoreAllMocks());

describe("PlatformAdminPanel", () => {
  it("lists organizations and toggling a flag calls setFeatureFlag", async () => {
    vi.spyOn(platformApi, "listPlatformOrganizations").mockResolvedValue({
      organizations: [{ id: "o1", name: "Cliente A", status: "active", is_platform: false }],
    });
    vi.spyOn(platformApi, "getFeatureFlagsForOrganization").mockResolvedValue({
      flags: [{ module_key: "m8_iot_integration_hub", enabled: true }],
    });
    const setSpy = vi.spyOn(platformApi, "setFeatureFlag").mockResolvedValue({
      organization_id: "o1", module_key: "m8_iot_integration_hub", enabled: false,
    });
    render(<PlatformAdminPanel />);
    await waitFor(() => expect(screen.getByText("Cliente A")).toBeInTheDocument());
    fireEvent.click(screen.getByText("Cliente A"));
    await waitFor(() => expect(screen.getByLabelText("m8_iot_integration_hub")).toBeInTheDocument());
    fireEvent.click(screen.getByLabelText("m8_iot_integration_hub"));
    await waitFor(() => expect(setSpy).toHaveBeenCalledWith({
      organizationId: "o1", moduleKey: "m8_iot_integration_hub", enabled: false,
    }));
  });
});
```

**Step 2: Run test to verify it fails**
Run: `cd frontend && npm test -- lib/platform.test.ts components/PlatformAdminPanel.test.tsx`
Expected: FAIL — modules not found.

**Step 3: Write minimal implementation**
```typescript
// frontend/lib/platform.ts
import { apiFetch } from "./api";

export interface PlatformOrganization {
  id: string; name: string; status: string; is_platform: boolean;
}

export function listPlatformOrganizations(): Promise<{ organizations: PlatformOrganization[] }> {
  return apiFetch("/platform/organizations");
}

export interface FeatureFlagEntry {
  module_key: string;
  enabled: boolean;
}

export function getFeatureFlagsForOrganization(organizationId: string): Promise<{ flags: FeatureFlagEntry[] }> {
  return apiFetch(`/platform/feature-flags?organization_id=${organizationId}`);
}

export function setFeatureFlag(
  opts: { organizationId: string; moduleKey: string; enabled: boolean },
): Promise<{ organization_id: string; module_key: string; enabled: boolean }> {
  return apiFetch("/platform/feature-flags", {
    method: "PATCH",
    json: { organization_id: opts.organizationId, module_key: opts.moduleKey, enabled: opts.enabled },
  });
}
```
```typescript
// frontend/components/PlatformAdminPanel.tsx
"use client";
import { useEffect, useState } from "react";
import {
  FeatureFlagEntry, PlatformOrganization, getFeatureFlagsForOrganization,
  listPlatformOrganizations, setFeatureFlag,
} from "../lib/platform";

export function PlatformAdminPanel() {
  const [orgs, setOrgs] = useState<PlatformOrganization[] | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [flags, setFlags] = useState<FeatureFlagEntry[] | null>(null);

  useEffect(() => {
    listPlatformOrganizations().then((r) => setOrgs(r.organizations));
  }, []);

  async function selectOrg(id: string) {
    setSelected(id);
    const r = await getFeatureFlagsForOrganization(id);
    setFlags(r.flags);
  }

  async function toggleFlag(moduleKey: string, currentlyEnabled: boolean) {
    if (!selected) return;
    await setFeatureFlag({ organizationId: selected, moduleKey, enabled: !currentlyEnabled });
    const r = await getFeatureFlagsForOrganization(selected);
    setFlags(r.flags);
  }

  if (orgs === null) return <p>Carregando...</p>;

  return (
    <div>
      <h2>Organizações</h2>
      <ul>
        {orgs.map((org) => (
          <li key={org.id}>
            <button type="button" onClick={() => selectOrg(org.id)}>{org.name}</button>
          </li>
        ))}
      </ul>
      {flags && (
        <div>
          <h2>Funcionalidades habilitadas</h2>
          {flags.map((flag) => (
            <label key={flag.module_key}>
              <input type="checkbox" aria-label={flag.module_key} checked={flag.enabled}
                     onChange={() => toggleFlag(flag.module_key, flag.enabled)} />
              {flag.module_key}
            </label>
          ))}
        </div>
      )}
    </div>
  );
}
```

**Step 4: Run test to verify it passes**
Run: `cd frontend && npm test -- lib/platform.test.ts components/PlatformAdminPanel.test.tsx`
Expected: PASS

**Step 5: Commit**
`git add frontend/lib/platform.ts frontend/components/PlatformAdminPanel.tsx frontend/lib/platform.test.ts frontend/components/PlatformAdminPanel.test.tsx && git commit -m "feat: add platform admin lib + panel (tela 28, M10-3/M10-4)"`

---

### Task 63: `app/platform/page.tsx` (tela 28)

**Files:**
- Create: `frontend/app/platform/page.tsx`
- Test: `frontend/app/platform/page.test.tsx`

**Step 1: Write the failing test**
```typescript
// frontend/app/platform/page.test.tsx
import { describe, it, expect, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import * as platformApi from "../../lib/platform";
import PlatformPage from "./page";

describe("PlatformPage", () => {
  it("renders the heading", async () => {
    vi.spyOn(platformApi, "listPlatformOrganizations").mockResolvedValue({ organizations: [] });
    render(<PlatformPage />);
    expect(screen.getByRole("heading", { name: /administração global da voltai/i })).toBeInTheDocument();
  });
});
```

**Step 2: Run test to verify it fails**
Run: `cd frontend && npm test -- app/platform/page.test.tsx`
Expected: FAIL — module not found.

**Step 3: Write minimal implementation**
```typescript
// frontend/app/platform/page.tsx
"use client";
import { PlatformAdminPanel } from "../../components/PlatformAdminPanel";

export default function PlatformPage() {
  return (
    <main>
      <h1>Administração global da VoltAI</h1>
      <PlatformAdminPanel />
    </main>
  );
}
```

**Step 4: Run test to verify it passes**
Run: `cd frontend && npm test -- app/platform/page.test.tsx`
Expected: PASS

**Step 5: Commit**
`git add frontend/app/platform/page.tsx frontend/app/platform/page.test.tsx && git commit -m "feat: add /platform page (tela 28)"`

---

### Task 64: `lib/reports.ts` and `components/ReportViewer.tsx` (tela 20)

**Files:**
- Create: `frontend/lib/reports.ts`
- Create: `frontend/components/ReportViewer.tsx`
- Test: `frontend/lib/reports.test.ts`
- Test: `frontend/components/ReportViewer.test.tsx`

**Step 1: Write the failing test**
```typescript
// frontend/lib/reports.test.ts
import { describe, it, expect, vi, afterEach } from "vitest";
import * as api from "./api";
import { getExecutiveReport, exportReport } from "./reports";

afterEach(() => vi.restoreAllMocks());

describe("reports lib", () => {
  it("getExecutiveReport calls GET /reports/executive", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ lines: [] });
    await getExecutiveReport();
    expect(spy).toHaveBeenCalledWith("/reports/executive");
  });

  it("exportReport posts to the export endpoint with the given format", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ id: "f1" });
    await exportReport("executive", "xlsx");
    expect(spy).toHaveBeenCalledWith("/reports/executive/export?format=xlsx", { method: "POST" });
  });
});
```
```typescript
// frontend/components/ReportViewer.test.tsx
import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import * as reportsApi from "../lib/reports";
import { ReportViewer } from "./ReportViewer";

afterEach(() => vi.restoreAllMocks());

describe("ReportViewer", () => {
  it("shows every line with its traceable source", async () => {
    vi.spyOn(reportsApi, "getExecutiveReport").mockResolvedValue({
      lines: [{ label: "Custo -- Loja A", value: "1000.00", unit: "BRL",
                source_table: "energy_bills", source_ids: ["b1"] }],
    });
    render(<ReportViewer reportType="executive" />);
    await waitFor(() => expect(screen.getByText("Custo -- Loja A")).toBeInTheDocument());
    expect(screen.getByText(/energy_bills/)).toBeInTheDocument();
    expect(screen.getByText(/b1/)).toBeInTheDocument();
  });

  it("clicking an export format button calls exportReport", async () => {
    vi.spyOn(reportsApi, "getExecutiveReport").mockResolvedValue({ lines: [] });
    const exportSpy = vi.spyOn(reportsApi, "exportReport").mockResolvedValue({ id: "f1" });
    render(<ReportViewer reportType="executive" />);
    fireEvent.click(screen.getByRole("button", { name: "CSV" }));
    await waitFor(() => expect(exportSpy).toHaveBeenCalledWith("executive", "csv"));
  });
});
```

**Step 2: Run test to verify it fails**
Run: `cd frontend && npm test -- lib/reports.test.ts components/ReportViewer.test.tsx`
Expected: FAIL — modules not found.

**Step 3: Write minimal implementation**
```typescript
// frontend/lib/reports.ts
import { apiFetch } from "./api";

export interface ReportLine {
  label: string; value: string; unit: string; source_table: string; source_ids: string[];
}

export function getExecutiveReport(): Promise<{ lines: ReportLine[] }> {
  return apiFetch("/reports/executive");
}

export function getTechnicalReport(): Promise<{ lines: ReportLine[] }> {
  return apiFetch("/reports/technical");
}

export type ReportType = "executive" | "technical";
export type ExportFormat = "csv" | "xlsx" | "pdf";

export function exportReport(reportType: ReportType, format: ExportFormat): Promise<{ id: string }> {
  return apiFetch(`/reports/${reportType}/export?format=${format}`, { method: "POST" });
}

export function downloadUrlForExport(fileId: string): string {
  return `/reports/exports/${fileId}/download`;
}
```
```typescript
// frontend/components/ReportViewer.tsx
"use client";
import { useEffect, useState } from "react";
import {
  ExportFormat, ReportLine, ReportType, exportReport, getExecutiveReport, getTechnicalReport,
} from "../lib/reports";

const FORMATS: ExportFormat[] = ["csv", "xlsx", "pdf"];

export function ReportViewer({ reportType }: { reportType: ReportType }) {
  const [lines, setLines] = useState<ReportLine[] | null>(null);
  const [exportedFileId, setExportedFileId] = useState<string | null>(null);

  useEffect(() => {
    const fetcher = reportType === "executive" ? getExecutiveReport : getTechnicalReport;
    fetcher().then((r) => setLines(r.lines));
  }, [reportType]);

  async function handleExport(format: ExportFormat) {
    const result = await exportReport(reportType, format);
    setExportedFileId(result.id);
  }

  if (lines === null) return <p>Carregando...</p>;

  return (
    <div>
      {FORMATS.map((format) => (
        <button key={format} type="button" onClick={() => handleExport(format)}>
          {format.toUpperCase()}
        </button>
      ))}
      {exportedFileId && <p>Exportado: arquivo {exportedFileId}</p>}

      {lines.length === 0 ? (
        <p>Nenhum dado disponível para este período.</p>
      ) : (
        <table>
          <thead><tr><th>Descrição</th><th>Valor</th><th>Unidade</th><th>Origem</th></tr></thead>
          <tbody>
            {lines.map((line, i) => (
              <tr key={i}>
                <td>{line.label}</td><td>{line.value}</td><td>{line.unit}</td>
                <td>{line.source_table}:{line.source_ids.join(";")}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}
```

**Step 4: Run test to verify it passes**
Run: `cd frontend && npm test -- lib/reports.test.ts components/ReportViewer.test.tsx`
Expected: PASS

**Step 5: Commit**
`git add frontend/lib/reports.ts frontend/components/ReportViewer.tsx frontend/lib/reports.test.ts frontend/components/ReportViewer.test.tsx && git commit -m "feat: add reports lib + ReportViewer, every line shows its source (tela 20)"`

---

### Task 65: `app/reports/page.tsx` (tela 20)

**Files:**
- Create: `frontend/app/reports/page.tsx`
- Test: `frontend/app/reports/page.test.tsx`

**Step 1: Write the failing test**
```typescript
// frontend/app/reports/page.test.tsx
import { describe, it, expect, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import * as reportsApi from "../../lib/reports";
import ReportsPage from "./page";

describe("ReportsPage", () => {
  it("renders the heading", async () => {
    vi.spyOn(reportsApi, "getExecutiveReport").mockResolvedValue({ lines: [] });
    render(<ReportsPage />);
    expect(screen.getByRole("heading", { name: /relatórios executivos/i })).toBeInTheDocument();
  });
});
```

**Step 2: Run test to verify it fails**
Run: `cd frontend && npm test -- app/reports/page.test.tsx`
Expected: FAIL — module not found.

**Step 3: Write minimal implementation**
```typescript
// frontend/app/reports/page.tsx
"use client";
import { ReportViewer } from "../../components/ReportViewer";

export default function ReportsPage() {
  return (
    <main>
      <h1>Relatórios executivos</h1>
      <ReportViewer reportType="executive" />
    </main>
  );
}
```

**Step 4: Run test to verify it passes**
Run: `cd frontend && npm test -- app/reports/page.test.tsx`
Expected: PASS

**Step 5: Commit**
`git add frontend/app/reports/page.tsx frontend/app/reports/page.test.tsx && git commit -m "feat: add /reports page (tela 20)"`

---

### Task 66: `app/reports/technical/page.tsx` (tela 21)

**Files:**
- Create: `frontend/app/reports/technical/page.tsx`
- Test: `frontend/app/reports/technical/page.test.tsx`

**Step 1: Write the failing test**
```typescript
// frontend/app/reports/technical/page.test.tsx
import { describe, it, expect, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import * as reportsApi from "../../../lib/reports";
import TechnicalReportPage from "./page";

describe("TechnicalReportPage", () => {
  it("renders the heading", async () => {
    vi.spyOn(reportsApi, "getTechnicalReport").mockResolvedValue({ lines: [] });
    render(<TechnicalReportPage />);
    expect(screen.getByRole("heading", { name: /relatório técnico.*auditoria/i })).toBeInTheDocument();
  });
});
```

**Step 2: Run test to verify it fails**
Run: `cd frontend && npm test -- app/reports/technical/page.test.tsx`
Expected: FAIL — module not found.

**Step 3: Write minimal implementation**
```typescript
// frontend/app/reports/technical/page.tsx
"use client";
import { ReportViewer } from "../../../components/ReportViewer";

export default function TechnicalReportPage() {
  return (
    <main>
      <h1>Relatório técnico e de auditoria</h1>
      <ReportViewer reportType="technical" />
    </main>
  );
}
```

**Step 4: Run test to verify it passes**
Run: `cd frontend && npm test -- app/reports/technical/page.test.tsx`
Expected: PASS

**Step 5: Commit**
`git add frontend/app/reports/technical/page.tsx frontend/app/reports/technical/page.test.tsx && git commit -m "feat: add /reports/technical page (tela 21)"`

---

### Task 67: `lib/benchmarking.ts` and `components/BenchmarkingPanel.tsx` (M7-3)

**Files:**
- Create: `frontend/lib/benchmarking.ts`
- Create: `frontend/components/BenchmarkingPanel.tsx`
- Test: `frontend/lib/benchmarking.test.ts`
- Test: `frontend/components/BenchmarkingPanel.test.tsx`

**Step 1: Write the failing test**
```typescript
// frontend/lib/benchmarking.test.ts
import { describe, it, expect, vi, afterEach } from "vitest";
import * as api from "./api";
import { getBenchmarking } from "./benchmarking";

afterEach(() => vi.restoreAllMocks());

describe("benchmarking lib", () => {
  it("getBenchmarking calls GET /benchmarking", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ groups: [], excluded: [] });
    await getBenchmarking();
    expect(spy).toHaveBeenCalledWith("/benchmarking");
  });
});
```
```typescript
// frontend/components/BenchmarkingPanel.test.tsx
import { describe, it, expect, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import * as benchmarkingApi from "../lib/benchmarking";
import { BenchmarkingPanel } from "./BenchmarkingPanel";

describe("BenchmarkingPanel", () => {
  it("shows ranked groups and a separate excluded list, never comparing across types", async () => {
    vi.spyOn(benchmarkingApi, "getBenchmarking").mockResolvedValue({
      groups: [{ site_type: "retail", ranked: [
        { rank: 1, site_id: "1", site_name: "Loja A", kwh_per_m2: "10" },
      ] }],
      excluded: [{ site_id: "2", site_name: "Loja C", reason: "no occupancy_profile recorded" }],
    });
    render(<BenchmarkingPanel />);
    await waitFor(() => expect(screen.getByText("Loja A")).toBeInTheDocument());
    expect(screen.getByText("retail")).toBeInTheDocument();
    expect(screen.getByText(/loja c/i)).toBeInTheDocument();
    expect(screen.getByText(/no occupancy_profile recorded/i)).toBeInTheDocument();
  });
});
```

**Step 2: Run test to verify it fails**
Run: `cd frontend && npm test -- lib/benchmarking.test.ts components/BenchmarkingPanel.test.tsx`
Expected: FAIL — modules not found.

**Step 3: Write minimal implementation**
```typescript
// frontend/lib/benchmarking.ts
import { apiFetch } from "./api";

export interface RankedBenchmarkEntry {
  rank: number; site_id: string; site_name: string; kwh_per_m2: string;
}

export interface BenchmarkGroup {
  site_type: string;
  ranked: RankedBenchmarkEntry[];
}

export interface ExcludedBenchmarkSite {
  site_id: string; site_name: string; reason: string;
}

export function getBenchmarking(): Promise<{ groups: BenchmarkGroup[]; excluded: ExcludedBenchmarkSite[] }> {
  return apiFetch("/benchmarking");
}
```
```typescript
// frontend/components/BenchmarkingPanel.tsx
"use client";
import { useEffect, useState } from "react";
import { BenchmarkGroup, ExcludedBenchmarkSite, getBenchmarking } from "../lib/benchmarking";

export function BenchmarkingPanel() {
  const [groups, setGroups] = useState<BenchmarkGroup[] | null>(null);
  const [excluded, setExcluded] = useState<ExcludedBenchmarkSite[]>([]);

  useEffect(() => {
    getBenchmarking().then((r) => { setGroups(r.groups); setExcluded(r.excluded); });
  }, []);

  if (groups === null) return <p>Carregando...</p>;

  return (
    <div>
      <h2>Benchmarking interno</h2>
      <p>Unidades são comparadas apenas dentro do mesmo tipo e com perfil de ocupação registrado
        -- nunca uma loja com um hospital sem normalização explícita.</p>
      {groups.map((group) => (
        <section key={group.site_type}>
          <h3>{group.site_type}</h3>
          <ol>
            {group.ranked.map((entry) => (
              <li key={entry.site_id}>{entry.site_name} -- {entry.kwh_per_m2} kWh/m²</li>
            ))}
          </ol>
        </section>
      ))}
      {excluded.length > 0 && (
        <section>
          <h3>Não comparáveis</h3>
          <ul>
            {excluded.map((e) => <li key={e.site_id}>{e.site_name}: {e.reason}</li>)}
          </ul>
        </section>
      )}
    </div>
  );
}
```

**Step 4: Run test to verify it passes**
Run: `cd frontend && npm test -- lib/benchmarking.test.ts components/BenchmarkingPanel.test.tsx`
Expected: PASS

**Step 5: Commit**
`git add frontend/lib/benchmarking.ts frontend/components/BenchmarkingPanel.tsx frontend/lib/benchmarking.test.ts frontend/components/BenchmarkingPanel.test.tsx && git commit -m "feat: add benchmarking lib + panel (M7-3)"`

---

### Task 68: Embed `BenchmarkingPanel` into the existing `/portfolio` page (M7-3's own tela)

**Files:**
- Modify: `frontend/app/portfolio/page.tsx`
- Modify: `frontend/app/portfolio/page.test.tsx`

**Step 1: Write the failing test**
Add to the existing `frontend/app/portfolio/page.test.tsx` (read it first to match its existing
mocking style exactly):
```typescript
it("also renders the benchmarking panel (M7-3 has no dedicated tela -- Assumption 2)", async () => {
  const benchmarkingApi = await import("../../lib/benchmarking");
  vi.spyOn(benchmarkingApi, "getBenchmarking").mockResolvedValue({ groups: [], excluded: [] });
  render(<PortfolioPage />);
  expect(await screen.findByText(/benchmarking interno/i)).toBeInTheDocument();
});
```

**Step 2: Run test to verify it fails**
Run: `cd frontend && npm test -- app/portfolio/page.test.tsx`
Expected: FAIL — `BenchmarkingPanel` not rendered yet.

**Step 3: Write minimal implementation**
```typescript
// frontend/app/portfolio/page.tsx
import { BenchmarkingPanel } from "../../components/BenchmarkingPanel";
import { PortfolioDrilldown } from "../../components/PortfolioDrilldown";

export default function PortfolioPage() {
  return (
    <main>
      <h1>Portfólio de unidades</h1>
      <PortfolioDrilldown />
      <BenchmarkingPanel />
    </main>
  );
}
```

**Step 4: Run test to verify it passes**
Run: `cd frontend && npm test -- app/portfolio/page.test.tsx`
Expected: PASS. Re-run the full existing portfolio test file to confirm no regression against
its pre-existing assertions.

**Step 5: Commit**
`git add frontend/app/portfolio/page.tsx frontend/app/portfolio/page.test.tsx && git commit -m "feat: embed BenchmarkingPanel on the existing /portfolio page (M7-3, tela 4)"`

---

### Task 69: `/integrations` respects the `m8_iot_integration_hub` feature flag (M10-4, frontend half)

**Files:**
- Create: `frontend/lib/featureFlags.ts`
- Modify: `frontend/app/integrations/page.tsx`
- Test: `frontend/lib/featureFlags.test.ts`
- Modify: `frontend/app/integrations/page.test.tsx`

**Step 1: Write the failing test**
```typescript
// frontend/lib/featureFlags.test.ts
import { describe, it, expect, vi, afterEach } from "vitest";
import * as api from "./api";
import { getMyFeatureFlags } from "./featureFlags";

afterEach(() => vi.restoreAllMocks());

describe("featureFlags lib", () => {
  it("getMyFeatureFlags calls GET /feature-flags/me", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ flags: {} });
    await getMyFeatureFlags();
    expect(spy).toHaveBeenCalledWith("/feature-flags/me");
  });
});
```
Add to `frontend/app/integrations/page.test.tsx` (read the existing file first to match its
style):
```typescript
it("shows a disabled-module message instead of the form when m8_iot_integration_hub is off", async () => {
  const featureFlagsApi = await import("../../lib/featureFlags");
  vi.spyOn(featureFlagsApi, "getMyFeatureFlags").mockResolvedValue({
    flags: { m8_iot_integration_hub: false },
  });
  render(<IntegrationsPage />);
  expect(await screen.findByText(/módulo desabilitado/i)).toBeInTheDocument();
  expect(screen.queryByText(/nova integração/i)).not.toBeInTheDocument();
});
```

**Step 2: Run test to verify it fails**
Run: `cd frontend && npm test -- lib/featureFlags.test.ts app/integrations/page.test.tsx`
Expected: FAIL — module not found / disabled-state message never shown.

**Step 3: Write minimal implementation**
```typescript
// frontend/lib/featureFlags.ts
import { apiFetch } from "./api";

export function getMyFeatureFlags(): Promise<{ flags: Record<string, boolean> }> {
  return apiFetch("/feature-flags/me");
}
```
```typescript
// frontend/app/integrations/page.tsx
"use client";
import { useEffect, useState } from "react";
import { getMyFeatureFlags } from "../../lib/featureFlags";
import { IntegrationForm } from "../../components/IntegrationForm";
import { IntegrationsList } from "../../components/IntegrationsList";

export default function IntegrationsPage() {
  const [refreshKey, setRefreshKey] = useState(0);
  const [enabled, setEnabled] = useState<boolean | null>(null);

  useEffect(() => {
    getMyFeatureFlags().then((r) => setEnabled(r.flags.m8_iot_integration_hub ?? true));
  }, []);

  if (enabled === null) return <main><p>Carregando...</p></main>;
  if (!enabled) {
    return (
      <main>
        <h1>Integrações e fontes de dados</h1>
        <p>Módulo desabilitado para esta organização. Fale com o administrador da VoltAI.</p>
      </main>
    );
  }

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

**Step 4: Run test to verify it passes**
Run: `cd frontend && npm test -- lib/featureFlags.test.ts app/integrations/page.test.tsx`
Expected: PASS. Re-run the full pre-existing `app/integrations/page.test.tsx` suite to confirm no
regression (every pre-existing test must now also mock `getMyFeatureFlags` to resolve
`{ flags: {} }` so it defaults to enabled — update those pre-existing tests' setup if they do not
already pass without touching the module).

**Step 5: Commit**
`git add frontend/lib/featureFlags.ts frontend/app/integrations/page.tsx frontend/lib/featureFlags.test.ts frontend/app/integrations/page.test.tsx && git commit -m "feat: /integrations respects the m8_iot_integration_hub feature flag (M10-4 frontend half)"`

---

# Part E — Regression suite, RBAC-via-direct-API sweep, checklist, final verification

### Task 70: Zero-rows regression suite for `feature_flags`/`notification_preferences`

**Files:**
- Create: `backend/tests/integration/test_m9_m10_zero_rows_regression.py`

**Step 1: Write the failing test**
```python
"""M9-1/M10-4's own complementary proof, mirroring Fase 10's M8-4 regression suite exactly: a
brand-new organization with zero feature_flags rows and zero notification_preferences rows must
see every pre-existing screen behave exactly as it did before this phase -- the new tables'
mere existence changes nothing for an organization that has no rows in them."""
import uuid
import pytest
from httpx import ASGITransport, AsyncClient
from app.main import app
from app.auth.cookies import COOKIE_NAME
from app.db import AsyncSessionLocal
from app.models.membership import Membership
from app.models.organization import Organization
from app.models.role import Role
from app.models.user import User
from fakeredis.aioredis import FakeRedis
from app.auth import dependencies
from app.auth.session import SessionStore
from app.auth.cookies import sign_session_id


async def _fresh_org_admin_cookie(monkeypatch):
    suffix = uuid.uuid4()
    async with AsyncSessionLocal() as session:
        org = Organization(name=f"Fase11 ZeroRows Org {suffix}")
        session.add(org)
        await session.flush()
        role = (await session.execute(
            __import__("sqlalchemy").select(Role).where(
                Role.name == "org_admin", Role.organization_id.is_(None))
        )).scalar_one()
        user = User(email=f"zero-rows-{suffix}@test.local")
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
    return sign_session_id(session_id), org_id


@pytest.mark.asyncio
async def test_integrations_list_still_works_with_zero_feature_flags_rows(monkeypatch):
    cookie, _ = await _fresh_org_admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/integrations", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 200
    assert resp.json()["is_empty"] is True


@pytest.mark.asyncio
async def test_notifications_list_still_works_with_zero_notification_preferences_rows(monkeypatch):
    cookie, _ = await _fresh_org_admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/notifications", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 200
    assert resp.json()["is_empty"] is True


@pytest.mark.asyncio
async def test_feature_flags_me_still_works_and_defaults_every_module_enabled(monkeypatch):
    cookie, _ = await _fresh_org_admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/feature-flags/me", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 200
    assert all(resp.json()["flags"].values())


@pytest.mark.asyncio
async def test_reports_and_benchmarking_are_empty_not_broken_for_a_brand_new_org(monkeypatch):
    cookie, _ = await _fresh_org_admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        exec_resp = await client.get("/reports/executive", cookies={COOKIE_NAME: cookie})
        tech_resp = await client.get("/reports/technical", cookies={COOKIE_NAME: cookie})
        bench_resp = await client.get("/benchmarking", cookies={COOKIE_NAME: cookie})
    assert exec_resp.json()["lines"] == []
    assert tech_resp.json()["lines"] == []
    assert bench_resp.json() == {"groups": [], "excluded": []}
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_m9_m10_zero_rows_regression.py -x`
Expected: PASS already if every prior task's route is correctly fail-open/empty-safe — if any
assertion fails, it pinpoints exactly which new route broke the "zero rows is safe" contract,
which is the point of this task even though it is not expected to start red.

**Step 3: Write minimal implementation**
None expected — this task is a regression guard written after the fact, mirroring Fase 10's own
M8-4 suite's role exactly. If it fails, fix whichever route it names (do not weaken the test).

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/integration/test_m9_m10_zero_rows_regression.py -x`
Expected: PASS

**Step 5: Commit**
`git add backend/tests/integration/test_m9_m10_zero_rows_regression.py && git commit -m "test: add M9/M10 zero-rows regression suite (mirrors Fase 10's M8-4 pattern)"`

---

### Task 71: RBAC-via-direct-API sweep for every new sensitive endpoint (M10-1's own acceptance criterion)

**Files:**
- Create: `backend/tests/integration/test_fase11_rbac_direct_api_calls.py`

**Step 1: Write the failing test**
```python
"""M10-1's own acceptance criterion: 'todo endpoint sensível checa permissão no backend; teste
cobre tentativa via chamada direta à API (não só via UI).' One table, one test function per
sensitive endpoint, each using a role that does NOT hold the required permission, asserting 403
(never 404, never 500) -- consolidated here so the whole administration surface's RBAC posture
is visible in one file, on top of (not instead of) each route's own dedicated RBAC test from
earlier tasks."""
import uuid
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from app.main import app
from app.auth.cookies import COOKIE_NAME, sign_session_id
from app.auth.session import SessionStore
from app.auth import dependencies
from app.db import AsyncSessionLocal
from app.models.membership import Membership
from app.models.organization import Organization
from app.models.role import Role
from app.models.user import User
from fakeredis.aioredis import FakeRedis
from tests.integration.test_meters_route_create import _admin_cookie


async def _executive_viewer_cookie(monkeypatch):
    # executive_viewer has none of: audit_logs.read, organizations.manage, roles.read,
    # platform.read, platform.manage (Assumption 22/23) -- the weakest client role for this sweep.
    suffix = uuid.uuid4()
    async with AsyncSessionLocal() as session:
        org = Organization(name=f"Fase11 RBAC Org {suffix}")
        session.add(org)
        await session.flush()
        role = (await session.execute(
            select(Role).where(Role.name == "executive_viewer", Role.organization_id.is_(None))
        )).scalar_one()
        user = User(email=f"rbac-sweep-{suffix}@test.local")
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
    return sign_session_id(session_id)


@pytest.mark.asyncio
async def test_executive_viewer_cannot_read_audit_logs_via_direct_api_call(monkeypatch):
    cookie = await _executive_viewer_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/audit-logs", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 403


@pytest.mark.asyncio
async def test_executive_viewer_cannot_patch_organization_settings_via_direct_api_call(monkeypatch):
    cookie = await _executive_viewer_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.patch(
            "/organizations/me", json={"timezone": "America/Recife"}, cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 403


@pytest.mark.asyncio
async def test_executive_viewer_cannot_read_roles_catalog_via_direct_api_call(monkeypatch):
    cookie = await _executive_viewer_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/roles", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 403


@pytest.mark.asyncio
async def test_executive_viewer_cannot_patch_memberships_via_direct_api_call(monkeypatch):
    cookie = await _executive_viewer_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.patch(
            f"/memberships/{uuid.uuid4()}", json={"status": "removed"},
            cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 403  # rejected by require_permission before the 404 lookup even runs


@pytest.mark.asyncio
async def test_org_admin_cannot_reach_platform_endpoints_via_direct_api_call(monkeypatch):
    cookie, _ = await _admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        orgs_resp = await client.get("/platform/organizations", cookies={COOKIE_NAME: cookie})
        flags_resp = await client.patch(
            "/platform/feature-flags",
            json={"organization_id": str(uuid.uuid4()), "module_key": "m8_iot_integration_hub",
                  "enabled": False},
            cookies={COOKIE_NAME: cookie})
    assert orgs_resp.status_code == 403
    assert flags_resp.status_code == 403
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_fase11_rbac_direct_api_calls.py -x`
Expected: PASS already, given every route added in Parts C correctly used `require_permission`
from the start — this sweep is the explicit, consolidated proof the backlog's own acceptance
criterion asks for, not new production code. If any assertion unexpectedly returns 200/404/500
instead of 403, that pinpoints a missing/wrong `require_permission(...)` call to fix.

**Step 3: Write minimal implementation**
None expected.

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/integration/test_fase11_rbac_direct_api_calls.py -x`
Expected: PASS

**Step 5: Commit**
`git add backend/tests/integration/test_fase11_rbac_direct_api_calls.py && git commit -m "test: consolidate RBAC-via-direct-API-call sweep for the Fase 11 administration surface"`

---

### Task 72: Update `TENANCY_ISOLATION_CHECKLIST.md`

**Files:**
- Modify: `backend/tests/TENANCY_ISOLATION_CHECKLIST.md`

**Step 1–4: N/A (documentation task).**

**Step 5: Append a new section**
```markdown
## Fase 11 (M7-2/M7-3, M9-1/M9-2, M10-1 a M10-4) coverage

Fase 11 adds two new tables with their own `organization_id` (`notification_preferences`,
`feature_flags`), each following the exact same two-migration create+RLS pattern every prior
phase used:

- `notification_preferences` — `tests/integration/test_rls_notification_preferences.py` (two-org
  isolation, added alongside `0054_rls_notification_preferences`), plus HTTP-level coverage via
  `tests/integration/test_notification_preferences_route.py` (each user's own preferences are
  scoped by `(organization_id, user_id)`, never organization-wide).
- `feature_flags` — `tests/integration/test_rls_feature_flags.py` (two-org isolation, added
  alongside `0056_rls_feature_flags`), plus `tests/integration/test_platform_feature_flags_route.py`
  (confirms a client-org role can never reach the PATCH endpoint that would let it write another
  organization's flags in the first place — the isolation boundary here is permission-based,
  `platform.manage` being granted to no client role at all, not just RLS).

Fase 11's own new wrinkle: **the first (and only) deliberate RLS bypass in this codebase.**
`voltai_platform` (migration `0059`, ADR-0023) is `BYPASSRLS` by design, used exclusively by
`platform_scoped_session()` (`app/db.py`) and exclusively from `routes_platform.py`. This is
**not** a gap in the isolation pattern above — it is the one, intentionally narrow exception
ADR-0004 (Fase 2) already anticipated, bounded by `platform_admin`'s own permission set (granted
to no client role) rather than by RLS. `tests/integration/test_platform_role_bypasses_rls.py`
proves the bypass works (a positive test, unlike every other table's own "proves isolation holds"
test), and `tests/integration/test_platform_organizations_route.py`/
`test_platform_feature_flags_route.py` prove a client-org role gets 403 before ever reaching a
query that would use that bypass.

Two additive, non-isolation-relevant schema changes also ship in this phase and need no new
isolation test of their own: `notifications.type`'s widened `CHECK` constraint (migration `0057`,
covered by `tests/integration/test_migration_notifications_type_widen.py` — `notifications` was
already RLS-isolated since Fase 8) and `organizations.retention_policy`/`organizations.is_platform`
(migration `0058`, covered by
`tests/integration/test_migration_organizations_retention_and_platform.py` — `organizations` is
the tenant root and was never itself RLS-scoped by `organization_id`, by design, since Fase 2).

`app/jobs/notification_escalation.py` (Task 33) is this phase's own instance of "a job writes to
an existing RLS-protected table through a new code path," the same pattern Fase 9's
`test_savings_verification_end_to_end.py` first named and Fase 10 repeated for
`integration_polling.py` — proven by `tests/integration/test_run_notification_escalation_job.py`'s
own assertions, each scoped to a freshly-created organization.

**M10-1's own acceptance criterion** ("todo endpoint sensível checa permissão no backend...
testado via chamada direta à API") is additionally covered by a dedicated, consolidated sweep,
`tests/integration/test_fase11_rbac_direct_api_calls.py` (Task 71) — on top of, not instead of,
each individual route's own RBAC test from its own task.

Fase 12 and beyond must follow the exact same pattern for any new table (one two-org
`tenant_scoped_session` isolation test per new table, added in the same task as its RLS-enabling
migration, plus at least one HTTP-level 403/404 test for its primary read/write routes), and
should additionally note this phase's own "narrowly-scoped BYPASSRLS role, gated by permission
rather than by RLS" pattern (`voltai_platform`) as the template for any future genuinely
cross-organization read a later phase might need — never a second ad-hoc bypass role, and never
widening an existing table's own RLS policy to special-case a role inline.
```

---

### Task 73: Final verification

**Files:** None (verification only).

**Step 1–4: N/A.**

**Step 5: Run the full suite and confirm every backlog acceptance criterion is covered**

Backend:
```
cd backend && alembic upgrade head && pytest -q
```
Expected: all tests pass, including every test added across Parts A–E (Tasks 1–72) and every
pre-existing test from Fases 2–10 (no regression).

Frontend:
```
cd frontend && npm test
```
Expected: all tests pass, including every test added in Part D and every pre-existing component/
page test (no regression, including the updated `app/portfolio/page.test.tsx` and
`app/integrations/page.test.tsx`).

Acceptance-criterion-to-implementation mapping (cross-check manually before calling the phase
done):

| Backlog item | Acceptance criterion (summarized) | Satisfied by |
|---|---|---|
| M7-2 | Export PDF/XLSX/CSV; every number traceable to a source row | Tasks 22–26, 43–46, 64–67 (`ReportLine.source_ids` never empty, Task 22's own tests) |
| M7-3 | Compare only `type`+occupancy-compatible units, never silently | Tasks 21, 26, 42, 67–68 |
| M9-1 | Mute `low` freely; never mute `critical` without explicit confirmation | Tasks 16, 18, 35, 51 |
| M9-2 | Unconfirmed critical escalates to the hierarchical superior after N hours | Tasks 19, 20, 33, 34 |
| M10-1 | Every sensitive endpoint checks permission server-side, proven via direct API call | Tasks 1, 37–40, 71 |
| M10-2 | Search audit trail by user/entity/period, read-only | Task 41 (no write path exists in `routes_audit.py` at all) |
| M10-3 | Cross-org view restricted to a platform (non-client) role | Tasks 13, 15, 18, 47 |
| M10-4 | Disabling a module hides navigation and blocks its endpoints (defense in depth) | Tasks 6–9, 12, 27–30, 48, 69 (reference-enforced on `m8_iot_integration_hub`; ADR-0022 documents the remaining nine modules as a follow-up) |

Any row whose "Satisfied by" tasks do not all pass in the full-suite run above means the phase is
**not** ready to be marked complete per `docs/implementation-plan.md`'s own "Critério de avanço"
— fix the specific failing task before proceeding, never relax the acceptance criterion.

