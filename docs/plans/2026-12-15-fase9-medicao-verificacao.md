# Fase 9 — Medição e Verificação (M6-1 a M6-3; tela 19) Implementation Plan

**Goal:** Ship a versioned energy baseline per action plan (`baselines`, IPMVP-style, append-only —
a new baseline is always a new row, never an `UPDATE`), an optional and explicit climate/
production/occupancy adjustment with a documented free-text source (never a silent "neutral"
assumption when absent), and a two-stage savings measurement (`savings_measurements`) that starts
as deterministic, immediate `"estimated"` savings the moment a completed action plan has at least
one audited post-intervention bill, and later graduates — in place, never duplicated — to
`"verified"` once a periodic job confirms enough time has passed, closing Fase 8/ADR-0016's own
forward reference ("comparação só é exibida como verificada após processo do Módulo 6"). Exposed
through one new route module (`routes_measurements.py`) and one new screen, Medição e verificação
(tela 19), that always shows baseline, adjustment (or literally "não ajustado"), and estimated vs.
verified savings side by side — never summed into one aggregate number.

**Architecture:** Same two-layer "motor" split as every prior phase. (1) Pure, DB-free functions in
`app/analytics/baseline_calculation.py` (M6-1's sum-of-audited-months arithmetic),
`app/analytics/adjustment_factors.py` (M6-2's optional, explicit adjustment — "ajustado"/"não
ajustado" only, never a silently-assumed neutral factor), and `app/analytics/savings_calculation.py`
(M6-3's estimated/verified savings arithmetic plus the pure "is this measurement old enough to
verify" check) — each independently unit tested with plain `Decimal`/`datetime` values, no Postgres.
(2) A DB-touching job function, `app/jobs/savings_verification.py::
verify_eligible_savings_measurements_for_organization`, that loads real `savings_measurements`/
`action_plans` rows through `tenant_scoped_session` (RLS-enforced, mirroring every other job/route
in this codebase), re-sums each eligible row's already-fixed post-intervention window from audited
`energy_bills`, and flips it `estimated → verified` in place — with a thin
`scripts/run_savings_verification_check.py` CLI wrapper, exactly mirroring Fases 6/7/8's job/CLI
split. One extension to an existing route (`routes_action_plans.py`'s `create_action_plan` gains a
best-effort auto-baseline side effect, per Jornada 4 step 2) and one new route module
(`app/api/routes_measurements.py`) expose the read/write surface behind two new permissions. One
new frontend screen (`/action-plans/[id]/measurement`, tela 19) consumes these routes, following
the `ActionPlanTracker`/`RecommendationsBoard` component precedents exactly, and
`ActionPlanTracker.tsx` gains a link to it for completed plans.

**Tech Stack:** Same as Fases 2–8 (Python 3.12, FastAPI, SQLAlchemy 2.0 async/asyncpg,
PostgreSQL 16, pytest + pytest-asyncio + httpx + fakeredis, Next.js 15, Vitest +
`@testing-library/react` + jsdom). No new runtime dependency — the baseline/adjustment/savings
engines are plain `Decimal`/`datetime` Python, per `architecture.md` §7's own "motor" contract
(deterministic, versioned, no ML, no LLM for any number). `python-dateutil` (already a dependency
since Fase 8's Task 32) is reused for calendar-month arithmetic.

## Conventions note (read this before writing any test in this plan)

Carried forward unchanged from Fases 6/7/8's own conventions notes:

- Every test in this plan that asserts `"is_empty": true`, an exact row count, or "zero X for this
  org" creates its **own freshly-created, uniquely-named organization** first
  (`Organization(name=f"... {uuid.uuid4()}")`), never the shared `"VoltAI Demo Org"`.
- Every other test (happy-path, filters, job runs, mutations) is free to use the shared demo org
  via `seed_all`/`_admin_cookie` as every prior phase's tests do, **as long as its assertion is
  scoped to a specific row it just created/returned by id**, never to an org-wide count.
- The GET-route RLS-wiring regression test (`test_..._route_enforces_rls.py`) is written exactly
  per the pattern Fase 5 established and Fases 6/7/8 repeated — including its own documented,
  accepted vacuity (`Depends(get_db_for_session)` binds to the real function object at route-
  decoration time, so monkeypatching the module attribute afterward does not actually redirect the
  route; the test still asserts `calls["plain"] == 0`, which holds unconditionally because the
  route's source code simply never references `get_db` at all — a regression guard against someone
  *adding* a `get_db` call later, not a live proof of RLS wiring). This plan does the same for its
  own new GET routes (Tasks 20, 25).
- asyncpg fixtures use real `date()`/`Decimal()` objects, never ISO strings, wherever a Python-side
  value (not raw SQL `text()`) is bound.
- `git add` uses explicit file paths in every task's commit, never `-A`/`.`/`-a`.

## Assumptions

Every judgment call below is a deliberate, reversible default — flag any of these to the client/
architect if it turns out wrong; none of them are load-bearing for later phases to work around.

1. **Repo state (verified live, not assumed):** `git log -1` shows `HEAD` at `3bf9474`
   ("docs: extend tenancy isolation checklist with Fase 8 tables and job coverage"), `git status
   --short` is empty (clean tree), `backend/migrations/versions/` tops out at
   `0044_rls_notifications.py`, and `docs/decisions/` tops out at `ADR-0017-notifications-v1-
   scope-boundary.md`. Fase 8 is fully implemented exactly as its own plan describes, **with one
   live deviation from that plan's own literal text, spot-checked directly in
   `backend/app/analytics/intervention_comparison.py`:** the `ESTIMATED_NOT_VERIFIED_LABEL`
   constant's *value* is `"estimado, não confirmado"`, not the plan's first-drafted
   `"estimado, não verificado"` — ADR-0016 itself documents why ("não verificado" still contains
   the stem "verificad," which would defeat the label's whole purpose). **This plan reuses
   `"estimado, não confirmado"` as the live, correct string everywhere it needs to echo Fase 8's
   label**, and never reintroduces the word "verificado"/"verificada" anywhere except on a
   `savings_measurements` row that has actually gone through this phase's own verification job.
   This plan adds migrations `0045`–`0049` and ADRs `0018`–`0019`.
2. **`savings_measurements`'s schema is exactly `data-model.md`'s own spec (lines 176–182), with no
   invented columns.** `id, organization_id, action_plan_id, baseline_id, method, period_start,
   period_end, baseline_consumption, adjusted_baseline_consumption, actual_consumption,
   estimated_savings, verified_savings (nullable até verificação), savings_type, adjustment_factors,
   evidence_file_ids`. Only `verified_savings` is marked nullable in `data-model.md`'s own prose —
   every other column (including `actual_consumption`) is therefore `NOT NULL`, per Fase 8's own
   Assumption-2 precedent of taking the nullability list literally. This directly shapes Assumption
   8 below (why a measurement cannot be created before at least one audited post-intervention bill
   exists).
3. **`baselines` is a new entity this plan must design from scratch** — `data-model.md` only
   mentions it in passing (`savings_measurements.baseline_id (fk interna para o registro de linha
   de base)`). Minimum fields per this plan's own instructions: `id, organization_id, site_id,
   action_plan_id, method (IPMVP_A|IPMVP_B|IPMVP_C|IPMVP_D), period_start, period_end,
   baseline_consumption numeric(14,3), computed_at, created_at`, plus `unit text` (data-model.md
   §1's own universal convention: "Quantidades de energia: numeric(14,3) com unit text explícito
   ... nunca uma unidade implícita" — every other quantity table in this codebase, e.g.
   `energy_bills.unit`, already follows this, so `baselines` does too even though the prompt's own
   minimum-fields list didn't spell out `unit`). **No `updated_at` column at all** — `baselines` is
   this codebase's second append-only table (after `audit_logs`), for the same reason: M6-1's own
   acceptance criterion is "baseline versionada, nunca sobrescrita silenciosamente — nova baseline
   cria novo registro, mantém histórico." Migration `0047` additionally `REVOKE`s `UPDATE`/`DELETE`
   and adds a rejection trigger, mirroring `0011_audit_logs_append_only.py` exactly (same
   `voltai_app` role, same trigger-function shape) — DB-level enforcement, not just "the code never
   calls `UPDATE`."
4. **Baseline versioning is scoped per `action_plan`, not per `site` globally — per this plan's own
   explicit instruction**, even though `site_id` is also stored directly on `baselines` (a
   deliberate, Recommendation-style denormalization: `site_id` is reachable via
   `action_plan_id → recommendation_id → site_id`, but `recommendations` already carries its own
   `site_id` directly rather than forcing every reader through `anomaly_id`, and `baselines` follows
   that same precedent for simpler queries). A cancelled-and-replanned action plan (Fase 8's
   `cancel` route) gets an entirely new `action_plans` row via a fresh `POST /action-plans`, which
   in turn gets its own fresh baseline — the old, cancelled plan's baseline rows are simply never
   touched again, consistent with "history preserved."
5. **Baseline auto-creation is an extension of `routes_action_plans.py::create_action_plan`, not a
   separate event/queue mechanism — a deliberate decision, not the only possible one.** `rq` is
   still unwired in this codebase (confirmed live, same check every prior phase has made), and no
   tela asks for "baseline sendo calculada em segundo plano" — Jornada 4 step 2 describes it as
   synchronous and immediate ("cria plano com responsável e prazo; sistema registra `baseline`
   automaticamente"). The alternative (a separate `baseline_auto_create` job polling for action
   plans with no baseline yet) would add latency and an extra moving part for a computation that is
   already fast (one `SELECT` + one `INSERT`, no external call) — rejected per ADR-0007's own
   "synchronous unless it's slow or needs retry/backoff" reasoning, applied here without a
   dedicated new ADR (this is additive and reversible, not a scope boundary).
6. **Auto-baseline-on-creation is best-effort, never blocking.** If a site has zero audited
   `energy_bills` in the 3-month pre-window at the moment an `action_plans` row is created (e.g. a
   brand-new site), `create_action_plan` still succeeds — the plan's own creation has never
   depended on billing history in Fase 8, and introducing that dependency now would be a breaking,
   undiscussed change to an already-shipped flow. The response body's `baseline` field is `null` in
   that case (no opinion, not a guessed `0.000`), and `POST /action-plans/{id}/baselines` (Task 18)
   remains available for the Gestor to register a baseline manually once enough billing history
   exists.
7. **The baseline window is always exactly 3 calendar months immediately before the action plan's
   creation timestamp, for both the automatic and the manual baseline-creation path.** This is the
   same "round, memorable, order-of-magnitude" window ADR-0010/ADR-0016 already established in this
   codebase (not a statistically fitted figure), chosen specifically to match ADR-0016's own 3-
   month comparison window so the two mechanisms stay mentally consistent even though they are
   computed independently.
8. **A `savings_measurements` row cannot be created until the post-intervention window
   (`[completed_at`'s month start, `+3` calendar months`)`) already has at least one audited
   `energy_bills` row.** This is the direct, deliberate consequence of Assumption 2:
   `actual_consumption` is `NOT NULL` in `data-model.md`'s own schema, and a freshly-completed plan
   with *zero* post-intervention bills yet would otherwise force `actual_consumption = 0`, which
   would make `estimated_savings` silently equal the *entire* baseline — a disguised 100%-savings
   number this codebase's own "null, not a guessed number" discipline (anomalies' gap handling,
   `PeriodPoint.has_data`, `compute_baseline_consumption` itself) exists specifically to forbid.
   "Estimada, imediata" (M6-3) means **no need to wait for the full, mature verification window** —
   just at least one real billing cycle's worth of post-intervention data — not "available with
   zero data." `POST /action-plans/{id}/savings-measurements` returns `409` when this precondition
   fails, naming the missing precondition explicitly.
9. **The measurement window (`period_start`/`period_end`) is fixed once, at `savings_measurements`
   creation time, and is never changed afterward — only `actual_consumption`, `verified_savings`,
   `savings_type` and `updated_at` are ever updated, by the verification job (Task 15), and always
   in place (never a second row).** `period_start` = the first day of the month containing
   `action_plans.completed_at`; `period_end` = `period_start + 3 calendar months` (same 3-month
   convention as Assumption 7/ADR-0016). At creation time this window may still be partially in the
   future (e.g. a plan completed 3 weeks ago has a window extending ~2 more months forward), so
   `actual_consumption` reflects *whatever audited bills already exist* in that window right now —
   honest, if incomplete. Once `app/analytics/savings_calculation.py::is_eligible_for_verification`
   says enough real time has passed (Assumption 10), the SAME window is simply re-summed with
   presumably-now-complete billing data, and the row is updated in place — `data-model.md`'s own
   column list (one `estimated_savings` column, one `verified_savings` column, both on a single
   row) is itself the evidence this is meant to be one evolving row's lifecycle, not two parallel
   measurement rows.
10. **"Tempo suficiente" (M6-3's job) is a fixed, documented, revisable constant:
    `VERIFICATION_ELIGIBILITY_DAYS = 90`**, measured from `action_plans.completed_at` to "now" —
    chosen to be "about 3 months," deliberately consistent with the measurement window's own 3-
    month length (Assumption 9) and ADR-0016's 3-month comparison window, not a statistically fitted
    figure (same ADR-0010 philosophy). Documented in **ADR-0019** (Task 14), which also closes
    ADR-0016's own "Revisit when" forward reference.
11. **V1 implements only the `IPMVP_A` ("whole-facility," historical-baseline) methodology.**
    `data-model.md`'s own `CHECK` constraint lists all four IPMVP options
    (`IPMVP_A|IPMVP_B|IPMVP_C|IPMVP_D`) for forward schema compatibility, but this phase's code
    never computes `B`/`C`/`D` (retrofit-isolation, calibrated simulation, etc. — each requires
    fundamentally different data this codebase doesn't collect yet, e.g. equipment-level
    sub-metering for an isolated retrofit boundary). Every baseline/measurement this phase creates
    is hardcoded `method="IPMVP_A"`; the field is not exposed as a user-chosen request parameter.
    The smallest honest scope, per Fase 7/8's own "pick the smallest input the current data
    supports, document the rest as schema-only placeholders" precedent (ADR-0014, Fase 8
    Assumption 3).
12. **M6-2's climate/production/occupancy adjustment is V1-scoped per `architecture.md` §11 item 3's
    own resolution: no external climate-data integration at all.** Adjustment factors are an
    *optional*, manual, per-`savings_measurements`-row input (`adjustment_factors` jsonb, shaped
    `{"source": "<free text>", "factors": {"clima_pct": "...", "producao_pct": "...",
    "ocupacao_pct": "..."}}`), never computed or fetched automatically. Absence (`None` or `{}`) is
    labeled literally `"não ajustado"` and `adjusted_baseline_consumption` stays `null` — **never**
    copied from `baseline_consumption` (that would silently imply "0% adjustment," the exact
    silent-neutral assumption M6-2's own acceptance criterion forbids). The free-text `source` field
    lives *inside* `adjustment_factors` jsonb rather than as a new dedicated column, mirroring
    Fase 8's own "no invented columns beyond the letter of `data-model.md`'s schema" discipline
    (Assumption 2 there) — `data-model.md` lists exactly one adjustment-related column
    (`adjustment_factors jsonb`) on `savings_measurements`, so the documented source is carried
    inside it, not alongside it. Documented in **ADR-0018** (Task 12).
13. **Two new permissions, reasoned the same way every prior phase's `*.read`/`*.manage` split
    was.** `measurements.read` is granted to all four system roles (established `*.read`-goes-to-
    everyone precedent — M&V numbers are financial-impact data auditors/executives need to see,
    same reasoning as `recommendations.read`/`action_plans.read`). `measurements.manage` (register a
    new baseline, register a savings measurement) is granted only to `org_admin` and
    `facility_manager`, mirroring exactly why `recommendations.manage`/`action_plans.manage` are
    scoped the same way (Jornada 4's protagonist is "Gestor de Unidade"). The auto-baseline side
    effect inside `create_action_plan` requires no *additional* permission beyond the
    `action_plans.manage` that route already requires — it is a side effect of an already-permitted
    action, not a new user-facing capability of its own.
14. **`POST /action-plans/{id}/savings-measurements` requires `action_plans.status == "completed"`,
    mirroring exactly the gate Jornada 4 step 3 describes** ("Ao concluir a intervenção, Gestor
    registra... em Medição e verificação"). A plan that is merely `in_progress`/`overdue` gets `409`,
    the same "not yet, not an error in the caller's code" signal every other lifecycle-gated route
    in this codebase already uses (Fase 8's `start`/`complete`/`cancel` routes against
    `is_legal_transition`).
15. **`GET /action-plans/{id}/measurement` (tela 19's single combined read) never modifies Fase 8's
    existing `GET /action-plans/{id}` response (`intervention_comparison`) — both coexist,
    independently.** `intervention_comparison` stays Fase 8's own lighter-weight, always-"estimado,
    não confirmado" fallback for *any* completed plan (M5-3, Módulo 5 alone); this phase's
    `baseline`/`savings_measurement` pair is the real, heavier M&V artifact (Módulo 6) that can
    actually reach `savings_type == "verified"`. No code in this phase ever writes to or reads from
    `intervention_comparison`'s computation, and no code in this phase ever sets
    `action_plans.*` — `baselines`/`savings_measurements` are the only tables this phase's own
    routes/job write to (besides the one-field `baseline` addition to `create_action_plan`'s
    response body, which reads but does not mutate `action_plans`).
16. **Both new models have a single `id` primary key, so neither needs an `AUDITED_EXCLUDE`
    entry** — every `INSERT` on `baselines`/`savings_measurements` (and every later `UPDATE` on
    `savings_measurements`, from the verification job) is automatically captured in `audit_logs` by
    the existing interceptor with no new code, the exact situation every prior phase's new tables
    were already in. `baselines` never triggers the interceptor's "dirty"/`UPDATE` branch at all, by
    construction (Assumption 3) — it only ever appends. Task 2 is this phase's combined instance of
    that regression check for both tables at once.
17. **Migration/ADR numbering:** five new migrations, `0045_create_baselines`, `0046_rls_baselines`,
    `0047_baselines_append_only`, `0048_create_savings_measurements`,
    `0049_rls_savings_measurements`; two new ADRs, `ADR-0018` (M6-2's climate/production/occupancy
    adjustment scope boundary) and `ADR-0019` (M6-3's estimated→verified transition rule, the
    verification job's "sufficient time" constant, and its execution model — closing ADR-0016's
    forward reference).
18. Numbering in this document restarts at Task 1 (new plan file).

---

# Part A — Permissions + two new tables (migrations + RLS)

### Task 1: Extend permission catalog + role grants for Módulo 6

**Files:**
- Modify: `backend/app/seed.py`
- Test: `backend/tests/integration/test_seed_measurements_permissions.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_seed_measurements_permissions.py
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
async def test_measurements_read_is_granted_to_every_system_role():
    async with AsyncSessionLocal() as session:
        await seed_permissions_and_system_roles(session)
        await session.commit()

        permission = (await session.execute(
            select(Permission).where(Permission.code == "measurements.read"))).scalar_one_or_none()
        assert permission is not None, "measurements.read must be in PERMISSION_CATALOG"
        for role_name in ("org_admin", "facility_manager", "auditor", "executive_viewer"):
            codes = await _granted_codes(session, role_name)
            assert "measurements.read" in codes, f"{role_name} must have measurements.read"


@pytest.mark.asyncio
async def test_measurements_manage_is_granted_only_to_org_admin_and_facility_manager():
    async with AsyncSessionLocal() as session:
        await seed_permissions_and_system_roles(session)
        await session.commit()

        permission = (await session.execute(
            select(Permission).where(Permission.code == "measurements.manage"))).scalar_one_or_none()
        assert permission is not None, "measurements.manage must be in PERMISSION_CATALOG"
        for role_name in ("org_admin", "facility_manager"):
            codes = await _granted_codes(session, role_name)
            assert "measurements.manage" in codes, f"{role_name} must have measurements.manage"
        for role_name in ("auditor", "executive_viewer"):
            codes = await _granted_codes(session, role_name)
            assert "measurements.manage" not in codes, f"{role_name} must NOT have measurements.manage"
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_seed_measurements_permissions.py -q`
Expected: FAIL — neither new permission code exists in `PERMISSION_CATALOG` yet.

**Step 3: Write minimal implementation**
```python
# backend/app/seed.py (modify PERMISSION_CATALOG — append after "notifications.read")
    ("notifications.read", "View and acknowledge your own in-app notifications"),
    ("measurements.read", "View energy baselines and estimated/verified savings measurements"),
    ("measurements.manage", "Register a new baseline version or a savings measurement"),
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
                  "measurements.read", "measurements.manage"],
    "facility_manager": ["users.view", "sites.write", "sites.read",
                          "meters.write", "meters.read",
                          "readings.write", "readings.read",
                          "bills.write", "bills.read", "tariffs.read",
                          "dashboard.read", "anomalies.read", "anomalies.resolve",
                          "forecasts.read", "forecasts.simulate",
                          "recommendations.read", "recommendations.manage",
                          "action_plans.read", "action_plans.manage", "notifications.read",
                          "measurements.read", "measurements.manage"],
    "auditor": ["users.view", "sites.read", "meters.read", "readings.read",
                "bills.write", "bills.read", "bills.audit", "tariffs.read",
                "dashboard.read", "anomalies.read", "forecasts.read",
                "recommendations.read", "action_plans.read", "notifications.read",
                "measurements.read"],
    "executive_viewer": ["sites.read", "meters.read", "readings.read",
                          "bills.read", "tariffs.read",
                          "dashboard.read", "anomalies.read", "forecasts.read",
                          "recommendations.read", "action_plans.read", "notifications.read",
                          "measurements.read"],
}
```

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/integration/test_seed_measurements_permissions.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add measurements permissions and role grants"`

---

### Task 2: Audit-exclude coverage regression tests for Baseline + SavingsMeasurement

**Files:**
- Create: `backend/tests/test_audit_exclude_coverage_m6.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_audit_exclude_coverage_m6.py
import pytest


@pytest.mark.parametrize("module_path, class_name", [
    ("app.models.baseline", "Baseline"),
    ("app.models.savings_measurement", "SavingsMeasurement"),
])
def test_model_has_a_single_id_primary_key_and_is_not_audit_excluded(module_path, class_name):
    import importlib
    from app.audit.interceptor import AUDITED_EXCLUDE

    module = importlib.import_module(module_path)
    model = getattr(module, class_name)
    pk_cols = list(model.__table__.primary_key.columns)
    assert len(pk_cols) == 1 and pk_cols[0].name == "id", (
        f"{class_name} has a non-single-id primary key and must be added to AUDITED_EXCLUDE"
    )
    assert model not in AUDITED_EXCLUDE
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/test_audit_exclude_coverage_m6.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.models.baseline'` (first
parametrized case; the other fails the same way once this one is fixed).

**Step 3: No implementation yet** — this task only adds the regression test; Tasks 3/7 below are
what make each parametrized case pass, one model at a time.

**Step 4: Run test to verify it still fails for the documented reason**
Run: `cd backend && pytest tests/test_audit_exclude_coverage_m6.py -q`
Expected: FAIL the same way — confirms the test is wired correctly before Tasks 3/7 land.

**Step 5: Commit**
`git commit -m "test: add audit-exclude coverage regression test for the two Módulo 6 models"`

---

### Task 3: `Baseline` model

**Files:**
- Create: `backend/app/models/baseline.py`
- Modify: `backend/app/models/__init__.py`
- Test: `backend/tests/test_models_baseline.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_models_baseline.py
def test_baselines_table_has_expected_columns_and_constraints():
    from app.models.baseline import Baseline
    cols = {c.name for c in Baseline.__table__.columns}
    assert {"id", "organization_id", "site_id", "action_plan_id", "method", "period_start",
            "period_end", "baseline_consumption", "unit", "computed_at", "created_at"} <= cols
    assert "updated_at" not in cols  # append-only: no updated_at column at all (Assumption 3)
    assert Baseline.__table__.c.organization_id.nullable is False
    assert Baseline.__table__.c.site_id.nullable is False
    assert Baseline.__table__.c.action_plan_id.nullable is False
    constraint_names = {c.name for c in Baseline.__table__.constraints}
    assert "ck_baselines_method" in constraint_names
    assert "ck_baselines_period_range" in constraint_names
    assert "ck_baselines_baseline_consumption_nonnegative" in constraint_names
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/test_models_baseline.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.models.baseline'`

**Step 3: Write minimal implementation**
```python
# backend/app/models/baseline.py
import uuid
from datetime import date, datetime
from decimal import Decimal
from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, Numeric, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column
from app.models.base import Base


class Baseline(Base):
    """M6-1: a versioned energy baseline for one action_plan. Append-only by design (Assumption
    3) -- there is deliberately no `updated_at` column, and migration 0047 additionally REVOKEs
    UPDATE/DELETE at the database level, mirroring 0011_audit_logs_append_only.py exactly. A new
    baseline for the same action_plan is always a new INSERT (see routes_measurements.py's
    create_baseline, Task 18), never a mutation of an existing row."""

    __tablename__ = "baselines"
    __table_args__ = (
        CheckConstraint("method IN ('IPMVP_A','IPMVP_B','IPMVP_C','IPMVP_D')",
                         name="ck_baselines_method"),
        CheckConstraint("period_end > period_start", name="ck_baselines_period_range"),
        CheckConstraint("baseline_consumption >= 0",
                         name="ck_baselines_baseline_consumption_nonnegative"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True,
                                           server_default=func.gen_random_uuid())
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False)
    site_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("sites.id"), nullable=False)
    action_plan_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("action_plans.id"), nullable=False)
    method: Mapped[str] = mapped_column(nullable=False, server_default="IPMVP_A")
    period_start: Mapped[date] = mapped_column(Date, nullable=False)
    period_end: Mapped[date] = mapped_column(Date, nullable=False)
    baseline_consumption: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    unit: Mapped[str] = mapped_column(nullable=False, server_default="kWh")
    computed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                    server_default=func.now(), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                  server_default=func.now(), nullable=False)
```
```python
# backend/app/models/__init__.py (append)
from app.models.baseline import Baseline  # noqa: F401
```

**Step 4: Run tests to verify they pass**
Run: `cd backend && pytest tests/test_models_baseline.py tests/test_audit_exclude_coverage_m6.py -q`
Expected: `test_models_baseline.py` PASSES; `Baseline`'s audit-exclude case now PASSES too,
`SavingsMeasurement`'s still FAILS (expected — Task 7 fixes that).

**Step 5: Commit**
`git commit -m "feat: add Baseline model (append-only)"`

---

### Task 4: Migration `0045_create_baselines`

**Files:**
- Create: `backend/migrations/versions/0045_create_baselines.py`
- Test: `backend/tests/integration/test_migration_baselines.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_migration_baselines.py
import uuid
import pytest
from sqlalchemy import text
from app.db import engine


async def _org_site_plan(conn) -> tuple:
    org_id = (await conn.execute(text(
        f"INSERT INTO organizations (name) VALUES ('Baseline Migration Org {uuid.uuid4()}') "
        "RETURNING id"))).scalar()
    site_id = (await conn.execute(text(
        "INSERT INTO sites (organization_id, name, area_m2) VALUES (:o, 'Baseline Site', 100) "
        "RETURNING id"), {"o": org_id})).scalar()
    reco_id = (await conn.execute(text(
        "INSERT INTO recommendations (organization_id, site_id, title, "
        "estimated_savings_amount, confidence, priority_score, status) "
        "VALUES (:o, :s, 'Teste', 100.00, 0.8, 40.000, 'approved') RETURNING id"),
        {"o": org_id, "s": site_id})).scalar()
    user_id = (await conn.execute(text(
        f"INSERT INTO users (email) VALUES ('baseline-{uuid.uuid4()}@test.local') RETURNING id"
    ))).scalar()
    plan_id = (await conn.execute(text(
        "INSERT INTO action_plans (organization_id, recommendation_id, title, "
        "owner_user_id, due_date) VALUES (:o, :r, 'Plano', :u, '2027-01-01') RETURNING id"),
        {"o": org_id, "r": reco_id, "u": user_id})).scalar()
    return org_id, site_id, plan_id


@pytest.mark.asyncio
async def test_baselines_table_rejects_an_unknown_method():
    async with engine.begin() as conn:
        org_id, site_id, plan_id = await _org_site_plan(conn)
        with pytest.raises(Exception):
            await conn.execute(text(
                "INSERT INTO baselines (organization_id, site_id, action_plan_id, method, "
                "period_start, period_end, baseline_consumption) VALUES "
                "(:o, :s, :p, 'bogus', '2026-09-01', '2026-12-01', 3000.000)"),
                {"o": org_id, "s": site_id, "p": plan_id})


@pytest.mark.asyncio
async def test_baselines_table_rejects_a_period_end_not_after_period_start():
    async with engine.begin() as conn:
        org_id, site_id, plan_id = await _org_site_plan(conn)
        with pytest.raises(Exception):
            await conn.execute(text(
                "INSERT INTO baselines (organization_id, site_id, action_plan_id, method, "
                "period_start, period_end, baseline_consumption) VALUES "
                "(:o, :s, :p, 'IPMVP_A', '2026-12-01', '2026-12-01', 3000.000)"),
                {"o": org_id, "s": site_id, "p": plan_id})


@pytest.mark.asyncio
async def test_baselines_table_accepts_a_valid_row_with_defaults():
    async with engine.begin() as conn:
        org_id, site_id, plan_id = await _org_site_plan(conn)
        row = (await conn.execute(text(
            "INSERT INTO baselines (organization_id, site_id, action_plan_id, "
            "period_start, period_end, baseline_consumption) VALUES "
            "(:o, :s, :p, '2026-09-01', '2026-12-01', 3000.000) RETURNING id, method, unit"),
            {"o": org_id, "s": site_id, "p": plan_id})).one()
        assert row.method == "IPMVP_A"
        assert row.unit == "kWh"
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_migration_baselines.py -q`
Expected: FAIL with `UndefinedTable: relation "baselines" does not exist`

**Step 3: Write minimal implementation**
```python
# backend/migrations/versions/0045_create_baselines.py
"""create baselines"""
from alembic import op
import sqlalchemy as sa

revision = "0045"
down_revision = "0044"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "baselines",
        sa.Column("id", sa.dialects.postgresql.UUID(as_uuid=True), primary_key=True,
                   server_default=sa.text("gen_random_uuid()")),
        sa.Column("organization_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("site_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("sites.id"), nullable=False),
        sa.Column("action_plan_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("action_plans.id"), nullable=False),
        sa.Column("method", sa.Text, nullable=False, server_default="IPMVP_A"),
        sa.Column("period_start", sa.Date, nullable=False),
        sa.Column("period_end", sa.Date, nullable=False),
        sa.Column("baseline_consumption", sa.Numeric(14, 3), nullable=False),
        sa.Column("unit", sa.Text, nullable=False, server_default="kWh"),
        sa.Column("computed_at", sa.DateTime(timezone=True), nullable=False,
                   server_default=sa.text("now()")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                   server_default=sa.text("now()")),
        sa.CheckConstraint("method IN ('IPMVP_A','IPMVP_B','IPMVP_C','IPMVP_D')",
                            name="ck_baselines_method"),
        sa.CheckConstraint("period_end > period_start", name="ck_baselines_period_range"),
        sa.CheckConstraint("baseline_consumption >= 0",
                            name="ck_baselines_baseline_consumption_nonnegative"),
    )


def downgrade() -> None:
    op.drop_table("baselines")
```

**Step 4: Run to verify it passes**
Run:
```bash
cd backend
VOLTAI_DATABASE_URL=postgresql+asyncpg://voltai:voltai@localhost:5432/voltai alembic upgrade head
pytest tests/integration/test_migration_baselines.py -q
```
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add baselines migration with method/period CHECK constraints"`

---

### Task 5: Migration `0046_rls_baselines`

**Files:**
- Create: `backend/migrations/versions/0046_rls_baselines.py`
- Test: `backend/tests/integration/test_rls_baselines.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_rls_baselines.py
import uuid
import pytest
from sqlalchemy import text
from app.db import tenant_scoped_session


@pytest.mark.asyncio
async def test_org_a_cannot_read_org_b_baseline():
    suffix = uuid.uuid4()
    async for session in tenant_scoped_session(None):
        rows = (await session.execute(text(
            "INSERT INTO organizations (name) VALUES "
            f"('Baseline Iso A {suffix}'), ('Baseline Iso B {suffix}') RETURNING id, name"
        ))).all()
        await session.commit()
    by_name = {name: str(oid) for oid, name in rows}
    org_a_id = by_name[f"Baseline Iso A {suffix}"]
    org_b_id = by_name[f"Baseline Iso B {suffix}"]

    async for session in tenant_scoped_session(org_a_id):
        site_id = (await session.execute(text(
            "INSERT INTO sites (organization_id, name, area_m2) VALUES (:o, 'Iso Site', 100) "
            "RETURNING id"), {"o": org_a_id})).scalar()
        reco_id = (await session.execute(text(
            "INSERT INTO recommendations (organization_id, site_id, title, "
            "estimated_savings_amount, confidence, priority_score, status) "
            "VALUES (:o, :s, 'Teste', 100.00, 0.8, 40.000, 'approved') RETURNING id"),
            {"o": org_a_id, "s": site_id})).scalar()
        user_id = (await session.execute(text(
            f"INSERT INTO users (email) VALUES ('baseline-iso-{suffix}@test.local') "
            "RETURNING id"))).scalar()
        plan_id = (await session.execute(text(
            "INSERT INTO action_plans (organization_id, recommendation_id, title, "
            "owner_user_id, due_date) VALUES (:o, :r, 'Plano', :u, '2027-01-01') RETURNING id"),
            {"o": org_a_id, "r": reco_id, "u": user_id})).scalar()
        baseline_id = (await session.execute(text(
            "INSERT INTO baselines (organization_id, site_id, action_plan_id, "
            "period_start, period_end, baseline_consumption) VALUES "
            "(:o, :s, :p, '2026-09-01', '2026-12-01', 3000.000) RETURNING id"),
            {"o": org_a_id, "s": site_id, "p": plan_id})).scalar()
        await session.commit()

    async for session in tenant_scoped_session(org_b_id):
        result = await session.execute(text("SELECT id FROM baselines WHERE id = :b"),
                                         {"b": baseline_id})
        assert result.first() is None
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_rls_baselines.py -q`
Expected: FAIL — row is visible cross-org without RLS.

**Step 3: Write minimal implementation**
```python
# backend/migrations/versions/0046_rls_baselines.py
"""enable row-level security on baselines"""
from alembic import op

revision = "0046"
down_revision = "0045"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE baselines ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE baselines FORCE ROW LEVEL SECURITY")
    op.execute("""
        CREATE POLICY baselines_isolation ON baselines
        USING (organization_id = NULLIF(current_setting('app.current_org', true), '')::uuid)
    """)


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS baselines_isolation ON baselines")
    op.execute("ALTER TABLE baselines DISABLE ROW LEVEL SECURITY")
```

**Step 4: Run to verify it passes**
Run:
```bash
cd backend
VOLTAI_DATABASE_URL=postgresql+asyncpg://voltai:voltai@localhost:5432/voltai alembic upgrade head
pytest tests/integration/test_rls_baselines.py -q
```
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: enable RLS isolation policy on baselines"`

---

### Task 6: Migration `0047_baselines_append_only`

**Files:**
- Create: `backend/migrations/versions/0047_baselines_append_only.py`
- Test: `backend/tests/integration/test_baselines_append_only.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_baselines_append_only.py
import uuid
import pytest
from sqlalchemy import text
from app.db import engine


async def _insert_baseline(conn) -> str:
    org_id = (await conn.execute(text(
        f"INSERT INTO organizations (name) VALUES ('Baseline AppendOnly Org {uuid.uuid4()}') "
        "RETURNING id"))).scalar()
    site_id = (await conn.execute(text(
        "INSERT INTO sites (organization_id, name, area_m2) VALUES (:o, 'Site', 100) "
        "RETURNING id"), {"o": org_id})).scalar()
    reco_id = (await conn.execute(text(
        "INSERT INTO recommendations (organization_id, site_id, title, "
        "estimated_savings_amount, confidence, priority_score, status) "
        "VALUES (:o, :s, 'Teste', 100.00, 0.8, 40.000, 'approved') RETURNING id"),
        {"o": org_id, "s": site_id})).scalar()
    user_id = (await conn.execute(text(
        f"INSERT INTO users (email) VALUES ('appendonly-{uuid.uuid4()}@test.local') "
        "RETURNING id"))).scalar()
    plan_id = (await conn.execute(text(
        "INSERT INTO action_plans (organization_id, recommendation_id, title, "
        "owner_user_id, due_date) VALUES (:o, :r, 'Plano', :u, '2027-01-01') RETURNING id"),
        {"o": org_id, "r": reco_id, "u": user_id})).scalar()
    baseline_id = (await conn.execute(text(
        "INSERT INTO baselines (organization_id, site_id, action_plan_id, "
        "period_start, period_end, baseline_consumption) VALUES "
        "(:o, :s, :p, '2026-09-01', '2026-12-01', 3000.000) RETURNING id"),
        {"o": org_id, "s": site_id, "p": plan_id})).scalar()
    return str(baseline_id)


@pytest.mark.asyncio
async def test_baselines_rejects_an_update():
    async with engine.begin() as conn:
        baseline_id = await _insert_baseline(conn)
        with pytest.raises(Exception, match="append-only"):
            await conn.execute(text(
                "UPDATE baselines SET baseline_consumption = 9999.000 WHERE id = :b"),
                {"b": baseline_id})


@pytest.mark.asyncio
async def test_baselines_rejects_a_delete():
    async with engine.begin() as conn:
        baseline_id = await _insert_baseline(conn)
        with pytest.raises(Exception, match="append-only"):
            await conn.execute(text("DELETE FROM baselines WHERE id = :b"), {"b": baseline_id})
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_baselines_append_only.py -q`
Expected: FAIL — both the `UPDATE` and the `DELETE` succeed with no trigger in place yet.

**Step 3: Write minimal implementation**
```python
# backend/migrations/versions/0047_baselines_append_only.py
"""make baselines append-only: revoke UPDATE/DELETE and add a trigger as defense-in-depth

Mirrors 0011_audit_logs_append_only.py exactly -- M6-1's own acceptance criterion ("baseline
versionada, nunca sobrescrita silenciosamente") is enforced at the database level, not just by
this codebase never calling UPDATE/DELETE on this table.
"""
from alembic import op

revision = "0047"
down_revision = "0046"
branch_labels = None
depends_on = None

TRIGGER_FN = """
CREATE OR REPLACE FUNCTION reject_baseline_mutation() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'baselines is append-only: % is not permitted', TG_OP;
END;
$$ LANGUAGE plpgsql;
"""


def upgrade() -> None:
    op.execute("REVOKE UPDATE, DELETE ON baselines FROM voltai_app")
    op.execute(TRIGGER_FN)
    op.execute("""
        CREATE TRIGGER baselines_no_update
        BEFORE UPDATE ON baselines
        FOR EACH ROW EXECUTE FUNCTION reject_baseline_mutation()
    """)
    op.execute("""
        CREATE TRIGGER baselines_no_delete
        BEFORE DELETE ON baselines
        FOR EACH ROW EXECUTE FUNCTION reject_baseline_mutation()
    """)


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS baselines_no_update ON baselines")
    op.execute("DROP TRIGGER IF EXISTS baselines_no_delete ON baselines")
    op.execute("DROP FUNCTION IF EXISTS reject_baseline_mutation")
    op.execute("GRANT UPDATE, DELETE ON baselines TO voltai_app")
```

**Step 4: Run to verify it passes**
Run:
```bash
cd backend
VOLTAI_DATABASE_URL=postgresql+asyncpg://voltai:voltai@localhost:5432/voltai alembic upgrade head
pytest tests/integration/test_baselines_append_only.py -q
```
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: make baselines append-only (revoke UPDATE/DELETE + rejection trigger)"`

---

### Task 7: `SavingsMeasurement` model

**Files:**
- Create: `backend/app/models/savings_measurement.py`
- Modify: `backend/app/models/__init__.py`
- Test: `backend/tests/test_models_savings_measurement.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_models_savings_measurement.py
def test_savings_measurements_table_has_expected_columns_and_constraints():
    from app.models.savings_measurement import SavingsMeasurement
    cols = {c.name for c in SavingsMeasurement.__table__.columns}
    assert {"id", "organization_id", "action_plan_id", "baseline_id", "method", "period_start",
            "period_end", "baseline_consumption", "adjusted_baseline_consumption",
            "actual_consumption", "estimated_savings", "verified_savings", "savings_type",
            "adjustment_factors", "evidence_file_ids", "created_at", "updated_at"} <= cols
    assert SavingsMeasurement.__table__.c.organization_id.nullable is False
    assert SavingsMeasurement.__table__.c.baseline_id.nullable is False
    assert SavingsMeasurement.__table__.c.actual_consumption.nullable is False
    assert SavingsMeasurement.__table__.c.adjusted_baseline_consumption.nullable is True
    assert SavingsMeasurement.__table__.c.verified_savings.nullable is True
    constraint_names = {c.name for c in SavingsMeasurement.__table__.constraints}
    assert "ck_savings_measurements_method" in constraint_names
    assert "ck_savings_measurements_savings_type" in constraint_names
    assert "ck_savings_measurements_period_range" in constraint_names
    assert "ck_savings_measurements_baseline_consumption_nonnegative" in constraint_names
    assert "ck_savings_measurements_actual_consumption_nonnegative" in constraint_names
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/test_models_savings_measurement.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.models.savings_measurement'`

**Step 3: Write minimal implementation**
```python
# backend/app/models/savings_measurement.py
import uuid
from datetime import date, datetime
from decimal import Decimal
from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, Numeric, func, text
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column
from app.models.base import Base


class SavingsMeasurement(Base):
    """M6-3: one row per action_plan's measurement, created `estimated` (Task 22) and updated in
    place to `verified` by the periodic job (Task 15) once enough time has passed -- never a
    second row for the same measurement (see this plan's Assumption 9). `estimated_savings`/
    `verified_savings` are never clamped at zero: a consumption increase after an intervention is
    reported as a negative number, not hidden."""

    __tablename__ = "savings_measurements"
    __table_args__ = (
        CheckConstraint("method IN ('IPMVP_A','IPMVP_B','IPMVP_C','IPMVP_D')",
                         name="ck_savings_measurements_method"),
        CheckConstraint("savings_type IN ('estimated','verified')",
                         name="ck_savings_measurements_savings_type"),
        CheckConstraint("period_end > period_start", name="ck_savings_measurements_period_range"),
        CheckConstraint("baseline_consumption >= 0",
                         name="ck_savings_measurements_baseline_consumption_nonnegative"),
        CheckConstraint("actual_consumption >= 0",
                         name="ck_savings_measurements_actual_consumption_nonnegative"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True,
                                           server_default=func.gen_random_uuid())
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False)
    action_plan_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("action_plans.id"), nullable=False)
    baseline_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("baselines.id"), nullable=False)
    method: Mapped[str] = mapped_column(nullable=False)
    period_start: Mapped[date] = mapped_column(Date, nullable=False)
    period_end: Mapped[date] = mapped_column(Date, nullable=False)
    baseline_consumption: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    adjusted_baseline_consumption: Mapped[Decimal | None] = mapped_column(
        Numeric(14, 3), nullable=True)
    actual_consumption: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    estimated_savings: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    verified_savings: Mapped[Decimal | None] = mapped_column(Numeric(14, 3), nullable=True)
    savings_type: Mapped[str] = mapped_column(nullable=False, server_default="estimated")
    adjustment_factors: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default="{}")
    evidence_file_ids: Mapped[list[uuid.UUID]] = mapped_column(
        ARRAY(UUID(as_uuid=True)), nullable=False, server_default=text("'{}'::uuid[]"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                  server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                  server_default=func.now(),
                                                  onupdate=func.now(), nullable=False)
```
```python
# backend/app/models/__init__.py (append)
from app.models.savings_measurement import SavingsMeasurement  # noqa: F401
```

**Step 4: Run tests to verify they pass**
Run: `cd backend && pytest tests/test_models_savings_measurement.py tests/test_audit_exclude_coverage_m6.py -q`
Expected: both files fully PASS now (both parametrized audit-exclude cases green).

**Step 5: Commit**
`git commit -m "feat: add SavingsMeasurement model"`

---

### Task 8: Migration `0048_create_savings_measurements`

**Files:**
- Create: `backend/migrations/versions/0048_create_savings_measurements.py`
- Test: `backend/tests/integration/test_migration_savings_measurements.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_migration_savings_measurements.py
import uuid
import pytest
from sqlalchemy import text
from app.db import engine


async def _org_plan_baseline(conn) -> tuple:
    org_id = (await conn.execute(text(
        f"INSERT INTO organizations (name) VALUES ('Measurement Migration Org {uuid.uuid4()}') "
        "RETURNING id"))).scalar()
    site_id = (await conn.execute(text(
        "INSERT INTO sites (organization_id, name, area_m2) VALUES (:o, 'Site', 100) "
        "RETURNING id"), {"o": org_id})).scalar()
    reco_id = (await conn.execute(text(
        "INSERT INTO recommendations (organization_id, site_id, title, "
        "estimated_savings_amount, confidence, priority_score, status) "
        "VALUES (:o, :s, 'Teste', 100.00, 0.8, 40.000, 'approved') RETURNING id"),
        {"o": org_id, "s": site_id})).scalar()
    user_id = (await conn.execute(text(
        f"INSERT INTO users (email) VALUES ('measure-{uuid.uuid4()}@test.local') RETURNING id"
    ))).scalar()
    plan_id = (await conn.execute(text(
        "INSERT INTO action_plans (organization_id, recommendation_id, title, "
        "owner_user_id, due_date, status) VALUES "
        "(:o, :r, 'Plano', :u, '2027-01-01', 'completed') RETURNING id"),
        {"o": org_id, "r": reco_id, "u": user_id})).scalar()
    baseline_id = (await conn.execute(text(
        "INSERT INTO baselines (organization_id, site_id, action_plan_id, "
        "period_start, period_end, baseline_consumption) VALUES "
        "(:o, :s, :p, '2026-09-01', '2026-12-01', 3000.000) RETURNING id"),
        {"o": org_id, "s": site_id, "p": plan_id})).scalar()
    return org_id, plan_id, baseline_id


@pytest.mark.asyncio
async def test_savings_measurements_table_rejects_an_unknown_savings_type():
    async with engine.begin() as conn:
        org_id, plan_id, baseline_id = await _org_plan_baseline(conn)
        with pytest.raises(Exception):
            await conn.execute(text(
                "INSERT INTO savings_measurements (organization_id, action_plan_id, baseline_id, "
                "method, period_start, period_end, baseline_consumption, actual_consumption, "
                "estimated_savings, savings_type) VALUES "
                "(:o, :p, :b, 'IPMVP_A', '2026-12-01', '2027-03-01', 3000.000, 2400.000, "
                "600.000, 'bogus')"),
                {"o": org_id, "p": plan_id, "b": baseline_id})


@pytest.mark.asyncio
async def test_savings_measurements_table_accepts_a_valid_row_with_defaults():
    async with engine.begin() as conn:
        org_id, plan_id, baseline_id = await _org_plan_baseline(conn)
        row = (await conn.execute(text(
            "INSERT INTO savings_measurements (organization_id, action_plan_id, baseline_id, "
            "method, period_start, period_end, baseline_consumption, actual_consumption, "
            "estimated_savings) VALUES "
            "(:o, :p, :b, 'IPMVP_A', '2026-12-01', '2027-03-01', 3000.000, 2400.000, 600.000) "
            "RETURNING id, savings_type, adjustment_factors, evidence_file_ids, verified_savings"),
            {"o": org_id, "p": plan_id, "b": baseline_id})).one()
        assert row.savings_type == "estimated"
        assert row.adjustment_factors == {}
        assert row.evidence_file_ids == []
        assert row.verified_savings is None


@pytest.mark.asyncio
async def test_savings_measurements_table_allows_a_negative_estimated_savings():
    # A consumption INCREASE after the intervention -- never clamped to zero (Assumption-backed).
    async with engine.begin() as conn:
        org_id, plan_id, baseline_id = await _org_plan_baseline(conn)
        row = (await conn.execute(text(
            "INSERT INTO savings_measurements (organization_id, action_plan_id, baseline_id, "
            "method, period_start, period_end, baseline_consumption, actual_consumption, "
            "estimated_savings) VALUES "
            "(:o, :p, :b, 'IPMVP_A', '2026-12-01', '2027-03-01', 1000.000, 1200.000, -200.000) "
            "RETURNING id, estimated_savings"),
            {"o": org_id, "p": plan_id, "b": baseline_id})).one()
        assert row.estimated_savings == -200
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_migration_savings_measurements.py -q`
Expected: FAIL with `UndefinedTable: relation "savings_measurements" does not exist`

**Step 3: Write minimal implementation**
```python
# backend/migrations/versions/0048_create_savings_measurements.py
"""create savings_measurements"""
from alembic import op
import sqlalchemy as sa

revision = "0048"
down_revision = "0047"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "savings_measurements",
        sa.Column("id", sa.dialects.postgresql.UUID(as_uuid=True), primary_key=True,
                   server_default=sa.text("gen_random_uuid()")),
        sa.Column("organization_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("action_plan_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("action_plans.id"), nullable=False),
        sa.Column("baseline_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("baselines.id"), nullable=False),
        sa.Column("method", sa.Text, nullable=False),
        sa.Column("period_start", sa.Date, nullable=False),
        sa.Column("period_end", sa.Date, nullable=False),
        sa.Column("baseline_consumption", sa.Numeric(14, 3), nullable=False),
        sa.Column("adjusted_baseline_consumption", sa.Numeric(14, 3), nullable=True),
        sa.Column("actual_consumption", sa.Numeric(14, 3), nullable=False),
        sa.Column("estimated_savings", sa.Numeric(14, 3), nullable=False),
        sa.Column("verified_savings", sa.Numeric(14, 3), nullable=True),
        sa.Column("savings_type", sa.Text, nullable=False, server_default="estimated"),
        sa.Column("adjustment_factors", sa.dialects.postgresql.JSONB, nullable=False,
                   server_default="{}"),
        sa.Column("evidence_file_ids",
                   sa.dialects.postgresql.ARRAY(sa.dialects.postgresql.UUID(as_uuid=True)),
                   nullable=False, server_default=sa.text("'{}'::uuid[]")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                   server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False,
                   server_default=sa.text("now()")),
        sa.CheckConstraint("method IN ('IPMVP_A','IPMVP_B','IPMVP_C','IPMVP_D')",
                            name="ck_savings_measurements_method"),
        sa.CheckConstraint("savings_type IN ('estimated','verified')",
                            name="ck_savings_measurements_savings_type"),
        sa.CheckConstraint("period_end > period_start",
                            name="ck_savings_measurements_period_range"),
        sa.CheckConstraint("baseline_consumption >= 0",
                            name="ck_savings_measurements_baseline_consumption_nonnegative"),
        sa.CheckConstraint("actual_consumption >= 0",
                            name="ck_savings_measurements_actual_consumption_nonnegative"),
    )


def downgrade() -> None:
    op.drop_table("savings_measurements")
```

**Step 4: Run to verify it passes**
Run:
```bash
cd backend
VOLTAI_DATABASE_URL=postgresql+asyncpg://voltai:voltai@localhost:5432/voltai alembic upgrade head
pytest tests/integration/test_migration_savings_measurements.py -q
```
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add savings_measurements migration with method/savings_type/period CHECK constraints"`

---

### Task 9: Migration `0049_rls_savings_measurements`

**Files:**
- Create: `backend/migrations/versions/0049_rls_savings_measurements.py`
- Test: `backend/tests/integration/test_rls_savings_measurements.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_rls_savings_measurements.py
import uuid
import pytest
from sqlalchemy import text
from app.db import tenant_scoped_session


@pytest.mark.asyncio
async def test_org_a_cannot_read_org_b_savings_measurement():
    suffix = uuid.uuid4()
    async for session in tenant_scoped_session(None):
        rows = (await session.execute(text(
            "INSERT INTO organizations (name) VALUES "
            f"('Measure Iso A {suffix}'), ('Measure Iso B {suffix}') RETURNING id, name"
        ))).all()
        await session.commit()
    by_name = {name: str(oid) for oid, name in rows}
    org_a_id = by_name[f"Measure Iso A {suffix}"]
    org_b_id = by_name[f"Measure Iso B {suffix}"]

    async for session in tenant_scoped_session(org_a_id):
        site_id = (await session.execute(text(
            "INSERT INTO sites (organization_id, name, area_m2) VALUES (:o, 'Iso Site', 100) "
            "RETURNING id"), {"o": org_a_id})).scalar()
        reco_id = (await session.execute(text(
            "INSERT INTO recommendations (organization_id, site_id, title, "
            "estimated_savings_amount, confidence, priority_score, status) "
            "VALUES (:o, :s, 'Teste', 100.00, 0.8, 40.000, 'approved') RETURNING id"),
            {"o": org_a_id, "s": site_id})).scalar()
        user_id = (await session.execute(text(
            f"INSERT INTO users (email) VALUES ('measure-iso-{suffix}@test.local') "
            "RETURNING id"))).scalar()
        plan_id = (await session.execute(text(
            "INSERT INTO action_plans (organization_id, recommendation_id, title, "
            "owner_user_id, due_date, status) VALUES "
            "(:o, :r, 'Plano', :u, '2027-01-01', 'completed') RETURNING id"),
            {"o": org_a_id, "r": reco_id, "u": user_id})).scalar()
        baseline_id = (await session.execute(text(
            "INSERT INTO baselines (organization_id, site_id, action_plan_id, "
            "period_start, period_end, baseline_consumption) VALUES "
            "(:o, :s, :p, '2026-09-01', '2026-12-01', 3000.000) RETURNING id"),
            {"o": org_a_id, "s": site_id, "p": plan_id})).scalar()
        measurement_id = (await session.execute(text(
            "INSERT INTO savings_measurements (organization_id, action_plan_id, baseline_id, "
            "method, period_start, period_end, baseline_consumption, actual_consumption, "
            "estimated_savings) VALUES "
            "(:o, :p, :b, 'IPMVP_A', '2026-12-01', '2027-03-01', 3000.000, 2400.000, 600.000) "
            "RETURNING id"),
            {"o": org_a_id, "p": plan_id, "b": baseline_id})).scalar()
        await session.commit()

    async for session in tenant_scoped_session(org_b_id):
        result = await session.execute(
            text("SELECT id FROM savings_measurements WHERE id = :m"), {"m": measurement_id})
        assert result.first() is None
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_rls_savings_measurements.py -q`
Expected: FAIL — row is visible cross-org without RLS.

**Step 3: Write minimal implementation**
```python
# backend/migrations/versions/0049_rls_savings_measurements.py
"""enable row-level security on savings_measurements"""
from alembic import op

revision = "0049"
down_revision = "0048"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE savings_measurements ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE savings_measurements FORCE ROW LEVEL SECURITY")
    op.execute("""
        CREATE POLICY savings_measurements_isolation ON savings_measurements
        USING (organization_id = NULLIF(current_setting('app.current_org', true), '')::uuid)
    """)


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS savings_measurements_isolation ON savings_measurements")
    op.execute("ALTER TABLE savings_measurements DISABLE ROW LEVEL SECURITY")
```

**Step 4: Run to verify it passes**
Run:
```bash
cd backend
VOLTAI_DATABASE_URL=postgresql+asyncpg://voltai:voltai@localhost:5432/voltai alembic upgrade head
pytest tests/integration/test_rls_savings_measurements.py -q
```
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: enable RLS isolation policy on savings_measurements"`

---

# Part B — Pure analytics: baseline, adjustment factors, savings arithmetic (DB-free)

### Task 10: `baseline_calculation.py` — `compute_baseline_consumption`

**Files:**
- Create: `backend/app/analytics/baseline_calculation.py`
- Test: `backend/tests/test_analytics_baseline_calculation.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_analytics_baseline_calculation.py
from decimal import Decimal
import pytest
from app.analytics.baseline_calculation import (
    compute_baseline_consumption, validate_baseline_method, VALID_BASELINE_METHODS,
)


def test_compute_baseline_consumption_sums_audited_monthly_values():
    # 1000 + 1100 + 900 = 3000 -- the worked example reused throughout this plan's later tasks.
    result = compute_baseline_consumption(
        [Decimal("1000.000"), Decimal("1100.000"), Decimal("900.000")])
    assert result == Decimal("3000.000")


def test_compute_baseline_consumption_is_none_when_there_is_no_audited_history():
    # No opinion, not a guessed zero -- mirrors every prior phase's "null, not a guessed number".
    assert compute_baseline_consumption([]) is None


def test_compute_baseline_consumption_rejects_a_negative_value():
    with pytest.raises(ValueError):
        compute_baseline_consumption([Decimal("1000.000"), Decimal("-5.000")])


def test_validate_baseline_method_accepts_each_recognized_value():
    for method in VALID_BASELINE_METHODS:
        assert validate_baseline_method(method) == method


def test_validate_baseline_method_rejects_an_unknown_value():
    with pytest.raises(ValueError):
        validate_baseline_method("IPMVP_Z")
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/test_analytics_baseline_calculation.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.analytics.baseline_calculation'`

**Step 3: Write minimal implementation**
```python
# backend/app/analytics/baseline_calculation.py
from decimal import Decimal

# M6-1: the IPMVP_A ("whole-facility," historical) baseline is the sum of audited monthly
# consumption over the baseline window -- deterministic, no ML, per architecture.md section 7's
# own "motor" contract. V1 implements only IPMVP_A (this plan's Assumption 11); the other three
# enum values exist purely for forward schema compatibility.

BASELINE_METHODOLOGY_VERSION = "baseline_calculation.v1"
DEFAULT_BASELINE_METHOD = "IPMVP_A"
VALID_BASELINE_METHODS = ("IPMVP_A", "IPMVP_B", "IPMVP_C", "IPMVP_D")

# The baseline window is always exactly this many calendar months immediately before the action
# plan's creation timestamp (Assumption 7) -- a documented, revisable, "round, memorable" window,
# deliberately matching ADR-0016's own 3-month comparison window, not a statistically fitted one.
BASELINE_WINDOW_MONTHS = 3


def compute_baseline_consumption(monthly_consumptions: list[Decimal]) -> Decimal | None:
    """Sums the audited per-bill consumption values the caller already fetched for the baseline
    window. Returns None -- never a guessed 0.000 -- when the site has no audited bills at all in
    that window (a brand-new site, or one whose bills are still `imported`/`under_review`)."""
    if not monthly_consumptions:
        return None
    if any(v < 0 for v in monthly_consumptions):
        raise ValueError("audited consumption values must not be negative")
    return sum(monthly_consumptions, Decimal("0"))


def validate_baseline_method(method: str) -> str:
    """V1 only ever calls this with DEFAULT_BASELINE_METHOD (Assumption 11), but the check still
    exists so a future caller can never silently persist an unrecognized value that would fail
    only much later, at the database's own CHECK constraint, with a less specific error."""
    if method not in VALID_BASELINE_METHODS:
        raise ValueError(f"unknown baseline method: {method!r}")
    return method
```

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/test_analytics_baseline_calculation.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add deterministic baseline consumption calculation"`

---

### Task 11: `adjustment_factors.py` — `apply_adjustment_factors`

**Files:**
- Create: `backend/app/analytics/adjustment_factors.py`
- Test: `backend/tests/test_analytics_adjustment_factors.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_analytics_adjustment_factors.py
from decimal import Decimal
import pytest
from app.analytics.adjustment_factors import (
    apply_adjustment_factors, ADJUSTED_LABEL, NOT_ADJUSTED_LABEL,
)


def test_apply_adjustment_factors_is_not_adjusted_when_absent():
    result = apply_adjustment_factors(Decimal("3000.000"), None)
    assert result.adjusted_baseline_consumption is None
    assert result.label == NOT_ADJUSTED_LABEL


def test_apply_adjustment_factors_is_not_adjusted_when_an_empty_dict():
    result = apply_adjustment_factors(Decimal("3000.000"), {})
    assert result.adjusted_baseline_consumption is None
    assert result.label == NOT_ADJUSTED_LABEL


def test_apply_adjustment_factors_applies_a_single_positive_factor():
    result = apply_adjustment_factors(Decimal("3000.000"), {
        "source": "INMET normal climatológica 1991-2020, ajuste aplicado manualmente pelo gestor",
        "factors": {"clima_pct": "5.00"},
    })
    # 3000 * (1 + 5/100) = 3150.000
    assert result.adjusted_baseline_consumption == Decimal("3150.000")
    assert result.label == ADJUSTED_LABEL


def test_apply_adjustment_factors_sums_multiple_factors_including_a_negative_one():
    result = apply_adjustment_factors(Decimal("3000.000"), {
        "source": "Ajuste de clima e produção documentado pelo auditor",
        "factors": {"clima_pct": "-3.00", "producao_pct": "2.00"},
    })
    # total = -1.00; 3000 * 0.99 = 2970.000
    assert result.adjusted_baseline_consumption == Decimal("2970.000")
    assert result.label == ADJUSTED_LABEL


def test_apply_adjustment_factors_rejects_factors_without_a_documented_source():
    with pytest.raises(ValueError, match="source"):
        apply_adjustment_factors(Decimal("3000.000"), {"factors": {"clima_pct": "5.00"}})


def test_apply_adjustment_factors_rejects_a_blank_source():
    with pytest.raises(ValueError, match="source"):
        apply_adjustment_factors(Decimal("3000.000"), {"source": "   ", "factors": {"clima_pct": "5.00"}})


def test_apply_adjustment_factors_rejects_an_unknown_factor_key():
    with pytest.raises(ValueError, match="unknown"):
        apply_adjustment_factors(Decimal("3000.000"), {
            "source": "Teste", "factors": {"umidade_pct": "5.00"},
        })


def test_apply_adjustment_factors_rejects_a_source_with_no_factors():
    with pytest.raises(ValueError, match="factors"):
        apply_adjustment_factors(Decimal("3000.000"), {"source": "Teste", "factors": {}})
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/test_analytics_adjustment_factors.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.analytics.adjustment_factors'`

**Step 3: Write minimal implementation**
```python
# backend/app/analytics/adjustment_factors.py
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP

# M6-2: adjustment is OPTIONAL and EXPLICIT (ADR-0018). Absence is labeled literally "não
# ajustado" -- NEVER assumed neutral by copying baseline_consumption over unchanged, which would
# silently imply "0% adjustment" without anyone having actually decided that. V1 has no external
# climate-data source (architecture.md section 11 item 3) -- every factor here is a manual,
# per-measurement input with a mandatory documented free-text source.

NOT_ADJUSTED_LABEL = "não ajustado"
ADJUSTED_LABEL = "ajustado"

# The only recognized adjustment dimensions for V1 (clima/produção/ocupação, per M6-2's own
# wording), each a signed percentage-point value. Any other key is rejected rather than silently
# ignored -- a typo'd key must never be allowed to look like it was applied when it was not.
RECOGNIZED_FACTOR_KEYS = ("clima_pct", "producao_pct", "ocupacao_pct")


@dataclass
class AdjustmentResult:
    adjusted_baseline_consumption: Decimal | None  # None means "não ajustado" -- never 0% implied
    label: str


def apply_adjustment_factors(
    baseline_consumption: Decimal, adjustment_factors: dict | None,
) -> AdjustmentResult:
    """`adjustment_factors` is the raw jsonb this phase stores on `savings_measurements`, shaped
    `{"source": "<free text>", "factors": {"clima_pct": "...", ...}}`. `None` or `{}` (no factors
    key, or an empty factors dict) means the caller did not provide an adjustment at all -- the
    only two shapes this function treats as "não ajustado." Any other shape must be a *complete*,
    valid adjustment (documented source + at least one recognized factor) or this raises
    ValueError; there is no partial/best-effort adjustment."""
    if not adjustment_factors or not adjustment_factors.get("factors"):
        return AdjustmentResult(adjusted_baseline_consumption=None, label=NOT_ADJUSTED_LABEL)

    source = adjustment_factors.get("source", "")
    if not isinstance(source, str) or not source.strip():
        raise ValueError(
            "adjustment_factors.source must be a non-blank documented free-text source "
            "when any factor is provided (M6-2: fonte documentada)")

    factors = adjustment_factors["factors"]
    if not factors:
        raise ValueError("adjustment_factors.factors must have at least one factor when provided")
    unknown = set(factors) - set(RECOGNIZED_FACTOR_KEYS)
    if unknown:
        raise ValueError(f"unknown adjustment factor key(s): {sorted(unknown)}")

    total_pct = sum(Decimal(str(v)) for v in factors.values())
    adjusted = (baseline_consumption * (1 + total_pct / Decimal("100"))).quantize(
        Decimal("0.001"), rounding=ROUND_HALF_UP)
    return AdjustmentResult(adjusted_baseline_consumption=adjusted, label=ADJUSTED_LABEL)
```

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/test_analytics_adjustment_factors.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add optional, explicit M&V adjustment-factors calculation"`

---

### Task 12: ADR-0018 — Climate/production/occupancy adjustment scope boundary

**Files:**
- Create: `docs/decisions/ADR-0018-mv-adjustment-scope-boundary.md`

**Step 1-4:** N/A (documentation task).

**Step 5: Write the ADR**
```markdown
# ADR-0018: M6-2's climate/production/occupancy adjustment is manual, optional, and never silently neutral

**Status:** Accepted
**Context:** `architecture.md` section 11 item 3 flags an open ambiguity: "a seção de Measurement
and Verification pede ajuste por clima -- isso requer uma fonte de dados climáticos externa (não
listada nas integrações). Precisa de decisão: qual fonte, e se faz parte da V1 ou de uma fase
posterior." M6-2's own acceptance criterion is explicit about the failure mode to avoid: "ajuste é
opcional por `action_plan`; quando ausente, sistema rotula o resultado como 'não ajustado' em vez
de assumir ajuste neutro silenciosamente."
**Decision:** V1 ships with **no external climate-data integration of any kind.** Adjustment is a
manual, optional, per-`savings_measurements` input: `adjustment_factors` jsonb, shaped
`{"source": "<free text>", "factors": {"clima_pct": "...", "producao_pct": "...",
"ocupacao_pct": "..."}}`. `app/analytics/adjustment_factors.py::apply_adjustment_factors` treats
`None`/`{}` (no `factors` key, or an empty one) as "não ajustado" -- `adjusted_baseline_
consumption` stays `null`, **never** copied from `baseline_consumption`, which would silently
imply a 0% adjustment nobody actually decided on. When factors ARE provided, a non-blank `source`
is mandatory (M6-2's "fonte documentada em texto livre") and any key outside the three recognized
dimensions is rejected outright, never silently ignored. The documented source lives *inside*
`adjustment_factors` jsonb rather than as a new dedicated column, because `data-model.md`'s own
`savings_measurements` column list has exactly one adjustment-related column -- mirroring Fase 8's
own "no invented columns beyond the letter of the schema" discipline.
**Why not even a stub climate API call:** there is no climate-data provider configured in this
codebase at all (confirmed: a live grep of `backend/app` for `inmet`/`noaa`/`weather` returns zero
hits), so a "stub" call would either silently no-op (dishonest -- it would look implemented) or
require picking a provider/credential now, which is the client's decision to make, not an
engineering decision this plan should make unilaterally. This resolves architecture.md's open
question for V1: no external source, manual input only.
**Consequences:** a `savings_measurements` row's adjustment is only as good as the human-entered
`source`/`factors` behind it -- there is no automated cross-check against a real weather/production
record in V1. Tela 19 (Task 30) always renders the literal label (`"ajustado"`/`"não ajustado"`),
never a bare number with the adjustment state implied by formatting alone.
**Revisit when:** the client picks and contracts a climate-data provider, at which point this ADR
should be superseded by a new one that defines how an automatically-fetched factor coexists with
(or replaces) this manual path -- never silently, and never without its own documented source
trail (a provider name and a fetch timestamp are themselves a "source," just an automated one).
```

**Step 6: Commit**
`git commit -m "docs: add ADR-0018 for the M&V adjustment scope boundary"`

---

### Task 13: `savings_calculation.py` — `compute_savings` and `is_eligible_for_verification`

**Files:**
- Create: `backend/app/analytics/savings_calculation.py`
- Test: `backend/tests/test_analytics_savings_calculation.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_analytics_savings_calculation.py
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from app.analytics.savings_calculation import (
    compute_savings, is_eligible_for_verification, VERIFICATION_ELIGIBILITY_DAYS,
)


def test_compute_savings_is_positive_for_a_consumption_reduction():
    # reference (adjusted or plain baseline) 3000, actual 2400 -> 600 kWh saved.
    assert compute_savings(Decimal("3000.000"), Decimal("2400.000")) == Decimal("600.000")


def test_compute_savings_is_negative_for_a_consumption_increase():
    # Never clamped to zero -- a real increase is reported as a real negative number.
    assert compute_savings(Decimal("1000.000"), Decimal("1200.000")) == Decimal("-200.000")


def test_compute_savings_is_zero_when_unchanged():
    assert compute_savings(Decimal("1000.000"), Decimal("1000.000")) == Decimal("0.000")


def test_is_eligible_for_verification_true_once_the_threshold_has_passed():
    now = datetime(2027, 1, 1, tzinfo=timezone.utc)
    completed_at = now - timedelta(days=VERIFICATION_ELIGIBILITY_DAYS + 1)
    assert is_eligible_for_verification(completed_at, now) is True


def test_is_eligible_for_verification_true_exactly_at_the_threshold():
    now = datetime(2027, 1, 1, tzinfo=timezone.utc)
    completed_at = now - timedelta(days=VERIFICATION_ELIGIBILITY_DAYS)
    assert is_eligible_for_verification(completed_at, now) is True


def test_is_eligible_for_verification_false_before_the_threshold():
    now = datetime(2027, 1, 1, tzinfo=timezone.utc)
    completed_at = now - timedelta(days=VERIFICATION_ELIGIBILITY_DAYS - 1)
    assert is_eligible_for_verification(completed_at, now) is False
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/test_analytics_savings_calculation.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.analytics.savings_calculation'`

**Step 3: Write minimal implementation**
```python
# backend/app/analytics/savings_calculation.py
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP

SAVINGS_METHODOLOGY_VERSION = "savings_calculation.v1"

# M6-3/ADR-0019: how long after an action_plan's completed_at before its estimated
# savings_measurements row becomes eligible for the verification job to recompute it as
# "verified." A documented, revisable, round number (same ADR-0010/ADR-0016 philosophy), chosen
# to match the measurement window's own 3-calendar-month length (Assumption 9) -- "about 3
# months" of post-intervention billing should, by then, actually exist.
VERIFICATION_ELIGIBILITY_DAYS = 90


def compute_savings(reference_consumption: Decimal, actual_consumption: Decimal) -> Decimal:
    """estimated_savings/verified_savings = reference (baseline, or adjusted baseline when M6-2's
    adjustment was provided) minus actual. Can be negative -- a real consumption increase is
    reported as a real negative number, never clamped to zero (the same "report what happened,
    don't flatter it" discipline every other motor in this codebase already follows)."""
    return (reference_consumption - actual_consumption).quantize(
        Decimal("0.001"), rounding=ROUND_HALF_UP)


def is_eligible_for_verification(completed_at: datetime, now: datetime) -> bool:
    """Pure comparison only -- the caller (the verification job, Task 15) is responsible for the
    DB query that decides WHICH savings_measurements rows this is even checked against (those
    still `savings_type == "estimated"`). `completed_at`/`now` must both be timezone-aware
    (action_plans.completed_at is stored tz-aware; naive/aware comparisons raise TypeError, which
    is the correct failure mode here -- never silently assume a timezone)."""
    return (now - completed_at).days >= VERIFICATION_ELIGIBILITY_DAYS
```

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/test_analytics_savings_calculation.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add estimated/verified savings calculation and verification eligibility check"`

---

### Task 14: ADR-0019 — Estimated→verified transition rule and verification job execution model

**Files:**
- Create: `docs/decisions/ADR-0019-estimated-to-verified-transition.md`

**Step 1-4:** N/A (documentation task).

**Step 5: Write the ADR**
```markdown
# ADR-0019: M6-3's estimated→verified transition, its "sufficient time" rule, and the verification job's execution model

**Status:** Accepted
**Context:** M5-3's own acceptance criterion (Fase 8) names this exact gap: "comparação só é
exibida como 'verificada' após processo do Módulo 6." ADR-0016 (Fase 8) closed its own scope by
promising to revisit: "no código de uma fase futura [não deve] relabel *this* phase's own computed
value 'verificado' without having actually run the M&V process on it." Fase 8's own live label
constant is `ESTIMATED_NOT_VERIFIED_LABEL = "estimado, não confirmado"` (a deliberate deviation
from that plan's first-drafted text, documented in ADR-0016 itself, because "não verificado" still
textually contains "verificad"). M6-3 asks for: "cálculo de economia estimada (imediato,
determinístico a partir da baseline) vs. verificada (após período de comparação pós-intervenção,
com ajustes quando aplicável)."
**Decision:**
1. A `savings_measurements` row is created once, by `POST /action-plans/{id}/savings-measurements`
   (Task 22), the moment a `completed` action plan has at least one audited bill in its fixed
   3-calendar-month post-intervention window (Assumption 8/9) -- `savings_type = "estimated"`,
   `verified_savings = null`. This is the "imediato, determinístico" half: no waiting for the full
   window to mature, just real (if possibly incomplete) post-intervention data.
2. The SAME row is later updated **in place** -- never duplicated into a second row -- by
   `app/jobs/savings_verification.py::verify_eligible_savings_measurements_for_organization`
   (Task 15), which re-sums the row's own already-fixed `[period_start, period_end)` window (now
   presumably fully billed) and sets `actual_consumption`, `verified_savings`, and
   `savings_type = "verified"`. `data-model.md`'s own column list -- one `estimated_savings`
   column and one `verified_savings` column, both on a single row -- is itself the evidence this
   is meant to be one row's lifecycle, not two parallel measurements.
3. "Sufficient time" (M6-3's own wording) is `app/analytics/savings_calculation.py::
   VERIFICATION_ELIGIBILITY_DAYS = 90`, measured from `action_plans.completed_at` to "now" --
   deliberately chosen to match the measurement window's own 3-month length, so that by the time a
   row is checked for eligibility its fixed window has, in the ordinary case, already fully
   elapsed. A documented, revisable round number (ADR-0010/ADR-0016 philosophy), not a
   statistically fitted one.
4. The verification job is a synchronous function invoked by a thin CLI wrapper
   (`scripts/run_savings_verification_check.py`), **never an HTTP route, never an RQ task** --
   mirroring ADR-0007/Fase 6/7/8's execution-model reasoning exactly: no tela asks for "verificar
   agora," and `rq` is still unwired in this codebase (confirmed live, the same check every prior
   phase has made). Idempotent by construction, the same mechanism Fase 8's overdue job already
   established: the job's own query is `savings_type = 'estimated' AND action_plans.completed_at
   <= now - 90 days`; the instant a row's `savings_type` flips to `'verified'` inside a run, it no
   longer matches that same query on a later run -- no separate existence check needed.
5. Tela 19 (Task 30) renders `estimated_savings` and `verified_savings` as two always-separately-
   labeled figures, **never summed into one aggregate number** (M6-3's own acceptance criterion).
   A measurement still `savings_type == "estimated"` is labeled with Fase 8's own live string,
   `"estimado, não confirmado"` (reused verbatim, per this plan's Assumption 1) -- this phase never
   introduces a *second*, different "not yet confirmed" phrase. The literal word "verificado" (or
   "verificada") appears in this codebase, for the first time ever, only once a row has actually
   gone through this job and reads `savings_type == "verified"`.
**Why one evolving row, not two:** a second, append-only "verified measurement" row (mirroring
`baselines`' own append-only design) was considered and rejected -- `data-model.md`'s schema was
already fixed with one `verified_savings` column coexisting with `estimated_savings` on the same
row, and `savings_measurements` has no versioning requirement analogous to M6-1's explicit "baseline
nunca sobrescrita" rule; M6-3 only requires that the two *numbers* never be confused with each
other, which labeling (not a second row) already guarantees.
**Consequences:** a `savings_measurements` row's `period_start`/`period_end` are permanent once set
(Assumption 9) -- if an org wants a *different* measurement window for the same action plan, that
requires a new `action_plans` row (via cancel-and-replan, Fase 8) with its own fresh baseline and
measurement, not a mutation of the existing window. A plan whose post-intervention consumption
never gets audited (bills stuck in `imported`/`under_review` past the 90-day mark) simply never
becomes eligible — it stays `"estimated"` indefinitely, which is the correct, honest outcome (no
fabricated verification).
**Revisit when:** real customer M&V cycles show 90 days/3 months is too short or too long for this
customer base's typical billing cadence, or a genuine need emerges for a *second* measurement
window on the same plan (at which point a dedicated new-row-per-attempt design, closer to
`baselines`' own append-only shape, should be reconsidered instead of further overloading one row).
```

**Step 6: Commit**
`git commit -m "docs: add ADR-0019 for the estimated-to-verified transition and verification job"`

---

# Part C — Job, CLI wrapper, backend routes

### Task 15: `app/jobs/savings_verification.py` — audited-bill helper + the verification job

**Files:**
- Create: `backend/app/jobs/savings_verification.py`
- Test: `backend/tests/integration/test_run_savings_verification_job.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_run_savings_verification_job.py
import uuid
from datetime import date, datetime, timedelta, timezone
import pytest
from sqlalchemy import text
from app.db import tenant_scoped_session
from app.jobs.savings_verification import verify_eligible_savings_measurements_for_organization


async def _setup_estimated_measurement(org_id: str, completed_days_ago: int) -> tuple[str, str]:
    """Builds one completed action_plan with a baseline and an `estimated` savings_measurement
    whose fixed [period_start, period_end) window already has 2400.000 kWh of audited bills --
    mirroring this plan's own worked example (baseline 3000.000, actual 2400.000, savings
    600.000)."""
    now = datetime.now(timezone.utc)
    completed_at = now - timedelta(days=completed_days_ago)
    period_start = completed_at.date().replace(day=1)
    period_end = period_start + timedelta(days=90)  # test-local approximation of +3 months

    async for session in tenant_scoped_session(org_id):
        site_id = (await session.execute(text(
            "INSERT INTO sites (organization_id, name, area_m2) VALUES "
            "(:o, 'Verify Site', 100) RETURNING id"), {"o": org_id})).scalar()
        reco_id = (await session.execute(text(
            "INSERT INTO recommendations (organization_id, site_id, title, "
            "estimated_savings_amount, confidence, priority_score, status) VALUES "
            "(:o, :s, 'Teste', 100.00, 0.8, 40.000, 'approved') RETURNING id"),
            {"o": org_id, "s": site_id})).scalar()
        user_id = (await session.execute(text(
            f"INSERT INTO users (email) VALUES ('verify-{uuid.uuid4()}@test.local') "
            "RETURNING id"))).scalar()
        plan_id = (await session.execute(text(
            "INSERT INTO action_plans (organization_id, recommendation_id, title, "
            "owner_user_id, due_date, status, started_at, completed_at) VALUES "
            "(:o, :r, 'Plano', :u, '2027-01-01', 'completed', :c, :c) RETURNING id"),
            {"o": org_id, "r": reco_id, "u": user_id, "c": completed_at})).scalar()
        baseline_id = (await session.execute(text(
            "INSERT INTO baselines (organization_id, site_id, action_plan_id, "
            "period_start, period_end, baseline_consumption) VALUES "
            "(:o, :s, :p, '2026-01-01', '2026-04-01', 3000.000) RETURNING id"),
            {"o": org_id, "s": site_id, "p": plan_id})).scalar()
        data_source_id = (await session.execute(text(
            "INSERT INTO data_sources (organization_id, type, name) VALUES "
            "(:o, 'spreadsheet', 'verify-test') RETURNING id"), {"o": org_id})).scalar()
        batch_id = (await session.execute(text(
            "INSERT INTO ingestion_batches (organization_id, data_source_id, status) "
            "VALUES (:o, :d, 'succeeded') RETURNING id"),
            {"o": org_id, "d": data_source_id})).scalar()
        file_id = (await session.execute(text(
            "INSERT INTO files (organization_id, bucket_key, original_filename, mime_type, "
            "size_bytes, purpose) VALUES (:o, 'k', 'f.csv', 'text/csv', 10, 'bill_source') "
            "RETURNING id"), {"o": org_id})).scalar()
        utility_account_id = (await session.execute(text(
            "INSERT INTO utility_accounts (organization_id, site_id, utility_provider_name, "
            "account_number) VALUES (:o, :s, 'Concessionaria', '123') RETURNING id"),
            {"o": org_id, "s": site_id})).scalar()
        await session.execute(text(
            "INSERT INTO energy_bills (organization_id, utility_account_id, ingestion_batch_id, "
            "reference_month, issue_date, total_amount, total_consumption, unit, "
            "source_file_id, status) VALUES "
            "(:o, :u, :b, :m, :m, 400.00, 2400.000, 'kWh', :f, 'audited')"),
            {"o": org_id, "u": utility_account_id, "b": batch_id, "m": period_start, "f": file_id})
        measurement_id = (await session.execute(text(
            "INSERT INTO savings_measurements (organization_id, action_plan_id, baseline_id, "
            "method, period_start, period_end, baseline_consumption, actual_consumption, "
            "estimated_savings) VALUES "
            "(:o, :p, :b, 'IPMVP_A', :ps, :pe, 3000.000, 2400.000, 600.000) RETURNING id"),
            {"o": org_id, "p": plan_id, "b": baseline_id, "ps": period_start, "pe": period_end}
        )).scalar()
        await session.commit()
    return str(plan_id), str(measurement_id)


@pytest.mark.asyncio
async def test_job_verifies_an_eligible_measurement_in_place():
    org_id = None
    async for session in tenant_scoped_session(None):
        org_id = str((await session.execute(text(
            f"INSERT INTO organizations (name) VALUES ('Verify Job Org {uuid.uuid4()}') "
            "RETURNING id"))).scalar())
        await session.commit()
    _, measurement_id = await _setup_estimated_measurement(org_id, completed_days_ago=95)

    verified = await verify_eligible_savings_measurements_for_organization(org_id)
    assert verified == 1

    async for session in tenant_scoped_session(org_id):
        row = (await session.execute(text(
            "SELECT savings_type, verified_savings, actual_consumption FROM "
            "savings_measurements WHERE id = :m"), {"m": measurement_id})).one()
    assert row.savings_type == "verified"
    assert row.verified_savings == 600  # same window, same bills -> same savings number
    assert row.actual_consumption == 2400


@pytest.mark.asyncio
async def test_job_skips_a_measurement_not_yet_eligible():
    org_id = None
    async for session in tenant_scoped_session(None):
        org_id = str((await session.execute(text(
            f"INSERT INTO organizations (name) VALUES ('Verify Job NotYet Org {uuid.uuid4()}') "
            "RETURNING id"))).scalar())
        await session.commit()
    _, measurement_id = await _setup_estimated_measurement(org_id, completed_days_ago=10)

    verified = await verify_eligible_savings_measurements_for_organization(org_id)
    assert verified == 0

    async for session in tenant_scoped_session(org_id):
        row = (await session.execute(text(
            "SELECT savings_type FROM savings_measurements WHERE id = :m"),
            {"m": measurement_id})).one()
    assert row.savings_type == "estimated"


@pytest.mark.asyncio
async def test_job_is_idempotent_and_never_reverifies_an_already_verified_row():
    org_id = None
    async for session in tenant_scoped_session(None):
        org_id = str((await session.execute(text(
            f"INSERT INTO organizations (name) VALUES ('Verify Job Idem Org {uuid.uuid4()}') "
            "RETURNING id"))).scalar())
        await session.commit()
    await _setup_estimated_measurement(org_id, completed_days_ago=95)

    first_run = await verify_eligible_savings_measurements_for_organization(org_id)
    second_run = await verify_eligible_savings_measurements_for_organization(org_id)
    assert first_run == 1
    assert second_run == 0  # already 'verified': no longer matches the job's own WHERE clause
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_run_savings_verification_job.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.jobs.savings_verification'`

**Step 3: Write minimal implementation**
```python
# backend/app/jobs/savings_verification.py
from datetime import datetime, timezone
from decimal import Decimal
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.analytics.savings_calculation import compute_savings, is_eligible_for_verification
from app.db import tenant_scoped_session
from app.models.action_plan import ActionPlan
from app.models.energy_bill import EnergyBill
from app.models.savings_measurement import SavingsMeasurement
from app.models.utility_account import UtilityAccount


async def fetch_audited_bill_consumptions(
    db: AsyncSession, organization_id, site_id, start, end,
) -> list[Decimal]:
    """Public (no leading underscore): reused directly by `routes_action_plans.py`'s auto-
    baseline hook (Task 17) and `routes_measurements.py` (Tasks 18, 22) for exactly the same
    audited-only discipline `routes_dashboard.py`/Fase 7's `audited_monthly_history` and Fase 8's
    `routes_action_plans.py::_audited_consumption_sum` already established -- the raw per-bill
    values are returned (not pre-summed in SQL) so the pure `compute_baseline_consumption`/
    `compute_savings` functions do the actual arithmetic, kept independently testable."""
    rows = (await db.execute(
        select(EnergyBill.total_consumption)
        .join(UtilityAccount, UtilityAccount.id == EnergyBill.utility_account_id)
        .where(
            UtilityAccount.site_id == site_id, EnergyBill.organization_id == organization_id,
            EnergyBill.status == "audited",
            EnergyBill.reference_month >= start, EnergyBill.reference_month < end,
        )
    )).scalars().all()
    return [Decimal(v) for v in rows]


async def verify_eligible_savings_measurements_for_organization(organization_id: str) -> int:
    """M6-3/ADR-0019: for every `savings_measurements` row still `savings_type == "estimated"`
    whose action plan has been `completed` for at least `VERIFICATION_ELIGIBILITY_DAYS`, re-sums
    the row's own already-fixed `[period_start, period_end)` window from audited `energy_bills`
    and updates the row IN PLACE to `savings_type == "verified"`. Idempotent by construction
    (mirrors Fase 8's overdue-job precedent): once a row's `savings_type` flips inside this run,
    it no longer matches this function's own query on a later run. Returns the number of rows
    verified in this run."""
    now = datetime.now(timezone.utc)
    verified = 0
    async for session in tenant_scoped_session(organization_id):
        rows = (await session.execute(
            select(SavingsMeasurement, ActionPlan)
            .join(ActionPlan, ActionPlan.id == SavingsMeasurement.action_plan_id)
            .where(
                SavingsMeasurement.organization_id == organization_id,
                SavingsMeasurement.savings_type == "estimated",
                ActionPlan.completed_at.is_not(None),
            )
        )).all()
        for measurement, plan in rows:
            if not is_eligible_for_verification(plan.completed_at, now):
                continue
            site_id = (await session.execute(
                select(ActionPlan.recommendation_id).where(ActionPlan.id == plan.id)
            ))  # recommendation_id is used only to reach site_id below
            from app.models.recommendation import Recommendation
            recommendation = (await session.execute(
                select(Recommendation).where(Recommendation.id == plan.recommendation_id)
            )).scalar_one()

            bill_values = await fetch_audited_bill_consumptions(
                session, organization_id, recommendation.site_id,
                measurement.period_start, measurement.period_end)
            actual_consumption = sum(bill_values, Decimal("0"))
            reference = (
                measurement.adjusted_baseline_consumption
                if measurement.adjusted_baseline_consumption is not None
                else measurement.baseline_consumption
            )
            measurement.actual_consumption = actual_consumption
            measurement.verified_savings = compute_savings(reference, actual_consumption)
            measurement.savings_type = "verified"
            verified += 1
        await session.commit()
    return verified
```
Note: the unused `site_id` query above is dead code left in by a first draft -- remove it before
committing; the only query actually needed is the `Recommendation` lookup that follows it. Clean
implementation:
```python
# backend/app/jobs/savings_verification.py (replace the per-row loop body with this clean version)
from app.models.recommendation import Recommendation  # move this import to the top of the file

        for measurement, plan in rows:
            if not is_eligible_for_verification(plan.completed_at, now):
                continue
            recommendation = (await session.execute(
                select(Recommendation).where(Recommendation.id == plan.recommendation_id)
            )).scalar_one()

            bill_values = await fetch_audited_bill_consumptions(
                session, organization_id, recommendation.site_id,
                measurement.period_start, measurement.period_end)
            actual_consumption = sum(bill_values, Decimal("0"))
            reference = (
                measurement.adjusted_baseline_consumption
                if measurement.adjusted_baseline_consumption is not None
                else measurement.baseline_consumption
            )
            measurement.actual_consumption = actual_consumption
            measurement.verified_savings = compute_savings(reference, actual_consumption)
            measurement.savings_type = "verified"
            verified += 1
```

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/integration/test_run_savings_verification_job.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add verify_eligible_savings_measurements_for_organization job function"`

---

### Task 16: `scripts/run_savings_verification_check.py` CLI wrapper

**Files:**
- Create: `backend/scripts/run_savings_verification_check.py`

**Step 1-4:** No new logic to unit-test here — `verify_eligible_savings_measurements_for_organization`
(Task 15) already has full integration-test coverage; this is a thin CLI wrapper with zero
branching of its own, exactly mirroring `scripts/run_action_plan_overdue_check.py`'s relationship
to its job function.

**Step 5: Write the script**
```python
# backend/scripts/run_savings_verification_check.py
import argparse
import asyncio
from sqlalchemy import select
from app.db import AsyncSessionLocal
from app.jobs.savings_verification import verify_eligible_savings_measurements_for_organization
from app.models.organization import Organization


async def main(organization_id: str | None) -> None:
    if organization_id is not None:
        org_ids = [organization_id]
    else:
        async with AsyncSessionLocal() as session:
            org_ids = [str(o.id) for o in (await session.execute(select(Organization))).scalars().all()]

    total = 0
    for org_id in org_ids:
        total += await verify_eligible_savings_measurements_for_organization(org_id)
    print(f"Verification check complete: {total} savings measurement(s) verified across "
          f"{len(org_ids)} organization(s).")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run the M6-3 savings verification check.")
    parser.add_argument("--organization-id", default=None,
                         help="Run for a single organization; omit to run for every organization.")
    args = parser.parse_args()
    asyncio.run(main(args.organization_id))
```

**Manual verification:**
```bash
cd backend
VOLTAI_DATABASE_URL=postgresql+asyncpg://voltai:voltai@localhost:5432/voltai python scripts/seed.py
VOLTAI_DATABASE_URL=postgresql+asyncpg://voltai:voltai@localhost:5432/voltai python scripts/run_savings_verification_check.py
```
Expected: prints `Verification check complete: 0 savings measurement(s) verified across 1
organization(s).` for a freshly seeded demo org with no action plans yet — zero verified, no crash.

**Step 6: Commit**
`git commit -m "feat: add scripts/run_savings_verification_check.py CLI wrapper"`

---

### Task 17: Extend `create_action_plan` with a best-effort auto-baseline (Jornada 4 step 2)

**Files:**
- Modify: `backend/app/api/routes_action_plans.py`
- Test: `backend/tests/integration/test_action_plans_create_route.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_action_plans_create_route.py (append)
from datetime import date, timedelta
from sqlalchemy import text
from app.db import tenant_scoped_session


async def _insert_audited_bills_for_site(org_id: str, site_id: str, months_and_kwh: list) -> None:
    async for session in tenant_scoped_session(org_id):
        data_source_id = (await session.execute(text(
            "INSERT INTO data_sources (organization_id, type, name) VALUES "
            "(:o, 'spreadsheet', 'baseline-hook-test') RETURNING id"), {"o": org_id})).scalar()
        batch_id = (await session.execute(text(
            "INSERT INTO ingestion_batches (organization_id, data_source_id, status) "
            "VALUES (:o, :d, 'succeeded') RETURNING id"),
            {"o": org_id, "d": data_source_id})).scalar()
        file_id = (await session.execute(text(
            "INSERT INTO files (organization_id, bucket_key, original_filename, mime_type, "
            "size_bytes, purpose) VALUES (:o, 'k', 'f.csv', 'text/csv', 10, 'bill_source') "
            "RETURNING id"), {"o": org_id})).scalar()
        utility_account_id = (await session.execute(text(
            "INSERT INTO utility_accounts (organization_id, site_id, utility_provider_name, "
            "account_number) VALUES (:o, :s, 'Concessionaria', '123') RETURNING id"),
            {"o": org_id, "s": site_id})).scalar()
        for month, kwh in months_and_kwh:
            await session.execute(text(
                "INSERT INTO energy_bills (organization_id, utility_account_id, "
                "ingestion_batch_id, reference_month, issue_date, total_amount, "
                "total_consumption, unit, source_file_id, status) VALUES "
                "(:o, :u, :b, :m, :m, 400.00, :k, 'kWh', :f, 'audited')"),
                {"o": org_id, "u": utility_account_id, "b": batch_id, "m": month, "k": kwh,
                 "f": file_id})
        await session.commit()


@pytest.mark.asyncio
async def test_create_action_plan_auto_creates_a_baseline_from_audited_history(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    reco_id = await _insert_recommendation(org_id, status="approved")
    async for session in tenant_scoped_session(org_id):
        site_id = (await session.execute(text(
            "SELECT site_id FROM recommendations WHERE id = :r"), {"r": reco_id})).scalar()
        admin_user_id = (await session.execute(select(User.id).limit(1))).scalar_one()
        await session.commit()

    today = date.today()
    months = [(today.replace(day=1) - timedelta(days=30 * i)).replace(day=1) for i in (1, 2, 3)]
    await _insert_audited_bills_for_site(
        org_id, str(site_id), [(m, k) for m, k in zip(months, [Decimal("1000.000"),
                                                                Decimal("1100.000"),
                                                                Decimal("900.000")])])

    due_date = (today + timedelta(days=30)).isoformat()
    payload = {"recommendation_id": reco_id, "title": "Trocar lampadas",
               "owner_user_id": str(admin_user_id), "due_date": due_date}
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post("/action-plans", json=payload, cookies={COOKIE_NAME: cookie})

    assert resp.status_code == 201
    body = resp.json()
    assert body["baseline"] is not None
    assert body["baseline"]["baseline_consumption"] == "3000.000"
    assert body["baseline"]["method"] == "IPMVP_A"


@pytest.mark.asyncio
async def test_create_action_plan_succeeds_with_a_null_baseline_when_site_has_no_audited_history(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    reco_id = await _insert_recommendation(org_id, status="approved")  # fresh site, zero bills
    async for session in tenant_scoped_session(org_id):
        admin_user_id = (await session.execute(select(User.id).limit(1))).scalar_one()
        await session.commit()

    due_date = (date.today() + timedelta(days=30)).isoformat()
    payload = {"recommendation_id": reco_id, "title": "Plano", "owner_user_id": str(admin_user_id),
               "due_date": due_date}
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post("/action-plans", json=payload, cookies={COOKIE_NAME: cookie})

    assert resp.status_code == 201  # plan creation never blocks on missing billing history
    assert resp.json()["baseline"] is None
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_action_plans_create_route.py -q`
Expected: FAIL — `resp.json()` has no `"baseline"` key yet.

**Step 3: Write minimal implementation**
```python
# backend/app/api/routes_action_plans.py (add these imports near the top)
from dateutil.relativedelta import relativedelta
from app.analytics.baseline_calculation import (
    BASELINE_WINDOW_MONTHS, DEFAULT_BASELINE_METHOD, compute_baseline_consumption,
)
from app.jobs.savings_verification import fetch_audited_bill_consumptions
from app.models.baseline import Baseline
```
```python
# backend/app/api/routes_action_plans.py (add this helper, reused by routes_measurements.py too)
def _baseline_to_dict(b: Baseline) -> dict:
    return {
        "id": str(b.id), "organization_id": str(b.organization_id), "site_id": str(b.site_id),
        "action_plan_id": str(b.action_plan_id), "method": b.method,
        "period_start": b.period_start.isoformat(), "period_end": b.period_end.isoformat(),
        "baseline_consumption": str(b.baseline_consumption), "unit": b.unit,
        "computed_at": b.computed_at.isoformat(), "created_at": b.created_at.isoformat(),
    }


async def _auto_create_baseline(
    db: AsyncSession, organization_id: uuid.UUID, site_id: uuid.UUID, action_plan_id: uuid.UUID,
) -> Baseline | None:
    """Jornada 4 step 2: 'sistema registra baseline automaticamente a partir do histórico do
    site' -- best-effort only (Assumption 6): a site with zero audited bills in the window gets
    no baseline row at all here, and the plan's own creation still succeeds (Assumption 6)."""
    period_end = date.today()
    period_start = period_end - relativedelta(months=BASELINE_WINDOW_MONTHS)
    bill_values = await fetch_audited_bill_consumptions(
        db, organization_id, site_id, period_start, period_end)
    baseline_consumption = compute_baseline_consumption(bill_values)
    if baseline_consumption is None:
        return None
    baseline = Baseline(
        organization_id=organization_id, site_id=site_id, action_plan_id=action_plan_id,
        method=DEFAULT_BASELINE_METHOD, period_start=period_start, period_end=period_end,
        baseline_consumption=baseline_consumption,
    )
    db.add(baseline)
    return baseline
```
```python
# backend/app/api/routes_action_plans.py (modify create_action_plan's body and return)
@router.post("/action-plans", status_code=status.HTTP_201_CREATED)
async def create_action_plan(
    payload: CreateActionPlanRequest,
    session: dict = Depends(require_permission("action_plans.manage")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    recommendation = (await db.execute(
        select(Recommendation).where(
            Recommendation.id == payload.recommendation_id,
            Recommendation.organization_id == organization_id)
    )).scalar_one_or_none()
    if recommendation is None:
        raise HTTPException(status_code=404, detail="recommendation not found")
    if recommendation.status != "approved":
        raise HTTPException(
            status_code=409,
            detail=f"recommendation must be 'approved' before an action plan can be created "
                   f"(current status: {recommendation.status!r})",
        )

    plan = ActionPlan(
        organization_id=organization_id, recommendation_id=recommendation.id,
        title=payload.title, owner_user_id=payload.owner_user_id, due_date=payload.due_date,
        status="planned",
    )
    db.add(plan)
    recommendation.status = "in_progress"
    await db.flush()  # assigns plan.id before the baseline FK needs it

    baseline = await _auto_create_baseline(
        db, organization_id, recommendation.site_id, plan.id)
    await db.commit()

    body = _action_plan_to_dict(plan)
    body["baseline"] = _baseline_to_dict(baseline) if baseline is not None else None
    return body
```

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/integration/test_action_plans_create_route.py -q`
Expected: PASS (all tests in this file, including Fase 8's own two pre-existing ones, which never
inspected a `"baseline"` key and are unaffected by its addition).

**Step 5: Commit**
`git commit -m "feat: auto-create a best-effort baseline when an action plan is created"`

---

### Task 18: `POST /action-plans/{action_plan_id}/baselines` — manual baseline recompute

**Files:**
- Create: `backend/app/api/routes_measurements.py`
- Test: `backend/tests/integration/test_baselines_create_route.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_baselines_create_route.py
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, text
from app.main import app
from app.auth.cookies import COOKIE_NAME
from app.db import tenant_scoped_session
from app.models.user import User
from tests.integration.test_recommendations_create_from_anomaly_route import _admin_cookie
from tests.integration.test_recommendations_list_route import _insert_recommendation


async def _insert_plan_without_baseline(org_id: str) -> tuple[str, str]:
    reco_id = await _insert_recommendation(org_id, status="approved")
    async for session in tenant_scoped_session(org_id):
        site_id = (await session.execute(text(
            "SELECT site_id FROM recommendations WHERE id = :r"), {"r": reco_id})).scalar()
        admin_user_id = (await session.execute(select(User.id).limit(1))).scalar_one()
        plan_id = (await session.execute(text(
            "INSERT INTO action_plans (organization_id, recommendation_id, title, "
            "owner_user_id, due_date) VALUES (:o, :r, 'Plano', :u, '2027-06-01') RETURNING id"),
            {"o": org_id, "r": reco_id, "u": admin_user_id})).scalar()
        await session.commit()
    return str(plan_id), str(site_id)


async def _insert_audited_bill(org_id: str, site_id: str, month, kwh) -> None:
    async for session in tenant_scoped_session(org_id):
        data_source_id = (await session.execute(text(
            "INSERT INTO data_sources (organization_id, type, name) VALUES "
            "(:o, 'spreadsheet', 'baseline-route-test') RETURNING id"), {"o": org_id})).scalar()
        batch_id = (await session.execute(text(
            "INSERT INTO ingestion_batches (organization_id, data_source_id, status) "
            "VALUES (:o, :d, 'succeeded') RETURNING id"),
            {"o": org_id, "d": data_source_id})).scalar()
        file_id = (await session.execute(text(
            "INSERT INTO files (organization_id, bucket_key, original_filename, mime_type, "
            "size_bytes, purpose) VALUES (:o, 'k', 'f.csv', 'text/csv', 10, 'bill_source') "
            "RETURNING id"), {"o": org_id})).scalar()
        utility_account_id = (await session.execute(text(
            "INSERT INTO utility_accounts (organization_id, site_id, utility_provider_name, "
            "account_number) VALUES (:o, :s, 'Concessionaria', '123') RETURNING id"),
            {"o": org_id, "s": site_id})).scalar()
        await session.execute(text(
            "INSERT INTO energy_bills (organization_id, utility_account_id, "
            "ingestion_batch_id, reference_month, issue_date, total_amount, "
            "total_consumption, unit, source_file_id, status) VALUES "
            "(:o, :u, :b, :m, :m, 400.00, :k, 'kWh', :f, 'audited')"),
            {"o": org_id, "u": utility_account_id, "b": batch_id, "m": month, "k": kwh,
             "f": file_id})
        await session.commit()


@pytest.mark.asyncio
async def test_create_baseline_inserts_a_new_row_from_audited_history(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    plan_id, site_id = await _insert_plan_without_baseline(org_id)
    from datetime import date
    await _insert_audited_bill(org_id, site_id, date.today().replace(day=1), 1000)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(f"/action-plans/{plan_id}/baselines", cookies={COOKIE_NAME: cookie})

    assert resp.status_code == 201
    body = resp.json()
    assert body["action_plan_id"] == plan_id
    assert body["baseline_consumption"] == "1000.000"
    assert body["method"] == "IPMVP_A"


@pytest.mark.asyncio
async def test_create_baseline_409s_when_there_is_no_audited_history_in_the_window(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    plan_id, _ = await _insert_plan_without_baseline(org_id)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(f"/action-plans/{plan_id}/baselines", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 409


@pytest.mark.asyncio
async def test_create_baseline_for_an_unknown_action_plan_404s(monkeypatch):
    cookie, _ = await _admin_cookie(monkeypatch)
    import uuid
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(f"/action-plans/{uuid.uuid4()}/baselines",
                                  cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_create_baseline_twice_inserts_two_rows_never_overwriting_the_first(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    plan_id, site_id = await _insert_plan_without_baseline(org_id)
    from datetime import date
    await _insert_audited_bill(org_id, site_id, date.today().replace(day=1), 1000)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        first = await client.post(f"/action-plans/{plan_id}/baselines", cookies={COOKIE_NAME: cookie})
        second = await client.post(f"/action-plans/{plan_id}/baselines", cookies={COOKIE_NAME: cookie})

    assert first.status_code == 201 and second.status_code == 201
    assert first.json()["id"] != second.json()["id"]  # M6-1: history preserved, never overwritten
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_baselines_create_route.py -q`
Expected: FAIL with `404 Not Found` (route module doesn't exist yet).

**Step 3: Write minimal implementation**
```python
# backend/app/api/routes_measurements.py
import uuid
from datetime import date
from decimal import Decimal
from dateutil.relativedelta import relativedelta
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.analytics.baseline_calculation import (
    BASELINE_WINDOW_MONTHS, DEFAULT_BASELINE_METHOD, compute_baseline_consumption,
)
from app.api.routes_action_plans import _baseline_to_dict, _get_action_plan_or_404
from app.auth.dependencies import require_permission
from app.db import get_db_for_session
from app.jobs.savings_verification import fetch_audited_bill_consumptions
from app.models.action_plan import ActionPlan
from app.models.baseline import Baseline
from app.models.recommendation import Recommendation

router = APIRouter(tags=["measurements"])


async def _site_id_for_action_plan(db: AsyncSession, plan: ActionPlan) -> uuid.UUID:
    recommendation = (await db.execute(
        select(Recommendation).where(Recommendation.id == plan.recommendation_id)
    )).scalar_one()
    return recommendation.site_id


@router.post("/action-plans/{action_plan_id}/baselines", status_code=status.HTTP_201_CREATED)
async def create_baseline(
    action_plan_id: uuid.UUID,
    session: dict = Depends(require_permission("measurements.manage")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    plan = await _get_action_plan_or_404(db, organization_id, action_plan_id)
    site_id = await _site_id_for_action_plan(db, plan)

    period_end = date.today()
    period_start = period_end - relativedelta(months=BASELINE_WINDOW_MONTHS)
    bill_values = await fetch_audited_bill_consumptions(
        db, organization_id, site_id, period_start, period_end)
    baseline_consumption = compute_baseline_consumption(bill_values)
    if baseline_consumption is None:
        raise HTTPException(
            status_code=409,
            detail="no audited energy_bills found for this site in the baseline window "
                   f"({period_start.isoformat()} to {period_end.isoformat()})",
        )

    baseline = Baseline(
        organization_id=organization_id, site_id=site_id, action_plan_id=plan.id,
        method=DEFAULT_BASELINE_METHOD, period_start=period_start, period_end=period_end,
        baseline_consumption=baseline_consumption,
    )
    db.add(baseline)
    await db.commit()
    return _baseline_to_dict(baseline)
```
```python
# backend/app/main.py (modify)
from app.api.routes_measurements import router as measurements_router
# ... (inside create_app, alongside the other application.include_router(...) calls)
application.include_router(measurements_router)
```

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/integration/test_baselines_create_route.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add POST /action-plans/{id}/baselines manual recompute route"`

---

### Task 19: `GET /action-plans/{action_plan_id}/baselines` — history list

**Files:**
- Modify: `backend/app/api/routes_measurements.py`
- Test: `backend/tests/integration/test_baselines_list_route.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_baselines_list_route.py
import pytest
from httpx import ASGITransport, AsyncClient
from app.main import app
from app.auth.cookies import COOKIE_NAME
from tests.integration.test_recommendations_create_from_anomaly_route import _admin_cookie
from tests.integration.test_baselines_create_route import (
    _insert_audited_bill, _insert_plan_without_baseline,
)


@pytest.mark.asyncio
async def test_list_baselines_returns_every_version_newest_first(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    plan_id, site_id = await _insert_plan_without_baseline(org_id)
    from datetime import date
    await _insert_audited_bill(org_id, site_id, date.today().replace(day=1), 1000)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        first = await client.post(f"/action-plans/{plan_id}/baselines", cookies={COOKIE_NAME: cookie})
        second = await client.post(f"/action-plans/{plan_id}/baselines", cookies={COOKIE_NAME: cookie})
        resp = await client.get(f"/action-plans/{plan_id}/baselines", cookies={COOKIE_NAME: cookie})

    assert resp.status_code == 200
    ids_in_order = [b["id"] for b in resp.json()["baselines"]]
    assert ids_in_order == [second.json()["id"], first.json()["id"]]  # newest first


@pytest.mark.asyncio
async def test_list_baselines_is_empty_for_a_plan_with_no_baseline_yet(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    plan_id, _ = await _insert_plan_without_baseline(org_id)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get(f"/action-plans/{plan_id}/baselines", cookies={COOKIE_NAME: cookie})

    assert resp.json() == {"is_empty": True, "baselines": []}
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_baselines_list_route.py -q`
Expected: FAIL with `404 Not Found` (route doesn't exist yet).

**Step 3: Write minimal implementation**
```python
# backend/app/api/routes_measurements.py (append)
@router.get("/action-plans/{action_plan_id}/baselines")
async def list_baselines(
    action_plan_id: uuid.UUID,
    session: dict = Depends(require_permission("measurements.read")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    await _get_action_plan_or_404(db, organization_id, action_plan_id)  # 404s cross-org/unknown
    rows = (await db.execute(
        select(Baseline)
        .where(Baseline.organization_id == organization_id, Baseline.action_plan_id == action_plan_id)
        .order_by(Baseline.created_at.desc())
    )).scalars().all()
    if not rows:
        return {"is_empty": True, "baselines": []}
    return {"is_empty": False, "baselines": [_baseline_to_dict(b) for b in rows]}
```

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/integration/test_baselines_list_route.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add GET /action-plans/{id}/baselines history list route"`

---

### Task 20: RLS-wiring regression test for `GET /action-plans/{id}/baselines`

**Files:**
- Test: `backend/tests/integration/test_measurements_route_enforces_rls.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_measurements_route_enforces_rls.py
import pytest
from httpx import ASGITransport, AsyncClient
from app.main import app
from app.auth.cookies import COOKIE_NAME
import app.db as db_module
from tests.integration.test_recommendations_create_from_anomaly_route import _admin_cookie
from tests.integration.test_baselines_create_route import _insert_plan_without_baseline


@pytest.mark.asyncio
async def test_get_baselines_uses_get_db_for_session_not_plain_get_db(monkeypatch):
    calls = {"plain": 0}
    original_plain = db_module.get_db

    async def spy_plain(*args, **kwargs):
        calls["plain"] += 1
        async for s in original_plain(*args, **kwargs):
            yield s

    monkeypatch.setattr(db_module, "get_db", spy_plain)
    cookie, org_id = await _admin_cookie(monkeypatch)
    plan_id, _ = await _insert_plan_without_baseline(org_id)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get(f"/action-plans/{plan_id}/baselines", cookies={COOKIE_NAME: cookie})

    assert resp.status_code == 200
    assert calls["plain"] == 0
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_measurements_route_enforces_rls.py -q`
Expected: FAIL before Task 19 lands (route doesn't exist); PASS immediately once Task 19 is
in place, with no production code change needed here (same accepted, documented vacuity every
prior phase's own instance of this test has — see this plan's Conventions note).

**Step 3: No implementation change.**

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/integration/test_measurements_route_enforces_rls.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "test: add RLS-wiring regression test for GET /action-plans/{id}/baselines"`

---

### Task 21: Cross-org isolation HTTP test for the baselines routes

**Files:**
- Test: `backend/tests/integration/test_baselines_route_cross_org_isolation.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_baselines_route_cross_org_isolation.py
import uuid
import pytest
from fakeredis.aioredis import FakeRedis
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from app.auth import dependencies
from app.auth.session import SessionStore
from app.auth.cookies import sign_session_id, COOKIE_NAME
from app.db import AsyncSessionLocal
from app.main import app
from app.models.membership import Membership
from app.models.organization import Organization
from app.models.role import Role
from app.models.user import User
from tests.integration.test_recommendations_create_from_anomaly_route import _admin_cookie
from tests.integration.test_baselines_create_route import _insert_plan_without_baseline


async def _second_org_admin_cookie(monkeypatch) -> str:
    suffix = uuid.uuid4()
    async with AsyncSessionLocal() as session:
        org = Organization(name=f"Baseline Cross-Org {suffix}")
        session.add(org)
        await session.flush()
        role = (await session.execute(
            select(Role).where(Role.name == "org_admin", Role.organization_id.is_(None))
        )).scalar_one()
        user = User(email=f"baseline-cross-{suffix}@test.local")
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
async def test_cross_org_requests_against_another_orgs_plan_all_404(monkeypatch):
    _, org_a_id = await _admin_cookie(monkeypatch)
    plan_id, _ = await _insert_plan_without_baseline(org_a_id)
    other_org_cookie = await _second_org_admin_cookie(monkeypatch)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        list_resp = await client.get(f"/action-plans/{plan_id}/baselines",
                                      cookies={COOKIE_NAME: other_org_cookie})
        create_resp = await client.post(f"/action-plans/{plan_id}/baselines",
                                         cookies={COOKIE_NAME: other_org_cookie})

    assert list_resp.status_code == 404
    assert create_resp.status_code == 404
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_baselines_route_cross_org_isolation.py -q`
Expected: FAIL before Task 19 lands; PASS once Tasks 18/19 are in place, since both routes already
load the plan through `_get_action_plan_or_404`, scoped by `organization_id`.

**Step 3: No implementation change** (this is a proof the existing scoping already holds; see
Task 36 for the equivalent savings-measurements proof).

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/integration/test_baselines_route_cross_org_isolation.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "test: prove cross-org isolation on the baselines routes"`

---

### Task 22: `POST /action-plans/{action_plan_id}/savings-measurements` — create the estimated row

**Files:**
- Modify: `backend/app/api/routes_measurements.py`
- Test: `backend/tests/integration/test_savings_measurements_create_route.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_savings_measurements_create_route.py
import uuid
from datetime import date, timedelta
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, text
from app.main import app
from app.auth.cookies import COOKIE_NAME
from app.db import tenant_scoped_session
from app.models.user import User
from tests.integration.test_recommendations_create_from_anomaly_route import _admin_cookie
from tests.integration.test_recommendations_list_route import _insert_recommendation
from tests.integration.test_baselines_create_route import _insert_audited_bill


async def _insert_completed_plan_with_baseline(org_id: str) -> tuple[str, str, str]:
    """A plan already `completed`, with a baseline of 3000.000 kWh and 2400.000 kWh of audited
    post-intervention bills already sitting in its fixed measurement window -- this plan's own
    worked example (600.000 kWh estimated savings) reused across every measurement-creation test."""
    reco_id = await _insert_recommendation(org_id, status="approved")
    async for session in tenant_scoped_session(org_id):
        site_id = (await session.execute(text(
            "SELECT site_id FROM recommendations WHERE id = :r"), {"r": reco_id})).scalar()
        admin_user_id = (await session.execute(select(User.id).limit(1))).scalar_one()
        completed_at = date.today()
        plan_id = (await session.execute(text(
            "INSERT INTO action_plans (organization_id, recommendation_id, title, "
            "owner_user_id, due_date, status, started_at, completed_at) VALUES "
            "(:o, :r, 'Plano', :u, '2027-06-01', 'completed', :c, :c) RETURNING id"),
            {"o": org_id, "r": reco_id, "u": admin_user_id, "c": completed_at})).scalar()
        baseline_id = (await session.execute(text(
            "INSERT INTO baselines (organization_id, site_id, action_plan_id, "
            "period_start, period_end, baseline_consumption) VALUES "
            "(:o, :s, :p, '2026-01-01', '2026-04-01', 3000.000) RETURNING id"),
            {"o": org_id, "s": site_id, "p": plan_id})).scalar()
        await session.commit()
    period_start = completed_at.replace(day=1)
    await _insert_audited_bill(org_id, str(site_id), period_start, 2400)
    return str(plan_id), str(site_id), str(baseline_id)


@pytest.mark.asyncio
async def test_create_savings_measurement_computes_estimated_savings_without_adjustment(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    plan_id, _, baseline_id = await _insert_completed_plan_with_baseline(org_id)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(f"/action-plans/{plan_id}/savings-measurements",
                                  json={}, cookies={COOKIE_NAME: cookie})

    assert resp.status_code == 201
    body = resp.json()
    assert body["baseline_id"] == baseline_id
    assert body["baseline_consumption"] == "3000.000"
    assert body["adjusted_baseline_consumption"] is None
    assert body["adjustment_label"] == "não ajustado"
    assert body["actual_consumption"] == "2400.000"
    assert body["estimated_savings"] == "600.000"
    assert body["verified_savings"] is None
    assert body["savings_type"] == "estimated"


@pytest.mark.asyncio
async def test_create_savings_measurement_applies_a_documented_adjustment(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    plan_id, _, _ = await _insert_completed_plan_with_baseline(org_id)

    payload = {
        "adjustment_factors": {
            "source": "INMET normal climatológica 1991-2020, ajuste manual pelo gestor",
            "factors": {"clima_pct": "5.00"},
        },
        "evidence_file_ids": [],
    }
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(f"/action-plans/{plan_id}/savings-measurements",
                                  json=payload, cookies={COOKIE_NAME: cookie})

    assert resp.status_code == 201
    body = resp.json()
    # baseline 3000 * 1.05 = 3150; 3150 - 2400 = 750
    assert body["adjusted_baseline_consumption"] == "3150.000"
    assert body["adjustment_label"] == "ajustado"
    assert body["estimated_savings"] == "750.000"


@pytest.mark.asyncio
async def test_create_savings_measurement_rejects_an_adjustment_without_a_source(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    plan_id, _, _ = await _insert_completed_plan_with_baseline(org_id)

    payload = {"adjustment_factors": {"factors": {"clima_pct": "5.00"}}}
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(f"/action-plans/{plan_id}/savings-measurements",
                                  json=payload, cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_create_savings_measurement_409s_when_the_plan_is_not_completed(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    reco_id = await _insert_recommendation(org_id, status="approved")
    async for session in tenant_scoped_session(org_id):
        admin_user_id = (await session.execute(select(User.id).limit(1))).scalar_one()
        plan_id = (await session.execute(text(
            "INSERT INTO action_plans (organization_id, recommendation_id, title, "
            "owner_user_id, due_date) VALUES (:o, :r, 'Plano', :u, '2027-06-01') RETURNING id"),
            {"o": org_id, "r": reco_id, "u": admin_user_id})).scalar()
        await session.commit()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(f"/action-plans/{plan_id}/savings-measurements", json={},
                                  cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 409


@pytest.mark.asyncio
async def test_create_savings_measurement_409s_when_there_is_no_baseline(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    reco_id = await _insert_recommendation(org_id, status="approved")
    async for session in tenant_scoped_session(org_id):
        admin_user_id = (await session.execute(select(User.id).limit(1))).scalar_one()
        plan_id = (await session.execute(text(
            "INSERT INTO action_plans (organization_id, recommendation_id, title, "
            "owner_user_id, due_date, status, completed_at) VALUES "
            "(:o, :r, 'Plano', :u, '2027-06-01', 'completed', now()) RETURNING id"),
            {"o": org_id, "r": reco_id, "u": admin_user_id})).scalar()
        await session.commit()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(f"/action-plans/{plan_id}/savings-measurements", json={},
                                  cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 409


@pytest.mark.asyncio
async def test_create_savings_measurement_409s_when_the_post_window_has_no_audited_bills(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    reco_id = await _insert_recommendation(org_id, status="approved")
    async for session in tenant_scoped_session(org_id):
        site_id = (await session.execute(text(
            "SELECT site_id FROM recommendations WHERE id = :r"), {"r": reco_id})).scalar()
        admin_user_id = (await session.execute(select(User.id).limit(1))).scalar_one()
        plan_id = (await session.execute(text(
            "INSERT INTO action_plans (organization_id, recommendation_id, title, "
            "owner_user_id, due_date, status, completed_at) VALUES "
            "(:o, :r, 'Plano', :u, '2027-06-01', 'completed', now()) RETURNING id"),
            {"o": org_id, "r": reco_id, "u": admin_user_id})).scalar()
        await session.execute(text(
            "INSERT INTO baselines (organization_id, site_id, action_plan_id, "
            "period_start, period_end, baseline_consumption) VALUES "
            "(:o, :s, :p, '2026-01-01', '2026-04-01', 3000.000)"),
            {"o": org_id, "s": site_id, "p": plan_id})
        await session.commit()
    # No audited bills inserted at all -- the post window is empty.

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(f"/action-plans/{plan_id}/savings-measurements", json={},
                                  cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 409
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_savings_measurements_create_route.py -q`
Expected: FAIL with `404 Not Found` (route doesn't exist yet).

**Step 3: Write minimal implementation**
```python
# backend/app/api/routes_measurements.py (add these imports)
from pydantic import BaseModel, field_validator
from app.analytics.adjustment_factors import apply_adjustment_factors
from app.analytics.savings_calculation import compute_savings
from app.models.savings_measurement import SavingsMeasurement

_MEASUREMENT_WINDOW_MONTHS = 3  # mirrors BASELINE_WINDOW_MONTHS/ADR-0016's own 3-month window


def _savings_measurement_to_dict(m: SavingsMeasurement) -> dict:
    from app.analytics.adjustment_factors import ADJUSTED_LABEL, NOT_ADJUSTED_LABEL
    return {
        "id": str(m.id), "organization_id": str(m.organization_id),
        "action_plan_id": str(m.action_plan_id), "baseline_id": str(m.baseline_id),
        "method": m.method, "period_start": m.period_start.isoformat(),
        "period_end": m.period_end.isoformat(),
        "baseline_consumption": str(m.baseline_consumption),
        "adjusted_baseline_consumption": (
            str(m.adjusted_baseline_consumption) if m.adjusted_baseline_consumption is not None
            else None
        ),
        "adjustment_label": (
            NOT_ADJUSTED_LABEL if m.adjusted_baseline_consumption is None else ADJUSTED_LABEL
        ),
        "actual_consumption": str(m.actual_consumption),
        "estimated_savings": str(m.estimated_savings),
        "verified_savings": str(m.verified_savings) if m.verified_savings is not None else None,
        "savings_type": m.savings_type, "adjustment_factors": m.adjustment_factors,
        "evidence_file_ids": [str(f) for f in m.evidence_file_ids],
        "created_at": m.created_at.isoformat(), "updated_at": m.updated_at.isoformat(),
    }


class AdjustmentFactorsInput(BaseModel):
    source: str
    factors: dict[str, Decimal]

    @field_validator("source")
    @classmethod
    def source_must_not_be_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("source must not be blank")
        return v

    @field_validator("factors")
    @classmethod
    def factors_must_be_recognized_and_non_empty(cls, v: dict) -> dict:
        from app.analytics.adjustment_factors import RECOGNIZED_FACTOR_KEYS
        if not v:
            raise ValueError("factors must have at least one entry when provided")
        unknown = set(v) - set(RECOGNIZED_FACTOR_KEYS)
        if unknown:
            raise ValueError(f"unknown adjustment factor key(s): {sorted(unknown)}")
        return v


class CreateSavingsMeasurementRequest(BaseModel):
    adjustment_factors: AdjustmentFactorsInput | None = None
    evidence_file_ids: list[uuid.UUID] = []


@router.post("/action-plans/{action_plan_id}/savings-measurements",
             status_code=status.HTTP_201_CREATED)
async def create_savings_measurement(
    action_plan_id: uuid.UUID,
    payload: CreateSavingsMeasurementRequest,
    session: dict = Depends(require_permission("measurements.manage")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    plan = await _get_action_plan_or_404(db, organization_id, action_plan_id)
    if plan.status != "completed":
        raise HTTPException(
            status_code=409,
            detail=f"action plan must be 'completed' before a savings measurement can be "
                   f"registered (current status: {plan.status!r})",
        )

    baseline = (await db.execute(
        select(Baseline)
        .where(Baseline.organization_id == organization_id, Baseline.action_plan_id == plan.id)
        .order_by(Baseline.created_at.desc())
    )).scalars().first()
    if baseline is None:
        raise HTTPException(
            status_code=409,
            detail="no baseline registered for this action plan -- register one first via "
                   "POST /action-plans/{id}/baselines",
        )

    period_start = plan.completed_at.date().replace(day=1)
    period_end = period_start + relativedelta(months=_MEASUREMENT_WINDOW_MONTHS)
    site_id = await _site_id_for_action_plan(db, plan)
    bill_values = await fetch_audited_bill_consumptions(
        db, organization_id, site_id, period_start, period_end)
    if not bill_values:
        raise HTTPException(
            status_code=409,
            detail="no audited energy_bills found yet in the post-intervention window "
                   f"({period_start.isoformat()} to {period_end.isoformat()})",
        )
    actual_consumption = sum(bill_values, Decimal("0"))

    adjustment_factors_dict = (
        {"source": payload.adjustment_factors.source,
         "factors": {k: str(v) for k, v in payload.adjustment_factors.factors.items()}}
        if payload.adjustment_factors is not None else None
    )
    adjustment = apply_adjustment_factors(baseline.baseline_consumption, adjustment_factors_dict)
    reference = (
        adjustment.adjusted_baseline_consumption
        if adjustment.adjusted_baseline_consumption is not None
        else baseline.baseline_consumption
    )
    estimated_savings = compute_savings(reference, actual_consumption)

    measurement = SavingsMeasurement(
        organization_id=organization_id, action_plan_id=plan.id, baseline_id=baseline.id,
        method=baseline.method, period_start=period_start, period_end=period_end,
        baseline_consumption=baseline.baseline_consumption,
        adjusted_baseline_consumption=adjustment.adjusted_baseline_consumption,
        actual_consumption=actual_consumption, estimated_savings=estimated_savings,
        verified_savings=None, savings_type="estimated",
        adjustment_factors=adjustment_factors_dict or {},
        evidence_file_ids=payload.evidence_file_ids,
    )
    db.add(measurement)
    await db.commit()
    return _savings_measurement_to_dict(measurement)
```

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/integration/test_savings_measurements_create_route.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add POST /action-plans/{id}/savings-measurements route"`

---

### Task 23: `GET /action-plans/{action_plan_id}/savings-measurements` — list

**Files:**
- Modify: `backend/app/api/routes_measurements.py`
- Test: `backend/tests/integration/test_savings_measurements_list_route.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_savings_measurements_list_route.py
import pytest
from httpx import ASGITransport, AsyncClient
from app.main import app
from app.auth.cookies import COOKIE_NAME
from tests.integration.test_recommendations_create_from_anomaly_route import _admin_cookie
from tests.integration.test_savings_measurements_create_route import (
    _insert_completed_plan_with_baseline,
)


@pytest.mark.asyncio
async def test_list_savings_measurements_returns_the_created_row(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    plan_id, _, _ = await _insert_completed_plan_with_baseline(org_id)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        created = await client.post(f"/action-plans/{plan_id}/savings-measurements", json={},
                                     cookies={COOKIE_NAME: cookie})
        resp = await client.get(f"/action-plans/{plan_id}/savings-measurements",
                                 cookies={COOKIE_NAME: cookie})

    assert resp.status_code == 200
    ids = [m["id"] for m in resp.json()["savings_measurements"]]
    assert created.json()["id"] in ids


@pytest.mark.asyncio
async def test_list_savings_measurements_is_empty_for_a_plan_with_none_yet(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    plan_id, _, _ = await _insert_completed_plan_with_baseline(org_id)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get(f"/action-plans/{plan_id}/savings-measurements",
                                 cookies={COOKIE_NAME: cookie})

    assert resp.json() == {"is_empty": True, "savings_measurements": []}
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_savings_measurements_list_route.py -q`
Expected: FAIL with `404 Not Found` (route doesn't exist yet).

**Step 3: Write minimal implementation**
```python
# backend/app/api/routes_measurements.py (append)
@router.get("/action-plans/{action_plan_id}/savings-measurements")
async def list_savings_measurements(
    action_plan_id: uuid.UUID,
    session: dict = Depends(require_permission("measurements.read")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    await _get_action_plan_or_404(db, organization_id, action_plan_id)
    rows = (await db.execute(
        select(SavingsMeasurement)
        .where(SavingsMeasurement.organization_id == organization_id,
               SavingsMeasurement.action_plan_id == action_plan_id)
        .order_by(SavingsMeasurement.created_at.desc())
    )).scalars().all()
    if not rows:
        return {"is_empty": True, "savings_measurements": []}
    return {"is_empty": False,
            "savings_measurements": [_savings_measurement_to_dict(m) for m in rows]}
```

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/integration/test_savings_measurements_list_route.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add GET /action-plans/{id}/savings-measurements list route"`

---

### Task 24: `GET /action-plans/{action_plan_id}/measurement` — tela 19's combined view

**Files:**
- Modify: `backend/app/api/routes_measurements.py`
- Test: `backend/tests/integration/test_measurement_combined_route.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_measurement_combined_route.py
import pytest
from httpx import ASGITransport, AsyncClient
from app.main import app
from app.auth.cookies import COOKIE_NAME
from tests.integration.test_recommendations_create_from_anomaly_route import _admin_cookie
from tests.integration.test_savings_measurements_create_route import (
    _insert_completed_plan_with_baseline,
)
from tests.integration.test_baselines_create_route import _insert_plan_without_baseline


@pytest.mark.asyncio
async def test_measurement_view_returns_both_latest_baseline_and_latest_measurement(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    plan_id, _, baseline_id = await _insert_completed_plan_with_baseline(org_id)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        created = await client.post(f"/action-plans/{plan_id}/savings-measurements", json={},
                                     cookies={COOKIE_NAME: cookie})
        resp = await client.get(f"/action-plans/{plan_id}/measurement",
                                 cookies={COOKIE_NAME: cookie})

    assert resp.status_code == 200
    body = resp.json()
    assert body["action_plan_id"] == plan_id
    assert body["baseline"]["id"] == baseline_id
    assert body["savings_measurement"]["id"] == created.json()["id"]
    # tela 19 never sums estimated/verified into one number -- both fields are present, distinct.
    assert "estimated_savings" in body["savings_measurement"]
    assert "verified_savings" in body["savings_measurement"]


@pytest.mark.asyncio
async def test_measurement_view_has_nulls_when_nothing_registered_yet(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    plan_id, _ = await _insert_plan_without_baseline(org_id)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get(f"/action-plans/{plan_id}/measurement",
                                 cookies={COOKIE_NAME: cookie})

    assert resp.status_code == 200
    assert resp.json() == {
        "action_plan_id": plan_id, "baseline": None, "savings_measurement": None,
    }


@pytest.mark.asyncio
async def test_measurement_view_for_an_unknown_plan_404s(monkeypatch):
    import uuid
    cookie, _ = await _admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get(f"/action-plans/{uuid.uuid4()}/measurement",
                                 cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 404
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_measurement_combined_route.py -q`
Expected: FAIL with `404 Not Found` (route doesn't exist yet).

**Step 3: Write minimal implementation**
```python
# backend/app/api/routes_measurements.py (append)
@router.get("/action-plans/{action_plan_id}/measurement")
async def get_measurement(
    action_plan_id: uuid.UUID,
    session: dict = Depends(require_permission("measurements.read")),
    db: AsyncSession = Depends(get_db_for_session),
):
    """Tela 19's single combined read: the latest baseline and the latest savings_measurement
    for this action plan, side by side -- never merged into one number (M6-3's own acceptance
    criterion). Independent of, and never overwritten by, Fase 8's own `GET /action-plans/{id}`
    `intervention_comparison` field (Assumption 15)."""
    organization_id = uuid.UUID(session["organization_id"])
    await _get_action_plan_or_404(db, organization_id, action_plan_id)

    baseline = (await db.execute(
        select(Baseline)
        .where(Baseline.organization_id == organization_id, Baseline.action_plan_id == action_plan_id)
        .order_by(Baseline.created_at.desc())
    )).scalars().first()
    measurement = (await db.execute(
        select(SavingsMeasurement)
        .where(SavingsMeasurement.organization_id == organization_id,
               SavingsMeasurement.action_plan_id == action_plan_id)
        .order_by(SavingsMeasurement.created_at.desc())
    )).scalars().first()

    return {
        "action_plan_id": str(action_plan_id),
        "baseline": _baseline_to_dict(baseline) if baseline is not None else None,
        "savings_measurement": (
            _savings_measurement_to_dict(measurement) if measurement is not None else None
        ),
    }
```

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/integration/test_measurement_combined_route.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add GET /action-plans/{id}/measurement combined view (tela 19)"`

---

### Task 25: RLS-wiring regression test for `GET /action-plans/{id}/measurement`

**Files:**
- Modify: `backend/tests/integration/test_measurements_route_enforces_rls.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_measurements_route_enforces_rls.py (append)
from tests.integration.test_savings_measurements_create_route import (
    _insert_completed_plan_with_baseline,
)


@pytest.mark.asyncio
async def test_get_measurement_uses_get_db_for_session_not_plain_get_db(monkeypatch):
    calls = {"plain": 0}
    original_plain = db_module.get_db

    async def spy_plain(*args, **kwargs):
        calls["plain"] += 1
        async for s in original_plain(*args, **kwargs):
            yield s

    monkeypatch.setattr(db_module, "get_db", spy_plain)
    cookie, org_id = await _admin_cookie(monkeypatch)
    plan_id, _, _ = await _insert_completed_plan_with_baseline(org_id)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get(f"/action-plans/{plan_id}/measurement", cookies={COOKIE_NAME: cookie})

    assert resp.status_code == 200
    assert calls["plain"] == 0
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_measurements_route_enforces_rls.py -q`
Expected: FAIL before Task 24 lands; PASS once Task 24 is in place, with no production code
change needed here (same documented vacuity as every prior instance of this test).

**Step 3: No implementation change.**

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/integration/test_measurements_route_enforces_rls.py -q`
Expected: PASS (all tests in this file).

**Step 5: Commit**
`git commit -m "test: add RLS-wiring regression test for GET /action-plans/{id}/measurement"`

---

### Task 26: Cross-org isolation HTTP test for the savings-measurements routes

**Files:**
- Test: `backend/tests/integration/test_savings_measurements_route_cross_org_isolation.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_savings_measurements_route_cross_org_isolation.py
import pytest
from httpx import ASGITransport, AsyncClient
from app.main import app
from app.auth.cookies import COOKIE_NAME
from tests.integration.test_recommendations_create_from_anomaly_route import _admin_cookie
from tests.integration.test_baselines_route_cross_org_isolation import _second_org_admin_cookie
from tests.integration.test_savings_measurements_create_route import (
    _insert_completed_plan_with_baseline,
)


@pytest.mark.asyncio
async def test_cross_org_requests_against_another_orgs_measurements_all_404(monkeypatch):
    cookie, org_a_id = await _admin_cookie(monkeypatch)
    plan_id, _, _ = await _insert_completed_plan_with_baseline(org_a_id)
    other_org_cookie = await _second_org_admin_cookie(monkeypatch)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        create_resp = await client.post(f"/action-plans/{plan_id}/savings-measurements", json={},
                                         cookies={COOKIE_NAME: other_org_cookie})
        list_resp = await client.get(f"/action-plans/{plan_id}/savings-measurements",
                                      cookies={COOKIE_NAME: other_org_cookie})
        measurement_resp = await client.get(f"/action-plans/{plan_id}/measurement",
                                             cookies={COOKIE_NAME: other_org_cookie})

    assert create_resp.status_code == 404
    assert list_resp.status_code == 404
    assert measurement_resp.status_code == 404
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_savings_measurements_route_cross_org_isolation.py -q`
Expected: FAIL before Tasks 22-24 land; PASS once they are in place, since every route in
`routes_measurements.py` loads the plan through `_get_action_plan_or_404`, scoped by
`organization_id`.

**Step 3: No implementation change.**

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/integration/test_savings_measurements_route_cross_org_isolation.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "test: prove cross-org isolation on the savings-measurements routes"`

---

### Task 27: Confirm `main.py` router wiring

**Files:** None (verification only — `app/main.py` was already modified in Task 18, the first
task that needed `routes_measurements.py` to exist).

**Step 1: Run**
```bash
cd backend && grep -n "measurements_router" app/main.py
```
Expected:
```
from app.api.routes_measurements import router as measurements_router
    application.include_router(measurements_router)
```
Both lines present (added in Task 18's Step 3). If either is missing, add it now and re-run every
test in `tests/integration/test_baselines_*.py` and `tests/integration/test_savings_measurements_*.py`
and `tests/integration/test_measurement_combined_route.py` to confirm the fix.

**Step 2:** No commit (verification-only task; nothing to change if Task 18 was followed).

---

# Part D — Frontend (tela 19) + linking it from tela 18

### Task 28: `frontend/lib/measurements.ts` — API client

**Files:**
- Create: `frontend/lib/measurements.ts`
- Test: `frontend/lib/measurements.test.ts`

**Step 1: Write the failing test**
```typescript
// frontend/lib/measurements.test.ts
import { describe, it, expect, vi, afterEach } from "vitest";
import * as api from "./api";
import {
  getActionPlanMeasurement, listBaselines, createBaseline,
  listSavingsMeasurements, createSavingsMeasurement,
} from "./measurements";

afterEach(() => vi.restoreAllMocks());

describe("measurements API client", () => {
  it("getActionPlanMeasurement fetches the combined tela-19 view", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({
      action_plan_id: "p1", baseline: null, savings_measurement: null,
    });
    await getActionPlanMeasurement("p1");
    expect(spy).toHaveBeenCalledWith("/action-plans/p1/measurement");
  });

  it("listBaselines fetches the baseline history for a plan", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ is_empty: true, baselines: [] });
    await listBaselines("p1");
    expect(spy).toHaveBeenCalledWith("/action-plans/p1/baselines");
  });

  it("createBaseline POSTs with no body", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ id: "b1" });
    await createBaseline("p1");
    expect(spy).toHaveBeenCalledWith("/action-plans/p1/baselines", { method: "POST" });
  });

  it("listSavingsMeasurements fetches the measurement history for a plan", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({
      is_empty: true, savings_measurements: [],
    });
    await listSavingsMeasurements("p1");
    expect(spy).toHaveBeenCalledWith("/action-plans/p1/savings-measurements");
  });

  it("createSavingsMeasurement POSTs the optional adjustment/evidence payload", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ id: "m1" });
    await createSavingsMeasurement("p1", {
      adjustment_factors: { source: "Teste", factors: { clima_pct: "5.00" } },
      evidence_file_ids: ["f1"],
    });
    expect(spy).toHaveBeenCalledWith("/action-plans/p1/savings-measurements", {
      method: "POST",
      json: {
        adjustment_factors: { source: "Teste", factors: { clima_pct: "5.00" } },
        evidence_file_ids: ["f1"],
      },
    });
  });

  it("createSavingsMeasurement POSTs an empty body when no payload is given", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ id: "m1" });
    await createSavingsMeasurement("p1");
    expect(spy).toHaveBeenCalledWith("/action-plans/p1/savings-measurements", {
      method: "POST", json: {},
    });
  });
});
```

**Step 2: Run test to verify it fails**
Run: `cd frontend && npx vitest run lib/measurements.test.ts`
Expected: FAIL with `Cannot find module './measurements'`

**Step 3: Write minimal implementation**
```typescript
// frontend/lib/measurements.ts
import { apiFetch } from "./api";

export interface Baseline {
  id: string;
  organization_id: string;
  site_id: string;
  action_plan_id: string;
  method: string;
  period_start: string;
  period_end: string;
  baseline_consumption: string;
  unit: string;
  computed_at: string;
  created_at: string;
}

export interface BaselineListResult {
  is_empty: boolean;
  baselines: Baseline[];
}

export interface SavingsMeasurement {
  id: string;
  organization_id: string;
  action_plan_id: string;
  baseline_id: string;
  method: string;
  period_start: string;
  period_end: string;
  baseline_consumption: string;
  adjusted_baseline_consumption: string | null;
  adjustment_label: string; // "ajustado" | "não ajustado"
  actual_consumption: string;
  estimated_savings: string;
  verified_savings: string | null;
  savings_type: "estimated" | "verified";
  adjustment_factors: Record<string, unknown>;
  evidence_file_ids: string[];
  created_at: string;
  updated_at: string;
}

export interface SavingsMeasurementListResult {
  is_empty: boolean;
  savings_measurements: SavingsMeasurement[];
}

export interface ActionPlanMeasurementView {
  action_plan_id: string;
  baseline: Baseline | null;
  savings_measurement: SavingsMeasurement | null;
}

export interface AdjustmentFactorsPayload {
  source: string;
  factors: Record<string, string>;
}

export interface CreateSavingsMeasurementPayload {
  adjustment_factors?: AdjustmentFactorsPayload;
  evidence_file_ids?: string[];
}

export function getActionPlanMeasurement(actionPlanId: string): Promise<ActionPlanMeasurementView> {
  return apiFetch<ActionPlanMeasurementView>(`/action-plans/${actionPlanId}/measurement`);
}

export function listBaselines(actionPlanId: string): Promise<BaselineListResult> {
  return apiFetch<BaselineListResult>(`/action-plans/${actionPlanId}/baselines`);
}

export function createBaseline(actionPlanId: string): Promise<Baseline> {
  return apiFetch<Baseline>(`/action-plans/${actionPlanId}/baselines`, { method: "POST" });
}

export function listSavingsMeasurements(actionPlanId: string): Promise<SavingsMeasurementListResult> {
  return apiFetch<SavingsMeasurementListResult>(`/action-plans/${actionPlanId}/savings-measurements`);
}

export function createSavingsMeasurement(
  actionPlanId: string, payload: CreateSavingsMeasurementPayload = {},
): Promise<SavingsMeasurement> {
  return apiFetch<SavingsMeasurement>(`/action-plans/${actionPlanId}/savings-measurements`, {
    method: "POST", json: payload,
  });
}
```

**Step 4: Run test to verify it passes**
Run: `cd frontend && npx vitest run lib/measurements.test.ts`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add measurements API client"`

---

### Task 29: `MeasurementVerification` component — tela 19

**Files:**
- Create: `frontend/components/MeasurementVerification.tsx`
- Test: `frontend/components/MeasurementVerification.test.tsx`

**Step 1: Write the failing test**
```typescript
// frontend/components/MeasurementVerification.test.tsx
import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import * as measurementsApi from "../lib/measurements";
import { MeasurementVerification } from "./MeasurementVerification";

afterEach(() => vi.restoreAllMocks());

const BASELINE = {
  id: "b1", organization_id: "o1", site_id: "s1", action_plan_id: "p1", method: "IPMVP_A",
  period_start: "2026-09-01", period_end: "2026-12-01", baseline_consumption: "3000.000",
  unit: "kWh", computed_at: "2026-12-01T00:00:00Z", created_at: "2026-12-01T00:00:00Z",
};

const ESTIMATED_MEASUREMENT = {
  id: "m1", organization_id: "o1", action_plan_id: "p1", baseline_id: "b1", method: "IPMVP_A",
  period_start: "2026-12-01", period_end: "2027-03-01", baseline_consumption: "3000.000",
  adjusted_baseline_consumption: null, adjustment_label: "não ajustado",
  actual_consumption: "2400.000", estimated_savings: "600.000", verified_savings: null,
  savings_type: "estimated" as const, adjustment_factors: {}, evidence_file_ids: [],
  created_at: "2027-01-01T00:00:00Z", updated_at: "2027-01-01T00:00:00Z",
};

describe("MeasurementVerification", () => {
  it("renders the baseline, the adjustment label, and estimated savings side by side", async () => {
    vi.spyOn(measurementsApi, "getActionPlanMeasurement").mockResolvedValue({
      action_plan_id: "p1", baseline: BASELINE, savings_measurement: ESTIMATED_MEASUREMENT,
    });
    render(<MeasurementVerification actionPlanId="p1" />);

    await waitFor(() => expect(screen.getByText("3000.000")).toBeInTheDocument());
    expect(screen.getByText("não ajustado")).toBeInTheDocument();
    expect(screen.getByText(/estimado, não confirmado/i)).toBeInTheDocument();
    expect(screen.getByText("600.000")).toBeInTheDocument();
    // Never a single summed number: estimated and verified are rendered as two distinct labels.
    expect(screen.queryByText(/^verificad/i)).not.toBeInTheDocument();
  });

  it("renders the verified figure (never summed with estimated) once savings_type is verified", async () => {
    vi.spyOn(measurementsApi, "getActionPlanMeasurement").mockResolvedValue({
      action_plan_id: "p1", baseline: BASELINE,
      savings_measurement: {
        ...ESTIMATED_MEASUREMENT, savings_type: "verified", verified_savings: "600.000",
      },
    });
    render(<MeasurementVerification actionPlanId="p1" />);

    await waitFor(() => expect(screen.getByText(/verificad/i)).toBeInTheDocument());
    expect(screen.getAllByText("600.000")).toHaveLength(2); // estimated AND verified, both shown
  });

  it("shows empty-state messaging when no baseline or measurement exists yet", async () => {
    vi.spyOn(measurementsApi, "getActionPlanMeasurement").mockResolvedValue({
      action_plan_id: "p1", baseline: null, savings_measurement: null,
    });
    render(<MeasurementVerification actionPlanId="p1" />);
    expect(await screen.findByText(/nenhuma baseline/i)).toBeInTheDocument();
  });

  it("registering a baseline calls the API and refreshes the view", async () => {
    vi.spyOn(measurementsApi, "getActionPlanMeasurement").mockResolvedValue({
      action_plan_id: "p1", baseline: null, savings_measurement: null,
    });
    const createSpy = vi.spyOn(measurementsApi, "createBaseline").mockResolvedValue(BASELINE);
    render(<MeasurementVerification actionPlanId="p1" />);

    await waitFor(() => expect(screen.getByText(/nenhuma baseline/i)).toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: /registrar nova baseline/i }));

    await waitFor(() => expect(createSpy).toHaveBeenCalledWith("p1"));
  });
});
```

**Step 2: Run test to verify it fails**
Run: `cd frontend && npx vitest run components/MeasurementVerification.test.tsx`
Expected: FAIL with `Cannot find module './MeasurementVerification'`

**Step 3: Write minimal implementation**
```tsx
// frontend/components/MeasurementVerification.tsx
"use client";
import { useEffect, useState } from "react";
import {
  ActionPlanMeasurementView, createBaseline, createSavingsMeasurement,
  getActionPlanMeasurement,
} from "../lib/measurements";

const ESTIMATED_LABEL = "estimado, não confirmado"; // reused verbatim from Fase 8/ADR-0016

export function MeasurementVerification({ actionPlanId }: { actionPlanId: string }) {
  const [view, setView] = useState<ActionPlanMeasurementView | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function refresh() {
    setView(await getActionPlanMeasurement(actionPlanId));
  }

  useEffect(() => {
    refresh();
  }, [actionPlanId]);

  async function handleCreateBaseline() {
    setError(null);
    try {
      await createBaseline(actionPlanId);
      await refresh();
    } catch (err) {
      setError((err as Error).message);
    }
  }

  async function handleCreateMeasurement() {
    setError(null);
    try {
      await createSavingsMeasurement(actionPlanId);
      await refresh();
    } catch (err) {
      setError((err as Error).message);
    }
  }

  if (view === null) return <p>Carregando...</p>;

  const { baseline, savings_measurement: measurement } = view;

  return (
    <div>
      {error && <p role="alert">{error}</p>}

      <section>
        <h2>Linha de base</h2>
        {baseline ? (
          <dl>
            <dt>Método</dt><dd>{baseline.method}</dd>
            <dt>Período</dt><dd>{baseline.period_start} a {baseline.period_end}</dd>
            <dt>Consumo da linha de base</dt><dd>{baseline.baseline_consumption} {baseline.unit}</dd>
          </dl>
        ) : (
          <p>Nenhuma baseline registrada para este plano ainda.</p>
        )}
        <button type="button" onClick={handleCreateBaseline}>Registrar nova baseline</button>
      </section>

      <section>
        <h2>Ajuste</h2>
        <p>{measurement ? measurement.adjustment_label : "não ajustado"}</p>
        {measurement?.adjusted_baseline_consumption && (
          <p>Consumo da linha de base ajustado: {measurement.adjusted_baseline_consumption}</p>
        )}
      </section>

      <section>
        <h2>Economia</h2>
        {measurement ? (
          <div>
            <article>
              <h3>Estimada ({ESTIMATED_LABEL})</h3>
              <p>{measurement.estimated_savings}</p>
            </article>
            <article>
              <h3>Verificada</h3>
              {measurement.savings_type === "verified" ? (
                <p>{measurement.verified_savings}</p>
              ) : (
                <p>Disponível após o processo de verificação (M6-3)</p>
              )}
            </article>
          </div>
        ) : (
          <p>Nenhuma medição registrada para este plano ainda.</p>
        )}
        <button type="button" onClick={handleCreateMeasurement}>Registrar medição</button>
      </section>
    </div>
  );
}
```

**Step 4: Run test to verify it passes**
Run: `cd frontend && npx vitest run components/MeasurementVerification.test.tsx`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add MeasurementVerification component (tela 19)"`

---

### Task 30: `/action-plans/[id]/measurement` page — tela 19

**Files:**
- Create: `frontend/app/action-plans/[id]/measurement/page.tsx`
- Test: `frontend/app/action-plans/[id]/measurement/page.test.tsx`

**Step 1: Write the failing test**
```typescript
// frontend/app/action-plans/[id]/measurement/page.test.tsx
import { describe, it, expect, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import * as measurementsApi from "../../../../lib/measurements";
import MeasurementPage from "./page";

describe("MeasurementPage", () => {
  it("renders the MeasurementVerification component for the plan in the route params (tela 19)", async () => {
    vi.spyOn(measurementsApi, "getActionPlanMeasurement").mockResolvedValue({
      action_plan_id: "p1", baseline: null, savings_measurement: null,
    });
    render(<MeasurementPage params={{ id: "p1" }} />);
    expect(await screen.findByText(/nenhuma baseline/i)).toBeInTheDocument();
  });
});
```

**Step 2: Run test to verify it fails**
Run: `cd frontend && npx vitest run "app/action-plans/[id]/measurement/page.test.tsx"`
Expected: FAIL with `Cannot find module './page'`

**Step 3: Write minimal implementation**
```tsx
// frontend/app/action-plans/[id]/measurement/page.tsx
import { MeasurementVerification } from "../../../../components/MeasurementVerification";

export default function MeasurementPage({ params }: { params: { id: string } }) {
  return (
    <main>
      <h1>Medição e verificação</h1>
      <MeasurementVerification actionPlanId={params.id} />
    </main>
  );
}
```

**Step 4: Run test to verify it passes**
Run: `cd frontend && npx vitest run "app/action-plans/[id]/measurement/page.test.tsx"`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add /action-plans/[id]/measurement page (tela 19)"`

---

### Task 31: Link tela 19 from `ActionPlanTracker.tsx` (tela 18)

**Files:**
- Modify: `frontend/components/ActionPlanTracker.tsx`
- Test: `frontend/components/ActionPlanTracker.test.tsx`

**Step 1: Write the failing test**
```typescript
// frontend/components/ActionPlanTracker.test.tsx (append)
it("links to the tela-19 measurement page for a completed plan", async () => {
  vi.spyOn(actionPlansApi, "listActionPlans").mockResolvedValue({
    is_empty: false,
    action_plans: [{ ...PLANNED_PLAN, status: "completed", has_intervention_comparison: true }],
  });
  render(<ActionPlanTracker />);
  await waitFor(() => expect(screen.getByText("Trocar lampadas")).toBeInTheDocument());
  const link = screen.getByRole("link", { name: /medição e verificação/i });
  expect(link).toHaveAttribute("href", "/action-plans/p1/measurement");
});

it("does not link to tela 19 for a plan that is not completed yet", async () => {
  vi.spyOn(actionPlansApi, "listActionPlans").mockResolvedValue({
    is_empty: false, action_plans: [PLANNED_PLAN],
  });
  render(<ActionPlanTracker />);
  await waitFor(() => expect(screen.getByText("Trocar lampadas")).toBeInTheDocument());
  expect(screen.queryByRole("link", { name: /medição e verificação/i })).not.toBeInTheDocument();
});
```

**Step 2: Run test to verify it fails**
Run: `cd frontend && npx vitest run components/ActionPlanTracker.test.tsx`
Expected: FAIL — no such link exists yet.

**Step 3: Write minimal implementation**
```tsx
// frontend/components/ActionPlanTracker.tsx (add this import)
import Link from "next/link";
```
```tsx
// frontend/components/ActionPlanTracker.tsx (modify the table: add one more <th>/<td> column)
          <tr>
            <th>Título</th><th>Prazo</th><th>Status</th><th>Ações</th>
            <th>Comparação antes/depois</th><th>Medição e verificação</th>
          </tr>
        </thead>
        <tbody>
          {plans.map((p) => (
            <tr key={p.id}>
              {/* ...existing <td> cells unchanged... */}
              <td>
                {p.status === "completed" ? (
                  <Link href={`/action-plans/${p.id}/measurement`}>Medição e verificação</Link>
                ) : (
                  <span>Disponível após conclusão</span>
                )}
              </td>
            </tr>
          ))}
```

**Step 4: Run test to verify it passes**
Run: `cd frontend && npx vitest run components/ActionPlanTracker.test.tsx`
Expected: PASS (all tests in this file, including Fase 8's own pre-existing ones).

**Step 5: Commit**
`git commit -m "feat: link the tela-19 measurement page from ActionPlanTracker"`

---

# Part E — Wrap-up

### Task 32: Extend the tenancy isolation checklist for Fase 9

**Files:**
- Modify: `backend/tests/TENANCY_ISOLATION_CHECKLIST.md`

**Step 1-4:** N/A (documentation task).

**Step 5: Write the update**
```markdown
# backend/tests/TENANCY_ISOLATION_CHECKLIST.md (append)

## Fase 9 (Módulo 6 measurement & verification) coverage

Fase 9 adds two new tables, following the exact same pattern as every prior phase, plus one new
wrinkle (an append-only table with a second new table versioned against it):

- `baselines` — `tests/integration/test_rls_baselines.py` (two-org `tenant_scoped_session`
  isolation test, added alongside the RLS-enabling migration `0046_rls_baselines`), plus
  HTTP-level 404 tests across list/create in
  `tests/integration/test_baselines_route_cross_org_isolation.py`. **This table is also
  append-only** (M6-1: "baseline versionada, nunca sobrescrita silenciosamente") — migration
  `0047_baselines_append_only.py` `REVOKE`s `UPDATE`/`DELETE` and adds a rejection trigger at the
  database level, mirroring `0011_audit_logs_append_only.py` exactly, proven directly by
  `tests/integration/test_baselines_append_only.py`'s two tests (one `UPDATE`, one `DELETE`, both
  expected to raise). Any future append-only table should follow this same two-migration split
  (create+RLS, then a dedicated append-only migration) rather than trying to fold the `REVOKE`/
  trigger into the `CREATE TABLE` migration itself.
- `savings_measurements` — `tests/integration/test_rls_savings_measurements.py` (added alongside
  `0049_rls_savings_measurements`), plus HTTP-level 404 tests across create/list/the combined
  `measurement` view in `tests/integration/test_savings_measurements_route_cross_org_isolation.py`.
  This table is **not** append-only (unlike `baselines`) — the verification job legitimately
  `UPDATE`s a row in place (`savings_type: estimated -> verified`), proven directly by
  `tests/integration/test_run_savings_verification_job.py`, which is also this phase's own
  instance of the job-idempotency proof every prior phase's own job has required (Fase 8's
  overdue-job precedent): running the job twice against the same eligible row verifies it exactly
  once, never twice — obtained "for free" from the state-transition itself (`verified` no longer
  matches the job's own `WHERE savings_type = 'estimated'` clause on a second run), the same
  mechanism Fase 8's own job used, applied to a different table.
- `tests/integration/test_measurements_route_enforces_rls.py` — the GET-route RLS-wiring
  regression test, covering both `GET /action-plans/{id}/baselines` and
  `GET /action-plans/{id}/measurement`, following the precedent Fases 5/6/7/8 set (including
  their own carried-forward heads-up about the `Depends()`-binds-at-decoration-time vacuity risk —
  not re-litigated here).

Also note (specific to this phase, not a general rule change): `baselines` rows are also created
by a side effect of an *existing* route (`routes_action_plans.py::create_action_plan`, Task 17) —
RLS-isolated through the same `get_db_for_session` dependency that route already used before this
phase touched it, so no new isolation mechanism was introduced there, only a new write path
through an already-isolated one. Fase 10 and beyond must follow the exact same pattern for any new
table (one two-org `tenant_scoped_session` isolation test per new table, added in the same task as
its RLS-enabling migration, plus at least one HTTP-level 403/404 test for its primary read/write
routes), and should additionally note this phase's own append-only-table pattern
(`baselines`/`audit_logs`) as the template for any future table whose own acceptance criteria
require an immutable, versioned history rather than relying on application code alone to never
call `UPDATE`.
```

**Step 6: Commit**
`git commit -m "docs: extend tenancy isolation checklist with Fase 9 tables and job coverage"`

---

### Task 33: Final phase-advance verification pass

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
Expected: all tests pass, including every pure `test_analytics_baseline_calculation.py`/
`test_analytics_adjustment_factors.py`/`test_analytics_savings_calculation.py` test (no DB
touched), the verification-job idempotency test, the append-only `UPDATE`/`DELETE` rejection
tests, and every new `test_baselines_*`/`test_savings_measurements_*`/`test_measurement_*` route
test, with the migration chain ending at `0049` (criterion #1: every acceptance criterion backed
by an automated test in CI; criterion #2: no multi-tenant isolation test fails — see Task 32's
checklist entry for how this phase satisfies it for both new tables and its new job function).

**Step 2: Run the full frontend suite**
```bash
cd frontend && npm ci && npm test
```
Expected: all tests pass, including `MeasurementVerification`'s baseline/measurement-registration
action tests and `ActionPlanTracker`'s new tela-19 link tests (criterion #3: no screen has a
non-functional button — this phase introduces no stub buttons, and does not leave any from a
prior phase un-wired).

**Step 3: Confirm ADR coverage**
Run: `ls docs/decisions/` — expect `ADR-0001` through `ADR-0019` present, with `ADR-0018` (M6-2's
climate/production/occupancy adjustment scope boundary) and `ADR-0019` (M6-3's estimated→verified
transition rule, verification job timing, and execution model) covering this phase's two new
technical decisions; the baseline-auto-creation-as-route-extension decision (Assumption 5), the
IPMVP_A-only V1 scope (Assumption 11), and the permission-grant split (Assumption 13) are
documented in this plan's own Assumptions section rather than needing a separate ADR, per
`data-model.md` §1's no-reapproval-needed rule for additive, non-breaking judgment calls (the same
precedent Fase 8 itself used for its own equivalent judgment calls).

**Step 4: Confirm the migration chain**
Run: `cd backend && VOLTAI_DATABASE_URL=postgresql+asyncpg://voltai:voltai@localhost:5432/voltai alembic history`
Expected: the chain ends at `0049_rls_savings_measurements`, immediately after
`0048_create_savings_measurements`, ..., immediately after `0044_rls_notifications` (Fase 8's
final migration) — exactly five new migrations added by this phase, as stated in Assumption 17.

**Step 5: Confirm M6-1 through M6-3's acceptance criteria each have a direct automated test**
Run:
```bash
cd backend
pytest tests/integration/test_baselines_append_only.py -q -v
pytest tests/integration/test_baselines_create_route.py::test_create_baseline_twice_inserts_two_rows_never_overwriting_the_first -q -v
pytest tests/test_analytics_adjustment_factors.py -q -v
pytest tests/integration/test_savings_measurements_create_route.py -q -v
pytest tests/integration/test_run_savings_verification_job.py -q -v
```
Expected: all pass, directly proving — respectively — M6-1's "baseline versionada, nunca
sobrescrita silenciosamente" at the database level, M6-1's "nova baseline cria novo registro,
mantém histórico" at the route level, M6-2's "ajuste é opcional... quando ausente, sistema rotula
o resultado como 'não ajustado'" (paired with ADR-0018), M6-3's "cálculo de economia estimada...
determinístico a partir da baseline" with evidence/adjustment wired end to end, and M6-3's
"vira economia verificada (após período de comparação pós-intervenção)" (paired with ADR-0019),
closing Fase 8/ADR-0016's own forward reference.

**Step 6: Confirm tela 19 never sums estimated and verified into one number**
Run: `cd frontend && npx vitest run components/MeasurementVerification.test.tsx -q`
Expected: PASS, including the test that asserts both `"600.000"` figures (estimated and verified)
render as two separately-labeled values once `savings_type == "verified"`, never collapsed into a
single combined figure.

**Step 7:** No commit (verification-only task). If any check above fails, fix the specific task it
traces back to and re-run this task's steps — do not patch around it here.

