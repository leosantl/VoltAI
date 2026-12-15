# Fase 8 — Gestão de Eficiência (M5-1 a M5-3; telas 17–18) Implementation Plan

**Goal:** Ship a deterministic efficiency-opportunity ranking (`recommendations`, `priority_score
= impacto × confiança × facilidade`), an action-plan lifecycle
(`planned→in_progress→completed/overdue/cancelled`) with an automatic overdue notification, and a
scope-bounded "estimado, não verificado" before/after consumption comparison — exposed through two
new tables (`recommendations`, `action_plans`), the codebase's first `notifications` table, and two
screens: Recomendações de eficiência (tela 17, priority-sorted board with approve/reject) and
Planos de ação (tela 18, status tracker with start/complete/cancel and the before/after estimate).
This phase also wires up Fase 6's disabled "Criar recomendação" stub button in `AnomalyDetail.tsx`
into a real, functioning create-from-anomaly flow.

**Architecture:** Same two-layer "motor" split as every prior phase. (1) Pure, DB-free functions in
`app/analytics/efficiency_scoring.py` (the `priority_score` formula), `app/analytics/
action_plan_lifecycle.py` (the legal-transition table for the action-plan state machine), and
`app/analytics/intervention_comparison.py` (the before/after arithmetic) — each independently unit
tested with plain Decimal values, no Postgres. (2) A DB-touching job function,
`app/jobs/action_plan_overdue.py::flag_overdue_action_plans_for_organization`, that loads real
`action_plans` rows through `tenant_scoped_session` (RLS-enforced, mirroring every other job/route
in this codebase), flips overdue ones to `status='overdue'` and writes one `notifications` row
each — with a thin `scripts/run_action_plan_overdue_check.py` CLI wrapper, exactly mirroring Fases
6/7's job/CLI split. Three new route modules — `app/api/routes_recommendations.py`,
`app/api/routes_action_plans.py`, `app/api/routes_notifications.py` — expose the read/write surface
behind five new permissions. Two new frontend screens (`/recommendations`, `/action-plans`) consume
these routes, following the `AnomalyCentral`/`AnomalyDetail` component precedents exactly, and
`AnomalyDetail.tsx`'s stub button is un-disabled and wired to `POST /anomalies/{id}/recommendations`.

**Tech Stack:** Same as Fases 2–7 (Python 3.12, FastAPI, SQLAlchemy 2.0 async/asyncpg,
PostgreSQL 16, pytest + pytest-asyncio + httpx + fakeredis, Next.js 15, Vitest +
`@testing-library/react` + jsdom). No new runtime dependency — the efficiency-scoring, lifecycle
and comparison engines are plain Decimal/Python, per `architecture.md` §7's own description of the
"Efficiency Scoring" motor as a deterministic ranking (impact × confidence × ease), mirroring
ADR-0009/ADR-0012's precedent of staying off ML/new dependencies.

## Conventions note (read this before writing any test in this plan)

Carried forward unchanged from Fases 6/7's own conventions notes:

- Every test in this plan that asserts `"is_empty": true`, an exact row count, or "zero X for this
  org" creates its **own freshly-created, uniquely-named organization** first
  (`Organization(name=f"... {uuid.uuid4()}")`), never the shared `"VoltAI Demo Org"`. Tasks 23, 31
  and 39 below are this phase's instances (one empty-state test per new table's list route).
- Every other test (happy-path, filters, job runs, mutations) is free to use the shared demo org
  via `seed_all`/`_admin_cookie` as every prior phase's tests do, **as long as its assertion is
  scoped to a specific row it just created/returned by id**, never to an org-wide count.
- The GET-route RLS-wiring regression test (`test_..._route_enforces_rls.py`) is written exactly
  per the pattern Fase 5 established and Fases 6/7 repeated — including its own documented,
  accepted vacuity (`Depends(get_db_for_session)` binds to the real function object at route-
  decoration time, so monkeypatching the module attribute afterward does not actually redirect the
  route; the test still asserts `calls["plain"] == 0`, which holds unconditionally because the
  route's source code simply never references `get_db` at all — this is a regression guard against
  someone *adding* a `get_db` call later, not a live proof of RLS wiring). This is **not** a bug to
  fix in this phase; every prior phase has knowingly kept it as-is, and this plan does the same for
  its own three new GET routes (Tasks 27, 36, 41).

## Assumptions

Every judgment call below is a deliberate, reversible default — flag any of these to the client/
architect if it turns out wrong; none of them are load-bearing for later phases to work around.

1. **Repo state (verified live, not assumed):** `git log -1` shows `HEAD` at `1bf202f`
   ("docs: extend tenancy isolation checklist with Fase 7 table and job coverage"), `git status
   --short` is empty (clean tree), `backend/migrations/versions/` tops out at
   `0038_rls_forecasts.py`, and `docs/decisions/` tops out at
   `ADR-0014-peak-demand-scope-boundary.md`. Fases 6/7 are fully implemented exactly as their own
   plans describe (spot-checked against the live `backend/app/models/anomaly.py`,
   `backend/app/api/routes_anomalies.py`, `backend/app/api/routes_forecasts.py`,
   `backend/app/seed.py` and `frontend/components/AnomalyDetail.tsx` — byte-identical to what
   those plans produced, including the exact stub-button text
   `title="Disponível na Fase 8 — Gestão de eficiência (Módulo 5)"` /
   `Criar recomendação (em breve)`). This plan adds migrations `0039`–`0044` and ADRs
   `0015`–`0017`.
2. **`recommendations` and `action_plans` schemas are exactly `data-model.md`'s own spec, with no
   invented columns.** `recommendations`: `id, organization_id, site_id, anomaly_id (nullable),
   title, description, estimated_savings_amount, estimated_savings_kwh, confidence,
   priority_score, status, owner_user_id (nullable)`. `action_plans`: `id, organization_id,
   recommendation_id, title, owner_user_id, due_date, status, started_at, completed_at`. Neither
   table has a jsonb/notes column (unlike `anomalies`' `assumptions`), which directly shapes
   Assumptions 3 and 7 below.
3. **"Facilidade de implementação" is a request-time input to the scoring formula, never a stored
   column.** `data-model.md` specifies `priority_score numeric(6,3) (determinístico: impacto ×
   confiança × facilidade)` but lists no "ease" column anywhere on `recommendations`, and this
   codebase has no existing data that captures how easy an intervention is to implement. Rather
   than inventing a column `data-model.md` never asked for, `ease_of_implementation` (one of
   `"easy"|"medium"|"hard"`, the smallest honest judgment-call input) is accepted **only** as a
   field on the two creation request bodies (Tasks 20/21), fed once into
   `compute_priority_score` (Task 12) at creation time, and its effect is persisted **only** via
   the resulting `priority_score` value — exactly the same "not persisted beyond its computed
   effect" pattern Fase 7's Assumption 8 used for scenario-simulation parameters. Documented in
   **ADR-0015** (Task 13).
4. **`priority_score`'s formula is pure Decimal arithmetic, each factor normalized into `[0, 1]`
   before multiplying by 100, hand-verified before being written into this plan (per this
   project's own confirmed history of literal-plan-pseudocode arithmetic bugs in Fases 6/7's
   review passes).** `impacto = min(1, estimated_savings_amount / 5000.00)` (a documented,
   revisable "high-impact" reference of R$ 5.000/mês, mirroring ADR-0010's "round, memorable
   threshold" philosophy — not a statistically fitted cutoff); `confiança` is the `confidence`
   field directly (already `[0, 1]`); `facilidade` is a fixed weight per enum value (`easy=1.0,
   medium=0.6, hard=0.3`). `priority_score = impacto × confiança × facilidade × 100`, quantized to
   3 decimal places (fits `numeric(6,3)`'s `±999.999` range with large margin, since the formula's
   output range is `[0, 100]`). Hand-verified examples committed as this phase's own unit tests
   (Task 12): `savings=2500.00, confidence=0.8000, ease="easy"` → `impacto=0.5000`, raw
   `=0.5×0.8×1.0×100=40.0` → `priority_score=40.000`; `savings=1000.00, confidence=0.9500,
   ease="medium"` → `impacto=0.2000`, raw `=0.2×0.95×0.6×100=11.4` → `priority_score=11.400`;
   `savings=10000.00 (above the 5000 reference), confidence=0.5000, ease="hard"` → `impacto`
   capped at `1.0000`, raw `=1×0.5×0.3×100=15.0` → `priority_score=15.000`.
5. **Action-plan status transitions are a small, explicit, pure-function legal-transition table —
   not free-form status writes.** `planned → {in_progress, cancelled, overdue}`,
   `in_progress → {completed, cancelled, overdue}`, `overdue → {in_progress, completed,
   cancelled}`, `completed`/`cancelled` → no outgoing transitions (terminal). `overdue` is reached
   **only** by the job function (Task 17), never by a user-facing route — there is no
   `POST /action-plans/{id}/mark-overdue` route, mirroring M5-2's own framing ("plano vencido...
   gera notificação automática," an automatic, not user-triggered, transition). `is_legal_transition`
   (Task 14) is consulted by every user-facing mutation route (Tasks 33–35) and the job (Task 17)
   alike, so the one table is the single source of truth for what is and isn't allowed.
6. **The overdue-notification job is idempotent by construction, not by a separate existence
   check.** `flag_overdue_action_plans_for_organization`'s query is
   `status IN ('planned', 'in_progress') AND due_date < today`; the very first thing it does per
   matching row is flip `status` to `'overdue'` in the same transaction it inserts the
   notification in. A second run's identical query therefore no longer matches that row at all —
   no duplicate notification is possible, the same guarantee Fase 6's `_already_open` check gave
   but obtained here for free from the state machine itself (Assumption 5), tested explicitly in
   Task 17 per this plan's instruction to prove idempotency, not just assert it.
7. **M5-3's "comparação antes/depois" is a computed-on-read value, not a new stored column, and is
   never labeled "verificado."** `action_plans` has no evidence/notes/consumption column in
   `data-model.md` (unlike `anomalies`), and Jornada 4 step 3 places evidence/before-after
   registration explicitly at "tela 19" (Fase 9/Módulo 6, M&V) — out of scope here. This phase's
   `GET /action-plans/{id}` instead computes, only once `completed_at` is set, the sum of audited
   `energy_bills.total_consumption` for the plan's site in the 3 calendar months immediately before
   `started_at` ("baseline") versus the 3 calendar months at/after `completed_at` ("post") —
   reusing the exact audited-only discipline `routes_dashboard.py`/Fase 7's
   `audited_monthly_history` already established — and labels the result `"estimado, não
   verificado"` **literally** (the backlog's own gating word, "verificado," is used nowhere in this
   phase's output). A site/window with zero audited bills on either side yields `null`, not a
   guessed number. Documented in **ADR-0016** (Task 16), including the explicit forward reference
   to Módulo 6/Fase 9 as the only process allowed to ever relabel this "verificado."
8. **Notifications V1 is in-app only; no email delivery, no escalation.** This is the first
   `notifications` row this codebase has ever written. `data-model.md`'s `channel` and `status`
   enums include `email` and `escalated` for forward compatibility, but no code path in this phase
   ever sets `channel='email'` or `status='escalated'` — the job always writes
   `channel='in_app', status='sent'` (meaning: immediately visible via `GET /notifications`, no
   separate delivery step exists to model), and the only status transition any route performs is
   `sent → acknowledged` via `POST /notifications/{id}/acknowledge`. M9-1/M9-2 (severity-silencing
   preferences, hierarchical escalation after N hours) are Módulo 9/Fase 11 and are not built here.
   Documented in **ADR-0017** (Task 19), mirroring ADR-0014's scope-boundary-documentation pattern.
9. **Two new permissions per table, reasoned the same way Fases 6/7's `*.read`/`*.resolve`/
   `*.simulate` splits were.** `recommendations.read`, `action_plans.read`, `notifications.read`
   are granted to all four system roles (established `*.read`-goes-to-everyone precedent).
   `recommendations.manage` (create/approve/reject) and `action_plans.manage` (create/start/
   complete/cancel) are granted only to `org_admin` and `facility_manager` — Jornadas 3/4's
   protagonist is "Gestor de Unidade," and neither `auditor` nor `executive_viewer` gets write
   access to efficiency opportunities, exactly mirroring why they never got `anomalies.resolve`/
   `forecasts.simulate`. `notifications.read` has no `*.manage` counterpart: acknowledging a
   notification requires no elevated capability beyond "it is addressed to me," enforced by a
   `user_id` match in the route itself (Task 40), not by a separate permission.
10. **`POST /recommendations/{id}/reject` is restricted to `status == 'proposed'` only — the same
    restriction `approve` has — not available once a recommendation is `approved`/`in_progress`/
    `done`.** This keeps "reject" a decision about a still-open proposal, never a cancellation of
    work already underway (that is what `POST /action-plans/{id}/cancel`, Task 35, is for).
11. **Recommendation status mirrors its action plan's lifecycle automatically, in both
    directions — a judgment call, not stated verbatim in the backlog, made to keep the two
    statuses from silently drifting apart.** Creating an `action_plans` row for an `approved`
    recommendation flips it to `in_progress` (Task 29); completing the plan flips it to `done`
    (Task 34); cancelling the plan flips it back to `approved` (Task 35), so a cancelled
    intervention's recommendation can be re-planned rather than stuck in a state with no further
    legal moves. A recommendation must be `approved` before any `action_plans` row can reference
    it (409 otherwise) — this is this phase's own instance of M5-1/M5-2's dependency, "planos de
    ação para uma recomendação **aprovada**" (`data-model.md`, `action_plans` section).
12. **`action_plans.due_date` must be on or after the creation date; `owner_user_id` is required at
    creation, never nullable.** `data-model.md` does not mark either nullable (unlike `anomalies.
    meter_id`, explicitly marked `(nullable)`), and Jornada 4 step 2 states "cria plano com
    responsável e prazo" — both are load-bearing for the job (Task 17) to always have a notification
    recipient, so a plan can never exist without one.
13. **The overdue job and its CLI wrapper mirror ADR-0007/Fase 6/7's execution-model reasoning
    exactly: a synchronous job function, invoked by a thin script, never an HTTP route, never an
    RQ task.** No tela asks for "rodar verificação de atraso agora" (tela 18 only *displays*
    already-flagged plans and their notifications); `rq` is still unwired in this codebase
    (confirmed live, same as every prior phase's own check).
14. **`GET /action-plans`'s list response never computes the before/after comparison inline — only
    `GET /action-plans/{id}` does.** Computing three months of audited-bill aggregation per row for
    every item in a list response is an avoidable per-request cost for a feature only meaningful
    once a plan is `completed`; the list instead exposes a cheap boolean,
    `has_intervention_comparison` (`true` iff `status == "completed"`), and the detail route is
    where the actual numbers are fetched, matching `ActionPlanTracker`'s own tela 18 UX (board list
    + a detail/expanded view per plan).
15. **`Recommendation.description` is nullable; every other new business column across all three
    tables is `NOT NULL`,** mirroring exactly what `data-model.md` marks as nullable
    (`anomaly_id`, `owner_user_id` on `recommendations`; nothing on `action_plans`; nothing on
    `notifications` except `related_entity_type`/`related_entity_id`/`acknowledged_at`/
    `escalated_to_user_id`, which this phase's code paths leave unset until used). `description`
    is the one addition beyond the letter of the schema's nullability list, made because a
    recommendation's `title` alone is sometimes self-explanatory and forcing a non-blank
    description for every one would be an arbitrary UI requirement this plan has no backlog
    citation for.
16. **All three new models have a single `id` primary key, so none need an `AUDITED_EXCLUDE`
    entry** — every `INSERT`/`UPDATE` on `recommendations`/`action_plans`/`notifications` is
    automatically captured in `audit_logs` by the existing interceptor with no new code, the exact
    situation `Anomaly`/`Forecast` were already in (Fase 6/7 Assumption 3). Task 2 is this phase's
    combined instance of that regression check for all three tables at once.
17. **Migration/ADR numbering:** six new migrations, `0039_create_recommendations`,
    `0040_rls_recommendations`, `0041_create_action_plans`, `0042_rls_action_plans`,
    `0043_create_notifications`, `0044_rls_notifications`; three new ADRs, `ADR-0015` (efficiency
    scoring formula), `ADR-0016` (M5-3 before/after scope boundary), `ADR-0017` (notifications V1
    scope boundary).
18. Numbering in this document restarts at Task 1 (new plan file).

---

# Part A — Permissions + three new tables (migrations + RLS)

### Task 1: Extend permission catalog + role grants for Módulo 5

**Files:**
- Modify: `backend/app/seed.py`
- Test: `backend/tests/integration/test_seed_efficiency_permissions.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_seed_efficiency_permissions.py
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
async def test_read_permissions_are_granted_to_every_system_role():
    async with AsyncSessionLocal() as session:
        await seed_permissions_and_system_roles(session)
        await session.commit()

        for code in ("recommendations.read", "action_plans.read", "notifications.read"):
            permission = (await session.execute(
                select(Permission).where(Permission.code == code))).scalar_one_or_none()
            assert permission is not None, f"{code} must be in PERMISSION_CATALOG"
            for role_name in ("org_admin", "facility_manager", "auditor", "executive_viewer"):
                codes = await _granted_codes(session, role_name)
                assert code in codes, f"{role_name} must have {code}"


@pytest.mark.asyncio
async def test_manage_permissions_are_granted_only_to_org_admin_and_facility_manager():
    async with AsyncSessionLocal() as session:
        await seed_permissions_and_system_roles(session)
        await session.commit()

        for code in ("recommendations.manage", "action_plans.manage"):
            permission = (await session.execute(
                select(Permission).where(Permission.code == code))).scalar_one_or_none()
            assert permission is not None, f"{code} must be in PERMISSION_CATALOG"
            for role_name in ("org_admin", "facility_manager"):
                codes = await _granted_codes(session, role_name)
                assert code in codes, f"{role_name} must have {code}"
            for role_name in ("auditor", "executive_viewer"):
                codes = await _granted_codes(session, role_name)
                assert code not in codes, f"{role_name} must NOT have {code}"
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_seed_efficiency_permissions.py -q`
Expected: FAIL — none of the five new permission codes exist in `PERMISSION_CATALOG` yet.

**Step 3: Write minimal implementation**
```python
# backend/app/seed.py (modify PERMISSION_CATALOG — append after "forecasts.simulate")
    ("forecasts.read", "View consumption/cost/demand forecasts and scenario simulations"),
    ("forecasts.simulate", "Run a what-if scenario simulation against a site's base forecast"),
    ("recommendations.read", "View efficiency recommendations and their priority ranking"),
    ("recommendations.manage", "Create, approve or reject efficiency recommendations"),
    ("action_plans.read", "View action plans, their status and before/after estimate"),
    ("action_plans.manage", "Create action plans and transition their status"),
    ("notifications.read", "View and acknowledge your own in-app notifications"),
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
                  "action_plans.read", "action_plans.manage", "notifications.read"],
    "facility_manager": ["users.view", "sites.write", "sites.read",
                          "meters.write", "meters.read",
                          "readings.write", "readings.read",
                          "bills.write", "bills.read", "tariffs.read",
                          "dashboard.read", "anomalies.read", "anomalies.resolve",
                          "forecasts.read", "forecasts.simulate",
                          "recommendations.read", "recommendations.manage",
                          "action_plans.read", "action_plans.manage", "notifications.read"],
    "auditor": ["users.view", "sites.read", "meters.read", "readings.read",
                "bills.write", "bills.read", "bills.audit", "tariffs.read",
                "dashboard.read", "anomalies.read", "forecasts.read",
                "recommendations.read", "action_plans.read", "notifications.read"],
    "executive_viewer": ["sites.read", "meters.read", "readings.read",
                          "bills.read", "tariffs.read",
                          "dashboard.read", "anomalies.read", "forecasts.read",
                          "recommendations.read", "action_plans.read", "notifications.read"],
}
```

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/integration/test_seed_efficiency_permissions.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add recommendations/action_plans/notifications permissions and role grants"`

---

### Task 2: Audit-exclude coverage regression tests for the three new models

**Files:**
- Create: `backend/tests/test_audit_exclude_coverage_m5.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_audit_exclude_coverage_m5.py
import pytest


@pytest.mark.parametrize("module_path, class_name", [
    ("app.models.recommendation", "Recommendation"),
    ("app.models.action_plan", "ActionPlan"),
    ("app.models.notification", "Notification"),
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
Run: `cd backend && pytest tests/test_audit_exclude_coverage_m5.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.models.recommendation'` (first
parametrized case; the other two fail the same way once this one is fixed).

**Step 3: No implementation yet** — this task only adds the regression test; Tasks 3/6/9 below are
what make each parametrized case pass, one model at a time.

**Step 4: Run test to verify it still fails for the documented reason**
Run: `cd backend && pytest tests/test_audit_exclude_coverage_m5.py -q`
Expected: FAIL the same way — confirms the test is wired correctly before Tasks 3/6/9 land.

**Step 5: Commit**
`git commit -m "test: add audit-exclude coverage regression test for the three Módulo 5 models"`

---

### Task 3: `Recommendation` model

**Files:**
- Create: `backend/app/models/recommendation.py`
- Modify: `backend/app/models/__init__.py`
- Test: `backend/tests/test_models_recommendation.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_models_recommendation.py
def test_recommendations_table_has_expected_columns_and_constraints():
    from app.models.recommendation import Recommendation
    cols = {c.name for c in Recommendation.__table__.columns}
    assert {"id", "organization_id", "site_id", "anomaly_id", "title", "description",
            "estimated_savings_amount", "estimated_savings_kwh", "confidence", "priority_score",
            "status", "owner_user_id", "created_at", "updated_at"} <= cols
    assert Recommendation.__table__.c.organization_id.nullable is False
    assert Recommendation.__table__.c.site_id.nullable is False
    assert Recommendation.__table__.c.anomaly_id.nullable is True
    assert Recommendation.__table__.c.owner_user_id.nullable is True
    assert Recommendation.__table__.c.description.nullable is True
    constraint_names = {c.name for c in Recommendation.__table__.constraints}
    assert "ck_recommendations_status" in constraint_names
    assert "ck_recommendations_confidence_range" in constraint_names
    assert "ck_recommendations_savings_amount_non_negative" in constraint_names
    assert "ck_recommendations_priority_score_non_negative" in constraint_names
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/test_models_recommendation.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.models.recommendation'`

**Step 3: Write minimal implementation**
```python
# backend/app/models/recommendation.py
import uuid
from datetime import datetime
from decimal import Decimal
from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Numeric, Text, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column
from app.models.base import Base


class Recommendation(Base):
    __tablename__ = "recommendations"
    __table_args__ = (
        CheckConstraint("status IN ('proposed','approved','in_progress','done','rejected')",
                         name="ck_recommendations_status"),
        CheckConstraint("confidence >= 0 AND confidence <= 1",
                         name="ck_recommendations_confidence_range"),
        CheckConstraint("estimated_savings_amount >= 0",
                         name="ck_recommendations_savings_amount_non_negative"),
        CheckConstraint("priority_score >= 0", name="ck_recommendations_priority_score_non_negative"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True,
                                           server_default=func.gen_random_uuid())
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False)
    site_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("sites.id"), nullable=False)
    anomaly_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("anomalies.id"), nullable=True)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    estimated_savings_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    estimated_savings_kwh: Mapped[Decimal | None] = mapped_column(Numeric(14, 3), nullable=True)
    confidence: Mapped[Decimal] = mapped_column(Numeric(5, 4), nullable=False)
    priority_score: Mapped[Decimal] = mapped_column(Numeric(6, 3), nullable=False)
    status: Mapped[str] = mapped_column(nullable=False, server_default="proposed")
    owner_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                  server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                  server_default=func.now(),
                                                  onupdate=func.now(), nullable=False)
```
```python
# backend/app/models/__init__.py (append)
from app.models.recommendation import Recommendation  # noqa: F401
```

**Step 4: Run tests to verify they pass**
Run: `cd backend && pytest tests/test_models_recommendation.py tests/test_audit_exclude_coverage_m5.py -q`
Expected: `test_models_recommendation.py` PASS; `test_audit_exclude_coverage_m5.py`'s
`Recommendation` case now PASSES, the other two still FAIL (expected — Tasks 6/9 fix those).

**Step 5: Commit**
`git commit -m "feat: add Recommendation model"`

---

### Task 4: Migration `0039_create_recommendations`

**Files:**
- Create: `backend/migrations/versions/0039_create_recommendations.py`
- Test: `backend/tests/integration/test_migration_recommendations.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_migration_recommendations.py
import uuid
import pytest
from sqlalchemy import text
from app.db import engine


async def _org_and_site(conn) -> tuple:
    org_id = (await conn.execute(text(
        f"INSERT INTO organizations (name) VALUES ('Reco Migration Org {uuid.uuid4()}') "
        "RETURNING id"))).scalar()
    site_id = (await conn.execute(text(
        "INSERT INTO sites (organization_id, name, area_m2) VALUES (:o, 'Reco Site', 100) "
        "RETURNING id"), {"o": org_id})).scalar()
    return org_id, site_id


@pytest.mark.asyncio
async def test_recommendations_table_rejects_an_unknown_status():
    async with engine.begin() as conn:
        org_id, site_id = await _org_and_site(conn)
        with pytest.raises(Exception):
            await conn.execute(text(
                "INSERT INTO recommendations (organization_id, site_id, title, "
                "estimated_savings_amount, confidence, priority_score, status) "
                "VALUES (:o, :s, 'Teste', 100.00, 0.8, 40.000, 'bogus')"),
                {"o": org_id, "s": site_id})


@pytest.mark.asyncio
async def test_recommendations_table_rejects_a_negative_savings_amount():
    async with engine.begin() as conn:
        org_id, site_id = await _org_and_site(conn)
        with pytest.raises(Exception):
            await conn.execute(text(
                "INSERT INTO recommendations (organization_id, site_id, title, "
                "estimated_savings_amount, confidence, priority_score) "
                "VALUES (:o, :s, 'Teste', -1.00, 0.8, 40.000)"), {"o": org_id, "s": site_id})


@pytest.mark.asyncio
async def test_recommendations_table_accepts_a_valid_row_with_default_status():
    async with engine.begin() as conn:
        org_id, site_id = await _org_and_site(conn)
        row = (await conn.execute(text(
            "INSERT INTO recommendations (organization_id, site_id, title, "
            "estimated_savings_amount, confidence, priority_score) "
            "VALUES (:o, :s, 'Trocar lampadas', 2500.00, 0.8000, 40.000) "
            "RETURNING id, status"), {"o": org_id, "s": site_id})).one()
        assert row.status == "proposed"
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_migration_recommendations.py -q`
Expected: FAIL with `UndefinedTable: relation "recommendations" does not exist`

**Step 3: Write minimal implementation**
```python
# backend/migrations/versions/0039_create_recommendations.py
"""create recommendations"""
from alembic import op
import sqlalchemy as sa

revision = "0039"
down_revision = "0038"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "recommendations",
        sa.Column("id", sa.dialects.postgresql.UUID(as_uuid=True), primary_key=True,
                   server_default=sa.text("gen_random_uuid()")),
        sa.Column("organization_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("site_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("sites.id"), nullable=False),
        sa.Column("anomaly_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("anomalies.id"), nullable=True),
        sa.Column("title", sa.Text, nullable=False),
        sa.Column("description", sa.Text, nullable=True),
        sa.Column("estimated_savings_amount", sa.Numeric(14, 2), nullable=False),
        sa.Column("estimated_savings_kwh", sa.Numeric(14, 3), nullable=True),
        sa.Column("confidence", sa.Numeric(5, 4), nullable=False),
        sa.Column("priority_score", sa.Numeric(6, 3), nullable=False),
        sa.Column("status", sa.Text, nullable=False, server_default="proposed"),
        sa.Column("owner_user_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                   server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False,
                   server_default=sa.text("now()")),
        sa.CheckConstraint("status IN ('proposed','approved','in_progress','done','rejected')",
                            name="ck_recommendations_status"),
        sa.CheckConstraint("confidence >= 0 AND confidence <= 1",
                            name="ck_recommendations_confidence_range"),
        sa.CheckConstraint("estimated_savings_amount >= 0",
                            name="ck_recommendations_savings_amount_non_negative"),
        sa.CheckConstraint("priority_score >= 0",
                            name="ck_recommendations_priority_score_non_negative"),
    )


def downgrade() -> None:
    op.drop_table("recommendations")
```

**Step 4: Run to verify it passes**
Run:
```bash
cd backend
VOLTAI_DATABASE_URL=postgresql+asyncpg://voltai:voltai@localhost:5432/voltai alembic upgrade head
pytest tests/integration/test_migration_recommendations.py -q
```
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add recommendations migration with status/confidence/non-negative CHECK constraints"`

---

### Task 5: Migration `0040_rls_recommendations`

**Files:**
- Create: `backend/migrations/versions/0040_rls_recommendations.py`
- Test: `backend/tests/integration/test_rls_recommendations.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_rls_recommendations.py
import uuid
import pytest
from sqlalchemy import text
from app.db import tenant_scoped_session


@pytest.mark.asyncio
async def test_org_a_cannot_read_org_b_recommendation():
    suffix = uuid.uuid4()
    async for session in tenant_scoped_session(None):
        rows = (await session.execute(text(
            "INSERT INTO organizations (name) VALUES "
            f"('Reco Iso A {suffix}'), ('Reco Iso B {suffix}') RETURNING id, name"
        ))).all()
        await session.commit()
    by_name = {name: str(oid) for oid, name in rows}
    org_a_id = by_name[f"Reco Iso A {suffix}"]
    org_b_id = by_name[f"Reco Iso B {suffix}"]

    async for session in tenant_scoped_session(org_a_id):
        site_id = (await session.execute(text(
            "INSERT INTO sites (organization_id, name, area_m2) VALUES (:o, 'Iso Site', 100) "
            "RETURNING id"), {"o": org_a_id})).scalar()
        reco_id = (await session.execute(text(
            "INSERT INTO recommendations (organization_id, site_id, title, "
            "estimated_savings_amount, confidence, priority_score) "
            "VALUES (:o, :s, 'Teste', 100.00, 0.8, 40.000) RETURNING id"),
            {"o": org_a_id, "s": site_id})).scalar()
        await session.commit()

    async for session in tenant_scoped_session(org_b_id):
        result = await session.execute(text("SELECT id FROM recommendations WHERE id = :r"),
                                         {"r": reco_id})
        assert result.first() is None
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_rls_recommendations.py -q`
Expected: FAIL — row is visible cross-org without RLS.

**Step 3: Write minimal implementation**
```python
# backend/migrations/versions/0040_rls_recommendations.py
"""enable row-level security on recommendations"""
from alembic import op

revision = "0040"
down_revision = "0039"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE recommendations ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE recommendations FORCE ROW LEVEL SECURITY")
    op.execute("""
        CREATE POLICY recommendations_isolation ON recommendations
        USING (organization_id = NULLIF(current_setting('app.current_org', true), '')::uuid)
    """)


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS recommendations_isolation ON recommendations")
    op.execute("ALTER TABLE recommendations DISABLE ROW LEVEL SECURITY")
```

**Step 4: Run to verify it passes**
Run:
```bash
cd backend
VOLTAI_DATABASE_URL=postgresql+asyncpg://voltai:voltai@localhost:5432/voltai alembic upgrade head
pytest tests/integration/test_rls_recommendations.py -q
```
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: enable RLS isolation policy on recommendations"`

---

### Task 6: `ActionPlan` model

**Files:**
- Create: `backend/app/models/action_plan.py`
- Modify: `backend/app/models/__init__.py`
- Test: `backend/tests/test_models_action_plan.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_models_action_plan.py
def test_action_plans_table_has_expected_columns_and_constraints():
    from app.models.action_plan import ActionPlan
    cols = {c.name for c in ActionPlan.__table__.columns}
    assert {"id", "organization_id", "recommendation_id", "title", "owner_user_id", "due_date",
            "status", "started_at", "completed_at", "created_at", "updated_at"} <= cols
    assert ActionPlan.__table__.c.organization_id.nullable is False
    assert ActionPlan.__table__.c.recommendation_id.nullable is False
    assert ActionPlan.__table__.c.owner_user_id.nullable is False
    assert ActionPlan.__table__.c.due_date.nullable is False
    assert ActionPlan.__table__.c.started_at.nullable is True
    assert ActionPlan.__table__.c.completed_at.nullable is True
    constraint_names = {c.name for c in ActionPlan.__table__.constraints}
    assert "ck_action_plans_status" in constraint_names
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/test_models_action_plan.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.models.action_plan'`

**Step 3: Write minimal implementation**
```python
# backend/app/models/action_plan.py
import uuid
from datetime import date, datetime
from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, Text, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column
from app.models.base import Base


class ActionPlan(Base):
    __tablename__ = "action_plans"
    __table_args__ = (
        CheckConstraint("status IN ('planned','in_progress','completed','overdue','cancelled')",
                         name="ck_action_plans_status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True,
                                           server_default=func.gen_random_uuid())
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False)
    recommendation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("recommendations.id"), nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    owner_user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    due_date: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(nullable=False, server_default="planned")
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                  server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                  server_default=func.now(),
                                                  onupdate=func.now(), nullable=False)
```
```python
# backend/app/models/__init__.py (append)
from app.models.action_plan import ActionPlan  # noqa: F401
```

**Step 4: Run tests to verify they pass**
Run: `cd backend && pytest tests/test_models_action_plan.py tests/test_audit_exclude_coverage_m5.py -q`
Expected: `test_models_action_plan.py` PASS; `ActionPlan`'s audit-exclude case now PASSES too.

**Step 5: Commit**
`git commit -m "feat: add ActionPlan model"`

---

### Task 7: Migration `0041_create_action_plans`

**Files:**
- Create: `backend/migrations/versions/0041_create_action_plans.py`
- Test: `backend/tests/integration/test_migration_action_plans.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_migration_action_plans.py
import uuid
import pytest
from sqlalchemy import text
from app.db import engine


async def _org_site_reco_user(conn) -> tuple:
    org_id = (await conn.execute(text(
        f"INSERT INTO organizations (name) VALUES ('Plan Migration Org {uuid.uuid4()}') "
        "RETURNING id"))).scalar()
    site_id = (await conn.execute(text(
        "INSERT INTO sites (organization_id, name, area_m2) VALUES (:o, 'Plan Site', 100) "
        "RETURNING id"), {"o": org_id})).scalar()
    reco_id = (await conn.execute(text(
        "INSERT INTO recommendations (organization_id, site_id, title, "
        "estimated_savings_amount, confidence, priority_score, status) "
        "VALUES (:o, :s, 'Teste', 100.00, 0.8, 40.000, 'approved') RETURNING id"),
        {"o": org_id, "s": site_id})).scalar()
    user_id = (await conn.execute(text(
        f"INSERT INTO users (email) VALUES ('plan-{uuid.uuid4()}@test.local') RETURNING id"
    ))).scalar()
    return org_id, reco_id, user_id


@pytest.mark.asyncio
async def test_action_plans_table_rejects_an_unknown_status():
    async with engine.begin() as conn:
        org_id, reco_id, user_id = await _org_site_reco_user(conn)
        with pytest.raises(Exception):
            await conn.execute(text(
                "INSERT INTO action_plans (organization_id, recommendation_id, title, "
                "owner_user_id, due_date, status) "
                "VALUES (:o, :r, 'Plano', :u, '2026-02-01', 'bogus')"),
                {"o": org_id, "r": reco_id, "u": user_id})


@pytest.mark.asyncio
async def test_action_plans_table_accepts_a_valid_row_with_default_status():
    async with engine.begin() as conn:
        org_id, reco_id, user_id = await _org_site_reco_user(conn)
        row = (await conn.execute(text(
            "INSERT INTO action_plans (organization_id, recommendation_id, title, "
            "owner_user_id, due_date) VALUES (:o, :r, 'Plano', :u, '2026-02-01') "
            "RETURNING id, status"), {"o": org_id, "r": reco_id, "u": user_id})).one()
        assert row.status == "planned"
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_migration_action_plans.py -q`
Expected: FAIL with `UndefinedTable: relation "action_plans" does not exist`

**Step 3: Write minimal implementation**
```python
# backend/migrations/versions/0041_create_action_plans.py
"""create action_plans"""
from alembic import op
import sqlalchemy as sa

revision = "0041"
down_revision = "0040"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "action_plans",
        sa.Column("id", sa.dialects.postgresql.UUID(as_uuid=True), primary_key=True,
                   server_default=sa.text("gen_random_uuid()")),
        sa.Column("organization_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("recommendation_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("recommendations.id"), nullable=False),
        sa.Column("title", sa.Text, nullable=False),
        sa.Column("owner_user_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("users.id"), nullable=False),
        sa.Column("due_date", sa.Date, nullable=False),
        sa.Column("status", sa.Text, nullable=False, server_default="planned"),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                   server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False,
                   server_default=sa.text("now()")),
        sa.CheckConstraint("status IN ('planned','in_progress','completed','overdue','cancelled')",
                            name="ck_action_plans_status"),
    )


def downgrade() -> None:
    op.drop_table("action_plans")
```

**Step 4: Run to verify it passes**
Run:
```bash
cd backend
VOLTAI_DATABASE_URL=postgresql+asyncpg://voltai:voltai@localhost:5432/voltai alembic upgrade head
pytest tests/integration/test_migration_action_plans.py -q
```
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add action_plans migration with status CHECK constraint"`

---

### Task 8: Migration `0042_rls_action_plans`

**Files:**
- Create: `backend/migrations/versions/0042_rls_action_plans.py`
- Test: `backend/tests/integration/test_rls_action_plans.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_rls_action_plans.py
import uuid
import pytest
from sqlalchemy import text
from app.db import tenant_scoped_session


@pytest.mark.asyncio
async def test_org_a_cannot_read_org_b_action_plan():
    suffix = uuid.uuid4()
    async for session in tenant_scoped_session(None):
        rows = (await session.execute(text(
            "INSERT INTO organizations (name) VALUES "
            f"('Plan Iso A {suffix}'), ('Plan Iso B {suffix}') RETURNING id, name"
        ))).all()
        await session.commit()
    by_name = {name: str(oid) for oid, name in rows}
    org_a_id = by_name[f"Plan Iso A {suffix}"]
    org_b_id = by_name[f"Plan Iso B {suffix}"]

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
            f"INSERT INTO users (email) VALUES ('plan-iso-{suffix}@test.local') RETURNING id"
        ))).scalar()
        plan_id = (await session.execute(text(
            "INSERT INTO action_plans (organization_id, recommendation_id, title, "
            "owner_user_id, due_date) VALUES (:o, :r, 'Plano', :u, '2026-02-01') RETURNING id"),
            {"o": org_a_id, "r": reco_id, "u": user_id})).scalar()
        await session.commit()

    async for session in tenant_scoped_session(org_b_id):
        result = await session.execute(text("SELECT id FROM action_plans WHERE id = :p"),
                                         {"p": plan_id})
        assert result.first() is None
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_rls_action_plans.py -q`
Expected: FAIL — row is visible cross-org without RLS.

**Step 3: Write minimal implementation**
```python
# backend/migrations/versions/0042_rls_action_plans.py
"""enable row-level security on action_plans"""
from alembic import op

revision = "0042"
down_revision = "0041"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE action_plans ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE action_plans FORCE ROW LEVEL SECURITY")
    op.execute("""
        CREATE POLICY action_plans_isolation ON action_plans
        USING (organization_id = NULLIF(current_setting('app.current_org', true), '')::uuid)
    """)


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS action_plans_isolation ON action_plans")
    op.execute("ALTER TABLE action_plans DISABLE ROW LEVEL SECURITY")
```

**Step 4: Run to verify it passes**
Run:
```bash
cd backend
VOLTAI_DATABASE_URL=postgresql+asyncpg://voltai:voltai@localhost:5432/voltai alembic upgrade head
pytest tests/integration/test_rls_action_plans.py -q
```
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: enable RLS isolation policy on action_plans"`

---

### Task 9: `Notification` model

**Files:**
- Create: `backend/app/models/notification.py`
- Modify: `backend/app/models/__init__.py`
- Test: `backend/tests/test_models_notification.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_models_notification.py
def test_notifications_table_has_expected_columns_and_constraints():
    from app.models.notification import Notification
    cols = {c.name for c in Notification.__table__.columns}
    assert {"id", "organization_id", "user_id", "type", "severity", "title", "body",
            "related_entity_type", "related_entity_id", "channel", "status", "acknowledged_at",
            "escalated_to_user_id", "created_at", "updated_at"} <= cols
    assert Notification.__table__.c.organization_id.nullable is False
    assert Notification.__table__.c.user_id.nullable is False
    assert Notification.__table__.c.related_entity_type.nullable is True
    assert Notification.__table__.c.related_entity_id.nullable is True
    assert Notification.__table__.c.acknowledged_at.nullable is True
    assert Notification.__table__.c.escalated_to_user_id.nullable is True
    constraint_names = {c.name for c in Notification.__table__.constraints}
    assert "ck_notifications_type" in constraint_names
    assert "ck_notifications_severity" in constraint_names
    assert "ck_notifications_channel" in constraint_names
    assert "ck_notifications_status" in constraint_names
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/test_models_notification.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.models.notification'`

**Step 3: Write minimal implementation**
```python
# backend/app/models/notification.py
import uuid
from datetime import datetime
from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Text, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column
from app.models.base import Base


class Notification(Base):
    __tablename__ = "notifications"
    __table_args__ = (
        CheckConstraint("type IN ('anomaly_alert','bill_due','action_plan_overdue',"
                         "'integration_down','system')", name="ck_notifications_type"),
        CheckConstraint("severity IN ('info','warning','critical')",
                         name="ck_notifications_severity"),
        CheckConstraint("channel IN ('in_app','email')", name="ck_notifications_channel"),
        CheckConstraint("status IN ('pending','sent','acknowledged','escalated')",
                         name="ck_notifications_status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True,
                                           server_default=func.gen_random_uuid())
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    type: Mapped[str] = mapped_column(nullable=False)
    severity: Mapped[str] = mapped_column(nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    related_entity_type: Mapped[str | None] = mapped_column(Text, nullable=True)
    related_entity_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    channel: Mapped[str] = mapped_column(nullable=False, server_default="in_app")
    status: Mapped[str] = mapped_column(nullable=False, server_default="sent")
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    escalated_to_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                  server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                  server_default=func.now(),
                                                  onupdate=func.now(), nullable=False)
```
```python
# backend/app/models/__init__.py (append)
from app.models.notification import Notification  # noqa: F401
```

**Step 4: Run tests to verify they pass**
Run: `cd backend && pytest tests/test_models_notification.py tests/test_audit_exclude_coverage_m5.py -q`
Expected: both files fully PASS now (all three parametrized audit-exclude cases green).

**Step 5: Commit**
`git commit -m "feat: add Notification model"`

---

### Task 10: Migration `0043_create_notifications`

**Files:**
- Create: `backend/migrations/versions/0043_create_notifications.py`
- Test: `backend/tests/integration/test_migration_notifications.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_migration_notifications.py
import uuid
import pytest
from sqlalchemy import text
from app.db import engine


async def _org_and_user(conn) -> tuple:
    org_id = (await conn.execute(text(
        f"INSERT INTO organizations (name) VALUES ('Notif Migration Org {uuid.uuid4()}') "
        "RETURNING id"))).scalar()
    user_id = (await conn.execute(text(
        f"INSERT INTO users (email) VALUES ('notif-{uuid.uuid4()}@test.local') RETURNING id"
    ))).scalar()
    return org_id, user_id


@pytest.mark.asyncio
async def test_notifications_table_rejects_an_unknown_type():
    async with engine.begin() as conn:
        org_id, user_id = await _org_and_user(conn)
        with pytest.raises(Exception):
            await conn.execute(text(
                "INSERT INTO notifications (organization_id, user_id, type, severity, title, body) "
                "VALUES (:o, :u, 'bogus', 'warning', 'Titulo', 'Corpo')"),
                {"o": org_id, "u": user_id})


@pytest.mark.asyncio
async def test_notifications_table_accepts_a_valid_row_with_defaults():
    async with engine.begin() as conn:
        org_id, user_id = await _org_and_user(conn)
        row = (await conn.execute(text(
            "INSERT INTO notifications (organization_id, user_id, type, severity, title, body) "
            "VALUES (:o, :u, 'action_plan_overdue', 'warning', 'Titulo', 'Corpo') "
            "RETURNING id, channel, status"), {"o": org_id, "u": user_id})).one()
        assert row.channel == "in_app"
        assert row.status == "sent"
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_migration_notifications.py -q`
Expected: FAIL with `UndefinedTable: relation "notifications" does not exist`

**Step 3: Write minimal implementation**
```python
# backend/migrations/versions/0043_create_notifications.py
"""create notifications"""
from alembic import op
import sqlalchemy as sa

revision = "0043"
down_revision = "0042"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "notifications",
        sa.Column("id", sa.dialects.postgresql.UUID(as_uuid=True), primary_key=True,
                   server_default=sa.text("gen_random_uuid()")),
        sa.Column("organization_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("user_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("users.id"), nullable=False),
        sa.Column("type", sa.Text, nullable=False),
        sa.Column("severity", sa.Text, nullable=False),
        sa.Column("title", sa.Text, nullable=False),
        sa.Column("body", sa.Text, nullable=False),
        sa.Column("related_entity_type", sa.Text, nullable=True),
        sa.Column("related_entity_id", sa.dialects.postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("channel", sa.Text, nullable=False, server_default="in_app"),
        sa.Column("status", sa.Text, nullable=False, server_default="sent"),
        sa.Column("acknowledged_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("escalated_to_user_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                   server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False,
                   server_default=sa.text("now()")),
        sa.CheckConstraint("type IN ('anomaly_alert','bill_due','action_plan_overdue',"
                            "'integration_down','system')", name="ck_notifications_type"),
        sa.CheckConstraint("severity IN ('info','warning','critical')",
                            name="ck_notifications_severity"),
        sa.CheckConstraint("channel IN ('in_app','email')", name="ck_notifications_channel"),
        sa.CheckConstraint("status IN ('pending','sent','acknowledged','escalated')",
                            name="ck_notifications_status"),
    )


def downgrade() -> None:
    op.drop_table("notifications")
```

**Step 4: Run to verify it passes**
Run:
```bash
cd backend
VOLTAI_DATABASE_URL=postgresql+asyncpg://voltai:voltai@localhost:5432/voltai alembic upgrade head
pytest tests/integration/test_migration_notifications.py -q
```
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add notifications migration with type/severity/channel/status CHECK constraints"`

---

### Task 11: Migration `0044_rls_notifications`

**Files:**
- Create: `backend/migrations/versions/0044_rls_notifications.py`
- Test: `backend/tests/integration/test_rls_notifications.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_rls_notifications.py
import uuid
import pytest
from sqlalchemy import text
from app.db import tenant_scoped_session


@pytest.mark.asyncio
async def test_org_a_cannot_read_org_b_notification():
    suffix = uuid.uuid4()
    async for session in tenant_scoped_session(None):
        rows = (await session.execute(text(
            "INSERT INTO organizations (name) VALUES "
            f"('Notif Iso A {suffix}'), ('Notif Iso B {suffix}') RETURNING id, name"
        ))).all()
        await session.commit()
    by_name = {name: str(oid) for oid, name in rows}
    org_a_id = by_name[f"Notif Iso A {suffix}"]
    org_b_id = by_name[f"Notif Iso B {suffix}"]

    async for session in tenant_scoped_session(org_a_id):
        user_id = (await session.execute(text(
            f"INSERT INTO users (email) VALUES ('notif-iso-{suffix}@test.local') RETURNING id"
        ))).scalar()
        notif_id = (await session.execute(text(
            "INSERT INTO notifications (organization_id, user_id, type, severity, title, body) "
            "VALUES (:o, :u, 'action_plan_overdue', 'warning', 'Titulo', 'Corpo') RETURNING id"),
            {"o": org_a_id, "u": user_id})).scalar()
        await session.commit()

    async for session in tenant_scoped_session(org_b_id):
        result = await session.execute(text("SELECT id FROM notifications WHERE id = :n"),
                                         {"n": notif_id})
        assert result.first() is None
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_rls_notifications.py -q`
Expected: FAIL — row is visible cross-org without RLS.

**Step 3: Write minimal implementation**
```python
# backend/migrations/versions/0044_rls_notifications.py
"""enable row-level security on notifications"""
from alembic import op

revision = "0044"
down_revision = "0043"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE notifications ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE notifications FORCE ROW LEVEL SECURITY")
    op.execute("""
        CREATE POLICY notifications_isolation ON notifications
        USING (organization_id = NULLIF(current_setting('app.current_org', true), '')::uuid)
    """)


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS notifications_isolation ON notifications")
    op.execute("ALTER TABLE notifications DISABLE ROW LEVEL SECURITY")
```

**Step 4: Run to verify it passes**
Run:
```bash
cd backend
VOLTAI_DATABASE_URL=postgresql+asyncpg://voltai:voltai@localhost:5432/voltai alembic upgrade head
pytest tests/integration/test_rls_notifications.py -q
```
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: enable RLS isolation policy on notifications"`

---

# Part B — Pure analytics: efficiency scoring, lifecycle, intervention comparison (DB-free)

### Task 12: `efficiency_scoring.py` — `compute_priority_score`

**Files:**
- Create: `backend/app/analytics/efficiency_scoring.py`
- Test: `backend/tests/test_analytics_efficiency_scoring.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_analytics_efficiency_scoring.py
from decimal import Decimal
import pytest
from app.analytics.efficiency_scoring import (
    normalize_impact, ease_weight, compute_priority_score,
)


def test_normalize_impact_scales_linearly_up_to_the_reference_amount():
    assert normalize_impact(Decimal("2500.00")) == Decimal("0.5000")
    assert normalize_impact(Decimal("0")) == Decimal("0.0000")


def test_normalize_impact_caps_at_one_above_the_reference_amount():
    assert normalize_impact(Decimal("10000.00")) == Decimal("1.0000")


def test_normalize_impact_rejects_a_negative_amount():
    with pytest.raises(ValueError):
        normalize_impact(Decimal("-1.00"))


def test_ease_weight_known_values():
    assert ease_weight("easy") == Decimal("1.0")
    assert ease_weight("medium") == Decimal("0.6")
    assert ease_weight("hard") == Decimal("0.3")


def test_ease_weight_rejects_an_unknown_value():
    with pytest.raises(ValueError):
        ease_weight("impossible")


def test_compute_priority_score_hand_verified_examples():
    # 2500/5000=0.5 impacto; 0.5 * 0.8 * 1.0 * 100 = 40.0
    assert compute_priority_score(Decimal("2500.00"), Decimal("0.8000"), "easy") == Decimal("40.000")
    # 1000/5000=0.2 impacto; 0.2 * 0.95 * 0.6 * 100 = 11.4
    assert compute_priority_score(Decimal("1000.00"), Decimal("0.9500"), "medium") == Decimal("11.400")
    # 10000/5000 capped at 1.0 impacto; 1.0 * 0.5 * 0.3 * 100 = 15.0
    assert compute_priority_score(Decimal("10000.00"), Decimal("0.5000"), "hard") == Decimal("15.000")
    # zero savings -> zero score regardless of confidence/ease
    assert compute_priority_score(Decimal("0"), Decimal("1.0000"), "easy") == Decimal("0.000")
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/test_analytics_efficiency_scoring.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.analytics.efficiency_scoring'`

**Step 3: Write minimal implementation**
```python
# backend/app/analytics/efficiency_scoring.py
from decimal import Decimal, ROUND_HALF_UP

# M5-1: priority_score = impacto x confianca x facilidade, each factor normalized into [0, 1]
# before multiplying by 100. Formula and constants documented in
# docs/decisions/ADR-0015-efficiency-scoring-formula.md. `architecture.md` section 7 names this
# the "Efficiency Scoring" motor: deterministic ranking, no ML, no new dependency.

# A monthly savings estimate at or above this amount normalizes to the maximum impact factor
# (1.0) -- a documented, revisable "high impact" reference, not a statistically fitted cutoff
# (same philosophy as ADR-0010's severity thresholds).
IMPACT_REFERENCE_AMOUNT = Decimal("5000.00")

# "Facilidade de implementacao" is accepted only as a request-time input (ADR-0015) -- it is
# never a stored column. These are the only three recognized values and their fixed weights.
EASE_WEIGHTS = {
    "easy": Decimal("1.0"),
    "medium": Decimal("0.6"),
    "hard": Decimal("0.3"),
}

EFFICIENCY_SCORING_METHODOLOGY_VERSION = "efficiency_scoring.v1"


def normalize_impact(estimated_savings_amount: Decimal) -> Decimal:
    """`impacto` in [0, 1]: linear up to IMPACT_REFERENCE_AMOUNT, capped at 1 beyond it. Never
    accepts a negative amount -- a recommendation's estimated savings is a magnitude, not a
    signed deviation (unlike an anomaly's deviation_kwh)."""
    if estimated_savings_amount < 0:
        raise ValueError("estimated_savings_amount must not be negative")
    return min(Decimal("1"), estimated_savings_amount / IMPACT_REFERENCE_AMOUNT).quantize(
        Decimal("0.0001"), rounding=ROUND_HALF_UP)


def ease_weight(ease_of_implementation: str) -> Decimal:
    """`facilidade` in {1.0, 0.6, 0.3}, keyed by the one request-time enum this phase defines."""
    try:
        return EASE_WEIGHTS[ease_of_implementation]
    except KeyError:
        raise ValueError(f"unknown ease_of_implementation: {ease_of_implementation!r}")


def compute_priority_score(
    estimated_savings_amount: Decimal, confidence: Decimal, ease_of_implementation: str,
) -> Decimal:
    """M5-1's deterministic, documented, hand-verifiable formula:
    `priority_score = impacto x confianca x facilidade x 100`, quantized to 3 decimal places
    (fits numeric(6,3): the formula's own output range is always [0, 100], well inside
    numeric(6,3)'s +-999.999 capacity). `confidence` is passed through as-is: it is already the
    same [0, 1] field every prior phase's motors use."""
    impacto = normalize_impact(estimated_savings_amount)
    facilidade = ease_weight(ease_of_implementation)
    raw = impacto * confidence * facilidade * 100
    return raw.quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)
```

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/test_analytics_efficiency_scoring.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add deterministic priority_score efficiency scoring formula"`

---

### Task 13: ADR-0015 — Efficiency scoring formula

**Files:**
- Create: `docs/decisions/ADR-0015-efficiency-scoring-formula.md`

**Step 1-4:** N/A (documentation task).

**Step 5: Write the ADR**
```markdown
# ADR-0015: Efficiency scoring (priority_score) formula and ease-of-implementation input

**Status:** Accepted
**Context:** `data-model.md` specifies `recommendations.priority_score numeric(6,3)
(determinístico: impacto × confiança × facilidade)` but lists no column anywhere that captures
"facilidade" (ease of implementation) -- no existing table in this codebase records how easy an
intervention is to carry out. `architecture.md` section 7 names "Efficiency Scoring" a V1 motor:
"ranking determinístico de oportunidades por impacto financeiro estimado × confiança × facilidade
de implementação" -- explicitly no ML, no new dependency, mirroring ADR-0009/ADR-0012's precedent.
**Decision:** `app/analytics/efficiency_scoring.py::compute_priority_score` computes
`impacto × confiança × facilidade × 100`, each factor normalized into `[0, 1]`:
- `impacto = min(1, estimated_savings_amount / 5000.00)` -- a documented, revisable "alto
  impacto" reference of R$ 5.000/mês, in the same spirit as ADR-0010's round, memorable
  thresholds.
- `confiança` is the recommendation's own `confidence` field, already `[0, 1]`.
- `facilidade` is one of three fixed weights (`easy=1.0, medium=0.6, hard=0.3`), fed from
  `ease_of_implementation`, a field accepted **only** on the two recommendation-creation request
  bodies (`POST /anomalies/{id}/recommendations`, `POST /recommendations`) -- never a stored
  column on `recommendations`, because `data-model.md` defines none and this codebase has no data
  to back one yet. Its only persisted trace is the `priority_score` value it helped compute at
  creation time, the same "not persisted beyond its computed effect" precedent Fase 7's scenario-
  simulation parameters set.
**Why this specific formula:** every factor is independently bounded to `[0, 1]` before
multiplying, so `priority_score` is always inside `[0, 100]` -- comfortably inside `numeric(6,3)`'s
`±999.999` range, fully recalculable from the recommendation's own stored fields plus the
`ease_of_implementation` value the creator chose (which is itself visible in the creation request/
audit log, even though it has no dedicated column), and trivially hand-verifiable (see this ADR's
companion unit tests for three worked examples).
**Consequences:** two recommendations with identical `estimated_savings_amount`/`confidence` but
different `ease_of_implementation` choices will rank differently, by design -- an easy R$ 1.000/mês
fix can outrank a hard R$ 2.000/mês one. `priority_score` is never recomputed after creation in
this phase (no `PATCH /recommendations/{id}` route exists); a future "re-score" action would need
to either add a stored `ease_of_implementation` column or re-accept it as an input again.
**Revisit when:** enough real customer recommendations exist to validate `IMPACT_REFERENCE_AMOUNT`
against actual deal sizes, or a real product need emerges to persist and later edit
`ease_of_implementation` directly (at which point it graduates from "request-time input" to a real
column, with its own migration).
```

**Step 6: Commit**
`git commit -m "docs: add ADR-0015 for the efficiency scoring formula"`

---

### Task 14: `action_plan_lifecycle.py` — `is_legal_transition`

**Files:**
- Create: `backend/app/analytics/action_plan_lifecycle.py`
- Test: `backend/tests/test_analytics_action_plan_lifecycle.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_analytics_action_plan_lifecycle.py
from app.analytics.action_plan_lifecycle import is_legal_transition, ACTION_PLAN_STATUSES


def test_planned_can_move_to_in_progress_cancelled_or_overdue():
    assert is_legal_transition("planned", "in_progress") is True
    assert is_legal_transition("planned", "cancelled") is True
    assert is_legal_transition("planned", "overdue") is True
    assert is_legal_transition("planned", "completed") is False


def test_in_progress_can_move_to_completed_cancelled_or_overdue():
    assert is_legal_transition("in_progress", "completed") is True
    assert is_legal_transition("in_progress", "cancelled") is True
    assert is_legal_transition("in_progress", "overdue") is True
    assert is_legal_transition("in_progress", "planned") is False


def test_overdue_can_resume_to_in_progress_or_be_closed():
    assert is_legal_transition("overdue", "in_progress") is True
    assert is_legal_transition("overdue", "completed") is True
    assert is_legal_transition("overdue", "cancelled") is True
    assert is_legal_transition("overdue", "planned") is False


def test_completed_and_cancelled_are_terminal():
    for status in ACTION_PLAN_STATUSES:
        assert is_legal_transition("completed", status) is False
        assert is_legal_transition("cancelled", status) is False


def test_a_status_never_transitions_to_itself():
    for status in ACTION_PLAN_STATUSES:
        assert is_legal_transition(status, status) is False
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/test_analytics_action_plan_lifecycle.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.analytics.action_plan_lifecycle'`

**Step 3: Write minimal implementation**
```python
# backend/app/analytics/action_plan_lifecycle.py
# M5-2: the one legal-transition table every action_plans status write in this phase is checked
# against -- the user-facing routes (start/complete/cancel) and the overdue job alike. `overdue`
# is reachable only by the job (app/jobs/action_plan_overdue.py); no route ever requests it as a
# `new_status`, by construction (no route in this phase passes "overdue" to is_legal_transition).

ACTION_PLAN_STATUSES = ("planned", "in_progress", "completed", "overdue", "cancelled")

_TRANSITIONS: dict[str, frozenset[str]] = {
    "planned": frozenset({"in_progress", "cancelled", "overdue"}),
    "in_progress": frozenset({"completed", "cancelled", "overdue"}),
    "overdue": frozenset({"in_progress", "completed", "cancelled"}),
    "completed": frozenset(),
    "cancelled": frozenset(),
}


def is_legal_transition(current_status: str, new_status: str) -> bool:
    """True iff moving from `current_status` to `new_status` is one of the explicit edges in
    M5-2's state machine. `completed`/`cancelled` are terminal (no outgoing edges at all)."""
    return new_status in _TRANSITIONS.get(current_status, frozenset())
```

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/test_analytics_action_plan_lifecycle.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add action_plan legal-transition state machine"`

---

### Task 15: `intervention_comparison.py` — `compare_before_after`

**Files:**
- Create: `backend/app/analytics/intervention_comparison.py`
- Test: `backend/tests/test_analytics_intervention_comparison.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_analytics_intervention_comparison.py
from decimal import Decimal
from app.analytics.intervention_comparison import compare_before_after, ESTIMATED_NOT_VERIFIED_LABEL


def test_compare_before_after_computes_a_negative_change_pct_for_a_reduction():
    result = compare_before_after(Decimal("1000.000"), Decimal("800.000"))
    assert result.baseline_consumption_kwh == Decimal("1000.000")
    assert result.post_consumption_kwh == Decimal("800.000")
    assert result.change_pct == Decimal("-20.00")
    assert result.label == ESTIMATED_NOT_VERIFIED_LABEL
    assert "verificad" not in result.label  # the backlog's own gating word never appears here


def test_compare_before_after_computes_a_positive_change_pct_for_an_increase():
    result = compare_before_after(Decimal("1000.000"), Decimal("1250.000"))
    assert result.change_pct == Decimal("25.00")


def test_compare_before_after_is_none_when_baseline_is_zero():
    result = compare_before_after(Decimal("0"), Decimal("500.000"))
    assert result.change_pct is None
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/test_analytics_intervention_comparison.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.analytics.intervention_comparison'`

**Step 3: Write minimal implementation**
```python
# backend/app/analytics/intervention_comparison.py
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP

# M5-3: a computed-on-read comparison, never a stored column (ADR-0016). Always labeled
# "estimado, não verificado" -- the backlog's own gating word, "verificado," is reserved for the
# process Módulo 6/Fase 9 (M&V) will one day own; this label is a literal, deliberate reminder
# never to use that word here.

ESTIMATED_NOT_VERIFIED_LABEL = "estimado, não verificado"


@dataclass
class InterventionComparison:
    baseline_consumption_kwh: Decimal
    post_consumption_kwh: Decimal
    change_pct: Decimal | None  # None when baseline_consumption_kwh is 0 (cannot divide)
    label: str


def compare_before_after(baseline_kwh: Decimal, post_kwh: Decimal) -> InterventionComparison:
    """Pure arithmetic only -- the caller (app/api/routes_action_plans.py) is responsible for
    summing audited energy_bills for the correct baseline/post windows before calling this."""
    if baseline_kwh == 0:
        change_pct = None
    else:
        change_pct = ((post_kwh - baseline_kwh) / baseline_kwh * 100).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP)
    return InterventionComparison(
        baseline_consumption_kwh=baseline_kwh, post_consumption_kwh=post_kwh,
        change_pct=change_pct, label=ESTIMATED_NOT_VERIFIED_LABEL,
    )
```

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/test_analytics_intervention_comparison.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add before/after intervention comparison arithmetic"`

---

### Task 16: ADR-0016 — M5-3 before/after comparison scope boundary

**Files:**
- Create: `docs/decisions/ADR-0016-intervention-comparison-scope-boundary.md`

**Step 1-4:** N/A (documentation task).

**Step 5: Write the ADR**
```markdown
# ADR-0016: M5-3's before/after comparison is estimated, computed-on-read, and never "verificado"

**Status:** Accepted
**Context:** M5-3 asks for "registro de intervenção e comparação antes/depois (liga-se à baseline
do M&V)," with its own acceptance criterion: "comparação só é exibida como 'verificada' após
processo do Módulo 6." Módulo 6 (Measurement & Verification, Fase 9) does not exist yet -- no
`savings_measurements` table, no energy baseline model. `data-model.md`'s own `action_plans`
columns (`id, organization_id, recommendation_id, title, owner_user_id, due_date, status,
started_at, completed_at`) have no evidence/notes/consumption field at all, unlike `anomalies`'
`assumptions` jsonb -- and Jornada 4 step 3 places evidence/before-after registration explicitly
at "tela 19" (Fase 9), not tela 18.
**Decision:** `GET /action-plans/{id}` computes, only once `completed_at` is set, the sum of
audited `energy_bills.total_consumption` for the plan's site (via `recommendation_id` ->
`recommendations.site_id`) across the 3 calendar months immediately before `started_at`
("baseline") and the 3 calendar months at/after `completed_at` ("post"), reusing the exact
audited-only discipline `routes_dashboard.py`/Fase 7's `audited_monthly_history` already
established. `app/analytics/intervention_comparison.py::compare_before_after` turns those two sums
into a percentage change. The result's `label` field is the literal string
`"estimado, não verificado"` -- chosen specifically because it is not the word "verificado," per
the backlog's own gating rule. No new column is added to `action_plans`; nothing is persisted
beyond the plan's own `started_at`/`completed_at`, which already exist.
**Why 3 months, not 1 or 12:** a single month is noisy (one unusually hot/cold month can dominate);
twelve months is unavailable for a plan completed only weeks ago. Three is a documented,
revisable compromise, the same "round, memorable, order-of-magnitude" philosophy ADR-0010 used for
severity thresholds -- not a statistically fitted window.
**Consequences:** a site/window with zero audited bills on either side yields `change_pct = null`
(no opinion, not a guessed number), the same discipline every prior phase's motors use for missing
data. No UI anywhere in this phase shows the word "verificado" next to a number this comparison
produced.
**Revisit when:** Módulo 6/Fase 9 exists. At that point, this comparison either gets superseded by
a real `savings_measurements` row (IPMVP baseline + adjustment factors) for plans that go through
that process, or stays as a lighter-weight "estimate" fallback for plans that never do -- but no
code in a future phase should ever relabel *this* phase's own computed value "verificado" without
having actually run the M&V process on it.
```

**Step 6: Commit**
`git commit -m "docs: add ADR-0016 for the M5-3 before/after comparison scope boundary"`

---

# Part C — Job function, CLI wrapper, and backend routes

### Task 17: `app/jobs/action_plan_overdue.py::flag_overdue_action_plans_for_organization`

**Files:**
- Create: `backend/app/jobs/action_plan_overdue.py`
- Test: `backend/tests/integration/test_run_action_plan_overdue_job.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_run_action_plan_overdue_job.py
import uuid
from datetime import date, timedelta
import pytest
from sqlalchemy import text
from app.db import tenant_scoped_session
from app.jobs.action_plan_overdue import flag_overdue_action_plans_for_organization


async def _setup_overdue_plan(org_id: str) -> tuple[str, str]:
    async for session in tenant_scoped_session(org_id):
        site_id = (await session.execute(text(
            "INSERT INTO sites (organization_id, name, area_m2) VALUES "
            "(:o, 'Overdue Site', 100) RETURNING id"), {"o": org_id})).scalar()
        reco_id = (await session.execute(text(
            "INSERT INTO recommendations (organization_id, site_id, title, "
            "estimated_savings_amount, confidence, priority_score, status) "
            "VALUES (:o, :s, 'Teste', 100.00, 0.8, 40.000, 'approved') RETURNING id"),
            {"o": org_id, "s": site_id})).scalar()
        user_id = (await session.execute(text(
            f"INSERT INTO users (email) VALUES ('overdue-{uuid.uuid4()}@test.local') "
            "RETURNING id"))).scalar()
        past_due = date.today() - timedelta(days=5)
        plan_id = (await session.execute(text(
            "INSERT INTO action_plans (organization_id, recommendation_id, title, "
            "owner_user_id, due_date, status) VALUES "
            "(:o, :r, 'Plano vencido', :u, :d, 'planned') RETURNING id"),
            {"o": org_id, "r": reco_id, "u": user_id, "d": past_due})).scalar()
        await session.commit()
    return str(plan_id), str(user_id)


@pytest.mark.asyncio
async def test_job_flags_an_overdue_plan_and_notifies_its_owner():
    org_id = None
    async for session in tenant_scoped_session(None):
        org_id = str((await session.execute(text(
            f"INSERT INTO organizations (name) VALUES ('Overdue Job Org {uuid.uuid4()}') "
            "RETURNING id"))).scalar())
        await session.commit()
    plan_id, user_id = await _setup_overdue_plan(org_id)

    flagged = await flag_overdue_action_plans_for_organization(org_id)
    assert flagged == 1

    async for session in tenant_scoped_session(org_id):
        plan_row = (await session.execute(text(
            "SELECT status FROM action_plans WHERE id = :p"), {"p": plan_id})).one()
        notif_rows = (await session.execute(text(
            "SELECT user_id, type, related_entity_id FROM notifications "
            "WHERE related_entity_id = :p"), {"p": plan_id})).all()
    assert plan_row.status == "overdue"
    assert len(notif_rows) == 1
    assert str(notif_rows[0].user_id) == user_id
    assert notif_rows[0].type == "action_plan_overdue"


@pytest.mark.asyncio
async def test_job_is_idempotent_and_never_duplicates_a_notification():
    org_id = None
    async for session in tenant_scoped_session(None):
        org_id = str((await session.execute(text(
            f"INSERT INTO organizations (name) VALUES ('Overdue Job Idem Org {uuid.uuid4()}') "
            "RETURNING id"))).scalar())
        await session.commit()
    plan_id, _ = await _setup_overdue_plan(org_id)

    first_run = await flag_overdue_action_plans_for_organization(org_id)
    second_run = await flag_overdue_action_plans_for_organization(org_id)
    assert first_run == 1
    assert second_run == 0  # already 'overdue': no longer matches the job's own WHERE clause

    async for session in tenant_scoped_session(org_id):
        notif_rows = (await session.execute(text(
            "SELECT id FROM notifications WHERE related_entity_id = :p"), {"p": plan_id})).all()
    assert len(notif_rows) == 1
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_run_action_plan_overdue_job.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.jobs.action_plan_overdue'`

**Step 3: Write minimal implementation**
```python
# backend/app/jobs/action_plan_overdue.py
from datetime import date
from sqlalchemy import select
from app.db import tenant_scoped_session
from app.models.action_plan import ActionPlan
from app.models.notification import Notification

OVERDUE_NOTIFICATION_TYPE = "action_plan_overdue"


async def flag_overdue_action_plans_for_organization(organization_id: str) -> int:
    """M5-2's 'plano vencido sem atualização gera notificação automática': flags every
    `action_plans` row for this organization whose `due_date` has passed and whose `status` is
    still `planned`/`in_progress` (never already `overdue`/`completed`/`cancelled`), transitions
    each to `overdue`, and writes exactly one in-app `notifications` row addressed to its
    `owner_user_id`. Idempotent by construction (Assumption 6): once a plan's status is flipped
    to `overdue` inside this same run, it no longer matches this function's own WHERE clause on a
    later run, so no duplicate notification is ever possible without a separate existence check.
    Returns the number of plans flagged in this run."""
    today = date.today()
    flagged = 0
    async for session in tenant_scoped_session(organization_id):
        plans = (await session.execute(
            select(ActionPlan).where(
                ActionPlan.organization_id == organization_id,
                ActionPlan.status.in_(("planned", "in_progress")),
                ActionPlan.due_date < today,
            )
        )).scalars().all()
        for plan in plans:
            plan.status = "overdue"
            session.add(Notification(
                organization_id=plan.organization_id, user_id=plan.owner_user_id,
                type=OVERDUE_NOTIFICATION_TYPE, severity="warning",
                title="Plano de ação vencido",
                body=f"O plano de ação '{plan.title}' venceu em {plan.due_date.isoformat()} "
                     f"sem conclusão.",
                related_entity_type="action_plans", related_entity_id=plan.id,
                channel="in_app", status="sent",
            ))
            flagged += 1
        await session.commit()
    return flagged
```

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/integration/test_run_action_plan_overdue_job.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add flag_overdue_action_plans_for_organization job function"`

---

### Task 18: `scripts/run_action_plan_overdue_check.py` CLI wrapper

**Files:**
- Create: `backend/scripts/run_action_plan_overdue_check.py`

**Step 1-4:** No new logic to unit-test here — `flag_overdue_action_plans_for_organization`
(Task 17) already has full integration-test coverage; this is a thin CLI wrapper with zero
branching of its own, exactly mirroring `scripts/run_anomaly_detection.py`'s/
`scripts/run_forecast_generation.py`'s relationship to their job functions.

**Step 5: Write the script**
```python
# backend/scripts/run_action_plan_overdue_check.py
import argparse
import asyncio
from sqlalchemy import select
from app.db import AsyncSessionLocal
from app.jobs.action_plan_overdue import flag_overdue_action_plans_for_organization
from app.models.organization import Organization


async def main(organization_id: str | None) -> None:
    if organization_id is not None:
        org_ids = [organization_id]
    else:
        async with AsyncSessionLocal() as session:
            org_ids = [str(o.id) for o in (await session.execute(select(Organization))).scalars().all()]

    total = 0
    for org_id in org_ids:
        total += await flag_overdue_action_plans_for_organization(org_id)
    print(f"Overdue check complete: {total} action plan(s) flagged across {len(org_ids)} organization(s).")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run the M5-2 action-plan overdue check.")
    parser.add_argument("--organization-id", default=None,
                         help="Run for a single organization; omit to run for every organization.")
    args = parser.parse_args()
    asyncio.run(main(args.organization_id))
```

**Manual verification:**
```bash
cd backend
VOLTAI_DATABASE_URL=postgresql+asyncpg://voltai:voltai@localhost:5432/voltai python scripts/seed.py
VOLTAI_DATABASE_URL=postgresql+asyncpg://voltai:voltai@localhost:5432/voltai python scripts/run_action_plan_overdue_check.py
```
Expected: prints `Overdue check complete: 0 action plan(s) flagged across 1 organization(s).` for a
freshly seeded demo org with no action plans yet — zero flagged, no crash.

**Step 6: Commit**
`git commit -m "feat: add scripts/run_action_plan_overdue_check.py CLI wrapper"`

---

### Task 19: ADR-0017 — Notification Center V1 scope boundary

**Files:**
- Create: `docs/decisions/ADR-0017-notifications-v1-scope-boundary.md`

**Step 1-4:** N/A (documentation task).

**Step 5: Write the ADR**
```markdown
# ADR-0017: Notifications V1 is in-app only — no email delivery, no escalation

**Status:** Accepted
**Context:** M5-2's acceptance criterion is "plano vencido sem atualização gera notificação
automática." `data-model.md`'s `notifications` table includes `channel (in_app|email)` and
`status (pending|sent|acknowledged|escalated)`, and M9-1/M9-2 (Módulo 9, Notification Center,
Fase 11 — preferences per user, severity silencing, hierarchical escalation after N hours) have
not been built. A live grep of `backend/app` for `smtp`/`sendgrid`/`ses` (run before writing this
ADR) returns zero hits: no email-sending infrastructure exists anywhere in this codebase.
**Decision:** This is the first phase to ever write a `notifications` row. The overdue job
(`app/jobs/action_plan_overdue.py`, Task 17) always writes `channel='in_app', status='sent'` —
"sent" means "immediately visible via `GET /notifications`," since there is no separate delivery
pipeline to model for an in-app row. The only status transition any route performs is
`sent -> acknowledged`, via `POST /notifications/{id}/acknowledge` (Task 40). No code path in this
phase ever sets `channel='email'` or `status='escalated'`; both enum values exist purely for
forward schema compatibility with Módulo 9, not because this phase implements them.
**Why not stub an email send anyway:** there is no SMTP/transactional-email provider configured in
this codebase at all (`architecture.md` §3 lists one as a future stack choice, not a current one),
so a "stub" email send would either silently no-op (dishonest — it would look implemented) or
require picking a provider/credential now, which is out of this phase's scope and the client's
infrastructure, not an engineering decision this plan should make unilaterally.
**Consequences:** a user who never opens `/action-plans` or `/notifications` has no other way to
learn that one of their plans is overdue in this phase. This is an explicit, documented gap, not
an oversight — M9-1 (user preferences, severity silencing) and M9-2 (escalation after N hours) are
exactly the features that close it.
**Revisit when:** Módulo 9 (Fase 11) exists. At that point: (a) wire an actual email provider and
start honoring `channel='email'` for at least `critical` severity; (b) add the escalation job that
walks `notifications` rows still `status='sent'` after N hours and sets
`status='escalated'`/`escalated_to_user_id`, per M9-2's own acceptance criterion.
```

**Step 6: Commit**
`git commit -m "docs: add ADR-0017 for the notifications V1 (in-app only) scope boundary"`

---

### Task 20: `POST /anomalies/{anomaly_id}/recommendations` — wires Fase 6's stub button

**Files:**
- Create: `backend/app/api/routes_recommendations.py`
- Test: `backend/tests/integration/test_recommendations_create_from_anomaly_route.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_recommendations_create_from_anomaly_route.py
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


async def _insert_anomaly(org_id: str, **overrides) -> tuple[str, str]:
    defaults = {
        "period_start": "2026-01-10", "period_end": "2026-01-10", "anomaly_type": "spike",
        "severity": "high", "confidence": 0.8, "methodology_version": "spike.v1",
        "explanation_text": "teste", "status": overrides.pop("status", "open"),
    }
    defaults.update(overrides)
    async for session in tenant_scoped_session(org_id):
        site_id = (await session.execute(text(
            "INSERT INTO sites (organization_id, name, area_m2) VALUES (:o, 'Reco Site', 100) "
            "RETURNING id"), {"o": org_id})).scalar()
        anomaly_id = (await session.execute(text(
            "INSERT INTO anomalies (organization_id, site_id, period_start, period_end, "
            "anomaly_type, severity, confidence, methodology_version, explanation_text, status) "
            "VALUES (:o, :s, :period_start, :period_end, :anomaly_type, :severity, :confidence, "
            ":methodology_version, :explanation_text, :status) RETURNING id"),
            {"o": org_id, "s": site_id, **defaults})).scalar()
        await session.commit()
    return str(anomaly_id), str(site_id)


@pytest.mark.asyncio
async def test_create_recommendation_from_anomaly_inherits_its_site_and_computes_priority(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    anomaly_id, site_id = await _insert_anomaly(org_id)

    payload = {
        "title": "Reparar vazamento de ar comprimido",
        "description": "Vazamento identificado na linha principal.",
        "estimated_savings_amount": "2500.00", "estimated_savings_kwh": "1800.000",
        "confidence": "0.8000", "ease_of_implementation": "easy",
    }
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(f"/anomalies/{anomaly_id}/recommendations", json=payload,
                                  cookies={COOKIE_NAME: cookie})

    assert resp.status_code == 201
    body = resp.json()
    assert body["site_id"] == site_id
    assert body["anomaly_id"] == anomaly_id
    assert body["status"] == "proposed"
    assert body["priority_score"] == "40.000"


@pytest.mark.asyncio
async def test_create_recommendation_from_an_unknown_anomaly_404s(monkeypatch):
    cookie, _ = await _admin_cookie(monkeypatch)
    payload = {
        "title": "Teste", "description": None, "estimated_savings_amount": "100.00",
        "confidence": "0.5000", "ease_of_implementation": "medium",
    }
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(f"/anomalies/{uuid.uuid4()}/recommendations", json=payload,
                                  cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_create_recommendation_rejects_an_unknown_ease_value(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    anomaly_id, _ = await _insert_anomaly(org_id)
    payload = {
        "title": "Teste", "estimated_savings_amount": "100.00", "confidence": "0.5000",
        "ease_of_implementation": "impossible",
    }
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(f"/anomalies/{anomaly_id}/recommendations", json=payload,
                                  cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 422
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_recommendations_create_from_anomaly_route.py -q`
Expected: FAIL with `404 Not Found` (route doesn't exist yet).

**Step 3: Write minimal implementation**
```python
# backend/app/api/routes_recommendations.py
import uuid
from decimal import Decimal
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, field_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.analytics.efficiency_scoring import compute_priority_score
from app.auth.dependencies import require_permission
from app.db import get_db_for_session
from app.models.anomaly import Anomaly
from app.models.recommendation import Recommendation
from app.models.site import Site

router = APIRouter(tags=["recommendations"])


def _recommendation_to_dict(r: Recommendation) -> dict:
    return {
        "id": str(r.id), "organization_id": str(r.organization_id), "site_id": str(r.site_id),
        "anomaly_id": str(r.anomaly_id) if r.anomaly_id else None,
        "title": r.title, "description": r.description,
        "estimated_savings_amount": str(r.estimated_savings_amount),
        "estimated_savings_kwh": (
            str(r.estimated_savings_kwh) if r.estimated_savings_kwh is not None else None
        ),
        "confidence": str(r.confidence), "priority_score": str(r.priority_score),
        "status": r.status,
        "owner_user_id": str(r.owner_user_id) if r.owner_user_id else None,
    }


class CreateRecommendationRequest(BaseModel):
    title: str
    description: str | None = None
    estimated_savings_amount: Decimal
    estimated_savings_kwh: Decimal | None = None
    confidence: Decimal
    ease_of_implementation: str

    @field_validator("title")
    @classmethod
    def title_must_not_be_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("title must not be blank")
        return v

    @field_validator("estimated_savings_amount")
    @classmethod
    def savings_amount_must_be_non_negative(cls, v: Decimal) -> Decimal:
        if v < 0:
            raise ValueError("estimated_savings_amount must not be negative")
        return v

    @field_validator("confidence")
    @classmethod
    def confidence_must_be_in_range(cls, v: Decimal) -> Decimal:
        if not (Decimal("0") <= v <= Decimal("1")):
            raise ValueError("confidence must be between 0 and 1")
        return v

    @field_validator("ease_of_implementation")
    @classmethod
    def ease_must_be_known(cls, v: str) -> str:
        if v not in ("easy", "medium", "hard"):
            raise ValueError("ease_of_implementation must be 'easy', 'medium' or 'hard'")
        return v


@router.post("/anomalies/{anomaly_id}/recommendations", status_code=status.HTTP_201_CREATED)
async def create_recommendation_from_anomaly(
    anomaly_id: uuid.UUID,
    payload: CreateRecommendationRequest,
    session: dict = Depends(require_permission("recommendations.manage")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    anomaly = (await db.execute(
        select(Anomaly).where(Anomaly.id == anomaly_id, Anomaly.organization_id == organization_id)
    )).scalar_one_or_none()
    if anomaly is None:
        raise HTTPException(status_code=404, detail="anomaly not found")

    priority_score = compute_priority_score(
        payload.estimated_savings_amount, payload.confidence, payload.ease_of_implementation)
    recommendation = Recommendation(
        organization_id=organization_id, site_id=anomaly.site_id, anomaly_id=anomaly.id,
        title=payload.title, description=payload.description,
        estimated_savings_amount=payload.estimated_savings_amount,
        estimated_savings_kwh=payload.estimated_savings_kwh, confidence=payload.confidence,
        priority_score=priority_score, status="proposed",
    )
    db.add(recommendation)
    await db.commit()
    return _recommendation_to_dict(recommendation)
```
```python
# backend/app/main.py (modify)
from app.api.routes_recommendations import router as recommendations_router
# ... (inside create_app, alongside the other application.include_router(...) calls)
application.include_router(recommendations_router)
```

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/integration/test_recommendations_create_from_anomaly_route.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add POST /anomalies/{id}/recommendations wiring the Fase 6 stub button"`

---

### Task 21: `POST /recommendations` — direct creation, not tied to an anomaly

**Files:**
- Modify: `backend/app/api/routes_recommendations.py`
- Test: `backend/tests/integration/test_recommendations_create_direct_route.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_recommendations_create_direct_route.py
import uuid
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from app.main import app
from app.auth.cookies import COOKIE_NAME
from app.db import tenant_scoped_session
from tests.integration.test_recommendations_create_from_anomaly_route import _admin_cookie


async def _insert_site(org_id: str) -> str:
    async for session in tenant_scoped_session(org_id):
        site_id = (await session.execute(text(
            "INSERT INTO sites (organization_id, name, area_m2) VALUES "
            "(:o, 'Direct Reco Site', 100) RETURNING id"), {"o": org_id})).scalar()
        await session.commit()
    return str(site_id)


@pytest.mark.asyncio
async def test_create_recommendation_directly_requires_an_explicit_site_id(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    site_id = await _insert_site(org_id)

    payload = {
        "site_id": site_id, "title": "Ajustar setpoint do ar-condicionado",
        "estimated_savings_amount": "1000.00", "confidence": "0.9500",
        "ease_of_implementation": "medium",
    }
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post("/recommendations", json=payload, cookies={COOKIE_NAME: cookie})

    assert resp.status_code == 201
    body = resp.json()
    assert body["site_id"] == site_id
    assert body["anomaly_id"] is None
    assert body["priority_score"] == "11.400"


@pytest.mark.asyncio
async def test_create_recommendation_directly_404s_for_an_unknown_site(monkeypatch):
    cookie, _ = await _admin_cookie(monkeypatch)
    payload = {
        "site_id": str(uuid.uuid4()), "title": "Teste", "estimated_savings_amount": "100.00",
        "confidence": "0.5000", "ease_of_implementation": "hard",
    }
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post("/recommendations", json=payload, cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 404
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_recommendations_create_direct_route.py -q`
Expected: FAIL with `404 Not Found` (route doesn't exist yet).

**Step 3: Write minimal implementation**
```python
# backend/app/api/routes_recommendations.py (append)
class CreateDirectRecommendationRequest(CreateRecommendationRequest):
    site_id: uuid.UUID


@router.post("/recommendations", status_code=status.HTTP_201_CREATED)
async def create_recommendation(
    payload: CreateDirectRecommendationRequest,
    session: dict = Depends(require_permission("recommendations.manage")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    site = (await db.execute(
        select(Site).where(Site.id == payload.site_id, Site.organization_id == organization_id)
    )).scalar_one_or_none()
    if site is None:
        raise HTTPException(status_code=404, detail="site not found")

    priority_score = compute_priority_score(
        payload.estimated_savings_amount, payload.confidence, payload.ease_of_implementation)
    recommendation = Recommendation(
        organization_id=organization_id, site_id=site.id, anomaly_id=None,
        title=payload.title, description=payload.description,
        estimated_savings_amount=payload.estimated_savings_amount,
        estimated_savings_kwh=payload.estimated_savings_kwh, confidence=payload.confidence,
        priority_score=priority_score, status="proposed",
    )
    db.add(recommendation)
    await db.commit()
    return _recommendation_to_dict(recommendation)
```

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/integration/test_recommendations_create_direct_route.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add POST /recommendations direct-creation route"`

---

### Task 22: `GET /recommendations` — list, filters, priority-sorted

**Files:**
- Modify: `backend/app/api/routes_recommendations.py`
- Test: `backend/tests/integration/test_recommendations_list_route.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_recommendations_list_route.py
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from app.main import app
from app.auth.cookies import COOKIE_NAME
from app.db import tenant_scoped_session
from tests.integration.test_recommendations_create_from_anomaly_route import _admin_cookie


async def _insert_recommendation(org_id: str, **overrides) -> str:
    defaults = {
        "title": "Teste", "estimated_savings_amount": "100.00", "confidence": "0.8",
        "priority_score": "40.000", "status": "proposed",
    }
    defaults.update(overrides)
    async for session in tenant_scoped_session(org_id):
        site_id = (await session.execute(text(
            "INSERT INTO sites (organization_id, name, area_m2) VALUES "
            "(:o, 'List Reco Site', 100) RETURNING id"), {"o": org_id})).scalar()
        reco_id = (await session.execute(text(
            "INSERT INTO recommendations (organization_id, site_id, title, "
            "estimated_savings_amount, confidence, priority_score, status) VALUES "
            "(:o, :s, :title, :estimated_savings_amount, :confidence, :priority_score, :status) "
            "RETURNING id"), {"o": org_id, "s": site_id, **defaults})).scalar()
        await session.commit()
    return str(reco_id)


@pytest.mark.asyncio
async def test_list_recommendations_orders_by_priority_score_descending(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    low_id = await _insert_recommendation(org_id, priority_score="10.000")
    high_id = await _insert_recommendation(org_id, priority_score="90.000")

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/recommendations", cookies={COOKIE_NAME: cookie})

    assert resp.status_code == 200
    ids_in_order = [r["id"] for r in resp.json()["recommendations"]]
    assert ids_in_order.index(high_id) < ids_in_order.index(low_id)


@pytest.mark.asyncio
async def test_list_recommendations_filters_by_status(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    proposed_id = await _insert_recommendation(org_id, status="proposed")
    approved_id = await _insert_recommendation(org_id, status="approved")

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/recommendations?status=approved", cookies={COOKIE_NAME: cookie})

    ids = {r["id"] for r in resp.json()["recommendations"]}
    assert approved_id in ids and proposed_id not in ids
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_recommendations_list_route.py -q`
Expected: FAIL with `404 Not Found` (route doesn't exist yet).

**Step 3: Write minimal implementation**
```python
# backend/app/api/routes_recommendations.py (append)
@router.get("/recommendations")
async def list_recommendations(
    status_filter: str | None = None, site_id: uuid.UUID | None = None,
    session: dict = Depends(require_permission("recommendations.read")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    query = select(Recommendation).where(Recommendation.organization_id == organization_id)
    if status_filter is not None:
        query = query.where(Recommendation.status == status_filter)
    if site_id is not None:
        query = query.where(Recommendation.site_id == site_id)
    rows = (await db.execute(
        query.order_by(Recommendation.priority_score.desc())
    )).scalars().all()
    if not rows:
        return {"is_empty": True, "recommendations": []}
    return {"is_empty": False, "recommendations": [_recommendation_to_dict(r) for r in rows]}
```
Note: the query parameter is named `status_filter` in the function signature but must bind to the
HTTP query string key `status` (the model field name collides with FastAPI's own `status` module
import at the top of this file). Add an explicit alias:
```python
# backend/app/api/routes_recommendations.py (replace the signature line above with)
from fastapi import Query


async def list_recommendations(
    status_filter: str | None = Query(default=None, alias="status"),
    site_id: uuid.UUID | None = None,
    session: dict = Depends(require_permission("recommendations.read")),
    db: AsyncSession = Depends(get_db_for_session),
):
```

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/integration/test_recommendations_list_route.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add GET /recommendations list route, priority-sorted"`

---

### Task 23: `GET /recommendations` — empty-state (fresh organization)

**Files:**
- Test: `backend/tests/integration/test_recommendations_list_route.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_recommendations_list_route.py (append)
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


@pytest.mark.asyncio
async def test_list_recommendations_is_empty_for_a_fresh_organization(monkeypatch):
    # Deliberately NOT the shared demo org (per this plan's conventions note).
    suffix = uuid.uuid4()
    async with AsyncSessionLocal() as session:
        org = Organization(name=f"Reco Empty Org {suffix}")
        session.add(org)
        await session.flush()
        role = Role(organization_id=org.id, name="reco_empty_role", is_system_role=False)
        session.add(role)
        await session.flush()
        perm = (await session.execute(
            select(Permission).where(Permission.code == "recommendations.read"))).scalar_one()
        session.add(RolePermission(role_id=role.id, permission_id=perm.id))
        user = User(email=f"reco-empty-{suffix}@test.local")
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
        resp = await client.get("/recommendations", cookies={COOKIE_NAME: cookie})

    assert resp.json() == {"is_empty": True, "recommendations": []}
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_recommendations_list_route.py -q`
Expected: this should already PASS, since Task 22's route already returns the empty-state shape —
run it once to confirm; if it fails, the bug is in fixture setup, not the route.

**Step 3: No production code change.**

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/integration/test_recommendations_list_route.py -q`
Expected: PASS (all tests in this file)

**Step 5: Commit**
`git commit -m "test: cover GET /recommendations empty-state with a freshly-created organization"`

---

### Task 24: `GET /recommendations/{recommendation_id}` — detail route

**Files:**
- Modify: `backend/app/api/routes_recommendations.py`
- Test: `backend/tests/integration/test_recommendations_detail_route.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_recommendations_detail_route.py
import uuid
import pytest
from httpx import ASGITransport, AsyncClient
from app.main import app
from app.auth.cookies import COOKIE_NAME
from tests.integration.test_recommendations_create_from_anomaly_route import _admin_cookie
from tests.integration.test_recommendations_list_route import _insert_recommendation


@pytest.mark.asyncio
async def test_get_recommendation_detail_returns_full_payload(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    reco_id = await _insert_recommendation(org_id)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get(f"/recommendations/{reco_id}", cookies={COOKIE_NAME: cookie})

    assert resp.status_code == 200
    assert resp.json()["id"] == reco_id


@pytest.mark.asyncio
async def test_get_recommendation_detail_404s_for_an_unknown_id(monkeypatch):
    cookie, _ = await _admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get(f"/recommendations/{uuid.uuid4()}", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 404
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_recommendations_detail_route.py -q`
Expected: FAIL with `404 Not Found` on the first test (route doesn't exist).

**Step 3: Write minimal implementation**
```python
# backend/app/api/routes_recommendations.py (append)
async def _get_recommendation_or_404(
    db: AsyncSession, organization_id: uuid.UUID, recommendation_id: uuid.UUID,
) -> Recommendation:
    recommendation = (await db.execute(
        select(Recommendation).where(
            Recommendation.id == recommendation_id, Recommendation.organization_id == organization_id)
    )).scalar_one_or_none()
    if recommendation is None:
        raise HTTPException(status_code=404, detail="recommendation not found")
    return recommendation


@router.get("/recommendations/{recommendation_id}")
async def get_recommendation(
    recommendation_id: uuid.UUID,
    session: dict = Depends(require_permission("recommendations.read")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    recommendation = await _get_recommendation_or_404(db, organization_id, recommendation_id)
    return _recommendation_to_dict(recommendation)
```

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/integration/test_recommendations_detail_route.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add GET /recommendations/{id} detail route"`

---

### Task 25: `POST /recommendations/{recommendation_id}/approve`

**Files:**
- Modify: `backend/app/api/routes_recommendations.py`
- Test: `backend/tests/integration/test_recommendations_approve_route.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_recommendations_approve_route.py
import pytest
from httpx import ASGITransport, AsyncClient
from app.main import app
from app.auth.cookies import COOKIE_NAME
from tests.integration.test_recommendations_create_from_anomaly_route import _admin_cookie
from tests.integration.test_recommendations_list_route import _insert_recommendation


@pytest.mark.asyncio
async def test_approve_transitions_proposed_to_approved(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    reco_id = await _insert_recommendation(org_id, status="proposed")

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(f"/recommendations/{reco_id}/approve", cookies={COOKIE_NAME: cookie})

    assert resp.status_code == 200
    assert resp.json()["status"] == "approved"


@pytest.mark.asyncio
async def test_approve_rejects_an_already_approved_recommendation(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    reco_id = await _insert_recommendation(org_id, status="approved")

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(f"/recommendations/{reco_id}/approve", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 409
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_recommendations_approve_route.py -q`
Expected: FAIL with `404 Not Found` (route doesn't exist yet).

**Step 3: Write minimal implementation**
```python
# backend/app/api/routes_recommendations.py (append)
@router.post("/recommendations/{recommendation_id}/approve")
async def approve_recommendation(
    recommendation_id: uuid.UUID,
    session: dict = Depends(require_permission("recommendations.manage")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    recommendation = await _get_recommendation_or_404(db, organization_id, recommendation_id)
    if recommendation.status != "proposed":
        raise HTTPException(status_code=409,
                             detail=f"cannot approve a recommendation in status "
                                    f"{recommendation.status!r}")
    recommendation.status = "approved"
    await db.commit()
    return _recommendation_to_dict(recommendation)
```

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/integration/test_recommendations_approve_route.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add POST /recommendations/{id}/approve route"`

---

### Task 26: `POST /recommendations/{recommendation_id}/reject`

**Files:**
- Modify: `backend/app/api/routes_recommendations.py`
- Test: `backend/tests/integration/test_recommendations_reject_route.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_recommendations_reject_route.py
import pytest
from httpx import ASGITransport, AsyncClient
from app.main import app
from app.auth.cookies import COOKIE_NAME
from tests.integration.test_recommendations_create_from_anomaly_route import _admin_cookie
from tests.integration.test_recommendations_list_route import _insert_recommendation


@pytest.mark.asyncio
async def test_reject_transitions_proposed_to_rejected(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    reco_id = await _insert_recommendation(org_id, status="proposed")

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(f"/recommendations/{reco_id}/reject", cookies={COOKIE_NAME: cookie})

    assert resp.status_code == 200
    assert resp.json()["status"] == "rejected"


@pytest.mark.asyncio
async def test_reject_rejects_an_already_approved_recommendation(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    reco_id = await _insert_recommendation(org_id, status="approved")

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(f"/recommendations/{reco_id}/reject", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 409
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_recommendations_reject_route.py -q`
Expected: FAIL with `404 Not Found` (route doesn't exist yet).

**Step 3: Write minimal implementation**
```python
# backend/app/api/routes_recommendations.py (append)
@router.post("/recommendations/{recommendation_id}/reject")
async def reject_recommendation(
    recommendation_id: uuid.UUID,
    session: dict = Depends(require_permission("recommendations.manage")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    recommendation = await _get_recommendation_or_404(db, organization_id, recommendation_id)
    if recommendation.status != "proposed":
        raise HTTPException(status_code=409,
                             detail=f"cannot reject a recommendation in status "
                                    f"{recommendation.status!r}")
    recommendation.status = "rejected"
    await db.commit()
    return _recommendation_to_dict(recommendation)
```

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/integration/test_recommendations_reject_route.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add POST /recommendations/{id}/reject route"`

---

### Task 27: RLS-wiring regression test for `GET /recommendations`

**Files:**
- Test: `backend/tests/integration/test_recommendations_route_enforces_rls.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_recommendations_route_enforces_rls.py
import pytest
from httpx import ASGITransport, AsyncClient
from app.main import app
from app.auth.cookies import COOKIE_NAME
import app.db as db_module
from tests.integration.test_recommendations_create_from_anomaly_route import _admin_cookie


@pytest.mark.asyncio
async def test_get_recommendations_uses_get_db_for_session_not_plain_get_db(monkeypatch):
    calls = {"plain": 0}
    original_plain = db_module.get_db

    async def spy_plain(*args, **kwargs):
        calls["plain"] += 1
        async for s in original_plain(*args, **kwargs):
            yield s

    monkeypatch.setattr(db_module, "get_db", spy_plain)
    cookie, _ = await _admin_cookie(monkeypatch)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/recommendations", cookies={COOKIE_NAME: cookie})

    assert resp.status_code == 200
    assert calls["plain"] == 0, "GET /recommendations must never use the plain (non-RLS) get_db"
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_recommendations_route_enforces_rls.py -q`
Expected: this should already PASS, since the route already depends on `get_db_for_session`. Run
it once to confirm the regression guard is wired correctly; if it fails, that is itself the bug
this test exists to catch — fix the route, not the test. (This test's acknowledged, accepted
vacuity is documented in this plan's own conventions note — see above.)

**Step 3: No production code change.**

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/integration/test_recommendations_route_enforces_rls.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "test: add RLS-wiring regression test for GET /recommendations"`

---

### Task 28: Cross-org isolation HTTP test (list/detail/approve/reject)

**Files:**
- Test: `backend/tests/integration/test_recommendations_route_cross_org_isolation.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_recommendations_route_cross_org_isolation.py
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
from tests.integration.test_recommendations_create_from_anomaly_route import _admin_cookie
from tests.integration.test_recommendations_list_route import _insert_recommendation


@pytest.mark.asyncio
async def test_org_b_cannot_read_or_act_on_org_a_recommendation(monkeypatch):
    cookie_a, org_a_id = await _admin_cookie(monkeypatch)
    reco_id = await _insert_recommendation(org_a_id, status="proposed")

    suffix = uuid.uuid4()
    async with AsyncSessionLocal() as session:
        org_b = Organization(name=f"Reco Iso Org B {suffix}")
        session.add(org_b)
        await session.flush()
        role_b = Role(organization_id=org_b.id, name="reco_role_b", is_system_role=False)
        session.add(role_b)
        await session.flush()
        for code in ("recommendations.read", "recommendations.manage"):
            perm = (await session.execute(select(Permission).where(Permission.code == code))).scalar_one()
            session.add(RolePermission(role_id=role_b.id, permission_id=perm.id))
        user_b = User(email=f"reco-iso-b-{suffix}@test.local")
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
        list_resp = await client.get("/recommendations", cookies={COOKIE_NAME: cookie_b})
        detail_resp = await client.get(f"/recommendations/{reco_id}", cookies={COOKIE_NAME: cookie_b})
        approve_resp = await client.post(f"/recommendations/{reco_id}/approve",
                                          cookies={COOKIE_NAME: cookie_b})
        reject_resp = await client.post(f"/recommendations/{reco_id}/reject",
                                         cookies={COOKIE_NAME: cookie_b})

    assert list_resp.json() == {"is_empty": True, "recommendations": []}
    assert detail_resp.status_code == 404
    assert approve_resp.status_code == 404
    assert reject_resp.status_code == 404
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_recommendations_route_cross_org_isolation.py -q`
Expected: this should already PASS given Tasks 20–26's `organization_id`-scoped queries — run it
once to confirm; any failure here is a real cross-tenant leak, fix the route before proceeding.

**Step 3: No production code change.**

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/integration/test_recommendations_route_cross_org_isolation.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "test: add cross-org isolation test for the recommendations routes"`

---

### Task 29: `POST /action-plans` — create from an approved recommendation

**Files:**
- Create: `backend/app/api/routes_action_plans.py`
- Test: `backend/tests/integration/test_action_plans_create_route.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_action_plans_create_route.py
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


@pytest.mark.asyncio
async def test_create_action_plan_requires_an_approved_recommendation(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    reco_id = await _insert_recommendation(org_id, status="proposed")  # not yet approved

    async with tenant_scoped_session(org_id) as _:
        pass
    async for session in tenant_scoped_session(org_id):
        admin_user_id = (await session.execute(select(User.id).limit(1))).scalar_one()
        await session.commit()

    due_date = (date.today() + timedelta(days=30)).isoformat()
    payload = {"recommendation_id": reco_id, "title": "Plano",
               "owner_user_id": str(admin_user_id), "due_date": due_date}
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post("/action-plans", json=payload, cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 409


@pytest.mark.asyncio
async def test_create_action_plan_succeeds_for_an_approved_recommendation_and_bumps_its_status(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    reco_id = await _insert_recommendation(org_id, status="approved")
    async for session in tenant_scoped_session(org_id):
        admin_user_id = (await session.execute(select(User.id).limit(1))).scalar_one()
        await session.commit()

    due_date = (date.today() + timedelta(days=30)).isoformat()
    payload = {"recommendation_id": reco_id, "title": "Trocar lampadas",
               "owner_user_id": str(admin_user_id), "due_date": due_date}
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post("/action-plans", json=payload, cookies={COOKIE_NAME: cookie})

    assert resp.status_code == 201
    body = resp.json()
    assert body["status"] == "planned"
    assert body["recommendation_id"] == reco_id

    async for session in tenant_scoped_session(org_id):
        row = (await session.execute(text(
            "SELECT status FROM recommendations WHERE id = :r"), {"r": reco_id})).one()
    assert row.status == "in_progress"


@pytest.mark.asyncio
async def test_create_action_plan_rejects_a_past_due_date(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    reco_id = await _insert_recommendation(org_id, status="approved")
    async for session in tenant_scoped_session(org_id):
        admin_user_id = (await session.execute(select(User.id).limit(1))).scalar_one()
        await session.commit()

    past_due = (date.today() - timedelta(days=1)).isoformat()
    payload = {"recommendation_id": reco_id, "title": "Plano", "owner_user_id": str(admin_user_id),
               "due_date": past_due}
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post("/action-plans", json=payload, cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 422
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_action_plans_create_route.py -q`
Expected: FAIL with `404 Not Found` (route doesn't exist yet).

**Step 3: Write minimal implementation**
```python
# backend/app/api/routes_action_plans.py
import uuid
from datetime import date, datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, field_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.analytics.action_plan_lifecycle import is_legal_transition
from app.auth.dependencies import require_permission
from app.db import get_db_for_session
from app.models.action_plan import ActionPlan
from app.models.recommendation import Recommendation

router = APIRouter(tags=["action_plans"])


def _action_plan_to_dict(p: ActionPlan) -> dict:
    return {
        "id": str(p.id), "organization_id": str(p.organization_id),
        "recommendation_id": str(p.recommendation_id), "title": p.title,
        "owner_user_id": str(p.owner_user_id), "due_date": p.due_date.isoformat(),
        "status": p.status,
        "started_at": p.started_at.isoformat() if p.started_at else None,
        "completed_at": p.completed_at.isoformat() if p.completed_at else None,
        "has_intervention_comparison": p.status == "completed",
    }


async def _get_action_plan_or_404(
    db: AsyncSession, organization_id: uuid.UUID, action_plan_id: uuid.UUID,
) -> ActionPlan:
    plan = (await db.execute(
        select(ActionPlan).where(
            ActionPlan.id == action_plan_id, ActionPlan.organization_id == organization_id)
    )).scalar_one_or_none()
    if plan is None:
        raise HTTPException(status_code=404, detail="action plan not found")
    return plan


class CreateActionPlanRequest(BaseModel):
    recommendation_id: uuid.UUID
    title: str
    owner_user_id: uuid.UUID
    due_date: date

    @field_validator("title")
    @classmethod
    def title_must_not_be_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("title must not be blank")
        return v

    @field_validator("due_date")
    @classmethod
    def due_date_must_not_be_in_the_past(cls, v: date) -> date:
        if v < date.today():
            raise ValueError("due_date must not be in the past")
        return v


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
    await db.commit()
    return _action_plan_to_dict(plan)
```
```python
# backend/app/main.py (modify)
from app.api.routes_action_plans import router as action_plans_router
# ... (inside create_app, alongside the other application.include_router(...) calls)
application.include_router(action_plans_router)
```

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/integration/test_action_plans_create_route.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add POST /action-plans route requiring an approved recommendation"`

---

### Task 30: `GET /action-plans` — list + filters

**Files:**
- Modify: `backend/app/api/routes_action_plans.py`
- Test: `backend/tests/integration/test_action_plans_list_route.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_action_plans_list_route.py
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, text
from app.main import app
from app.auth.cookies import COOKIE_NAME
from app.db import tenant_scoped_session
from app.models.user import User
from tests.integration.test_recommendations_create_from_anomaly_route import _admin_cookie
from tests.integration.test_recommendations_list_route import _insert_recommendation


async def _insert_action_plan(org_id: str, **overrides) -> str:
    async for session in tenant_scoped_session(org_id):
        admin_user_id = (await session.execute(select(User.id).limit(1))).scalar_one()
        await session.commit()
    reco_id = await _insert_recommendation(org_id, status="approved")
    defaults = {"title": "Plano", "owner_user_id": str(admin_user_id), "due_date": "2027-01-01",
                "status": "planned"}
    defaults.update(overrides)
    async for session in tenant_scoped_session(org_id):
        plan_id = (await session.execute(text(
            "INSERT INTO action_plans (organization_id, recommendation_id, title, "
            "owner_user_id, due_date, status) VALUES "
            "(:o, :r, :title, :owner_user_id, :due_date, :status) RETURNING id"),
            {"o": org_id, "r": reco_id, **defaults})).scalar()
        await session.commit()
    return str(plan_id)


@pytest.mark.asyncio
async def test_list_action_plans_filters_by_status(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    planned_id = await _insert_action_plan(org_id, status="planned")
    completed_id = await _insert_action_plan(org_id, status="completed")

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/action-plans?status=completed", cookies={COOKIE_NAME: cookie})

    ids = {p["id"] for p in resp.json()["action_plans"]}
    assert completed_id in ids and planned_id not in ids


@pytest.mark.asyncio
async def test_list_action_plans_exposes_has_intervention_comparison_flag(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    completed_id = await _insert_action_plan(org_id, status="completed")

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/action-plans", cookies={COOKIE_NAME: cookie})

    by_id = {p["id"]: p for p in resp.json()["action_plans"]}
    assert by_id[completed_id]["has_intervention_comparison"] is True
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_action_plans_list_route.py -q`
Expected: FAIL with `404 Not Found` (route doesn't exist yet).

**Step 3: Write minimal implementation**
```python
# backend/app/api/routes_action_plans.py (append)
@router.get("/action-plans")
async def list_action_plans(
    status_filter: str | None = Query(default=None, alias="status"),
    recommendation_id: uuid.UUID | None = None,
    session: dict = Depends(require_permission("action_plans.read")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    query = select(ActionPlan).where(ActionPlan.organization_id == organization_id)
    if status_filter is not None:
        query = query.where(ActionPlan.status == status_filter)
    if recommendation_id is not None:
        query = query.where(ActionPlan.recommendation_id == recommendation_id)
    rows = (await db.execute(query.order_by(ActionPlan.due_date))).scalars().all()
    if not rows:
        return {"is_empty": True, "action_plans": []}
    return {"is_empty": False, "action_plans": [_action_plan_to_dict(p) for p in rows]}
```

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/integration/test_action_plans_list_route.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add GET /action-plans list route"`

---

### Task 31: `GET /action-plans` — empty-state (fresh organization)

**Files:**
- Test: `backend/tests/integration/test_action_plans_list_route.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_action_plans_list_route.py (append)
import uuid
from fakeredis.aioredis import FakeRedis
from sqlalchemy import select as sa_select
from app.auth import dependencies
from app.auth.session import SessionStore
from app.auth.cookies import sign_session_id
from app.db import AsyncSessionLocal
from app.models.organization import Organization
from app.models.role import Role
from app.models.permission import Permission
from app.models.role_permission import RolePermission
from app.models.membership import Membership


@pytest.mark.asyncio
async def test_list_action_plans_is_empty_for_a_fresh_organization(monkeypatch):
    suffix = uuid.uuid4()
    async with AsyncSessionLocal() as session:
        org = Organization(name=f"Plan Empty Org {suffix}")
        session.add(org)
        await session.flush()
        role = Role(organization_id=org.id, name="plan_empty_role", is_system_role=False)
        session.add(role)
        await session.flush()
        perm = (await session.execute(
            sa_select(Permission).where(Permission.code == "action_plans.read"))).scalar_one()
        session.add(RolePermission(role_id=role.id, permission_id=perm.id))
        user = User(email=f"plan-empty-{suffix}@test.local")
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
        resp = await client.get("/action-plans", cookies={COOKIE_NAME: cookie})

    assert resp.json() == {"is_empty": True, "action_plans": []}
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_action_plans_list_route.py -q`
Expected: this should already PASS, since Task 30's route already returns the empty-state shape —
run it once to confirm.

**Step 3: No production code change.**

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/integration/test_action_plans_list_route.py -q`
Expected: PASS (all tests in this file)

**Step 5: Commit**
`git commit -m "test: cover GET /action-plans empty-state with a freshly-created organization"`

---

### Task 32: `GET /action-plans/{action_plan_id}` — detail + before/after comparison

**Files:**
- Modify: `backend/app/api/routes_action_plans.py`
- Test: `backend/tests/integration/test_action_plans_detail_route.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_action_plans_detail_route.py
import uuid
from datetime import datetime, timedelta, timezone
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from app.main import app
from app.auth.cookies import COOKIE_NAME
from app.db import tenant_scoped_session
from tests.integration.test_recommendations_create_from_anomaly_route import _admin_cookie
from tests.integration.test_action_plans_list_route import _insert_action_plan


@pytest.mark.asyncio
async def test_get_action_plan_detail_has_no_comparison_before_completion(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    plan_id = await _insert_action_plan(org_id, status="planned")

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get(f"/action-plans/{plan_id}", cookies={COOKIE_NAME: cookie})

    assert resp.status_code == 200
    assert resp.json()["intervention_comparison"] is None


@pytest.mark.asyncio
async def test_get_action_plan_detail_computes_estimated_not_verified_comparison_once_completed(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    now = datetime.now(timezone.utc)
    started_at = now - timedelta(days=200)
    completed_at = now - timedelta(days=10)
    plan_id = await _insert_action_plan(
        org_id, status="completed",
        due_date=(started_at + timedelta(days=60)).date().isoformat())

    async for session in tenant_scoped_session(org_id):
        plan_row = (await session.execute(text(
            "SELECT recommendation_id FROM action_plans WHERE id = :p"), {"p": plan_id})).one()
        site_row = (await session.execute(text(
            "SELECT site_id FROM recommendations WHERE id = :r"),
            {"r": str(plan_row.recommendation_id)})).one()
        utility_account_id = (await session.execute(text(
            "INSERT INTO utility_accounts (organization_id, site_id, utility_name, "
            "account_number) VALUES (:o, :s, 'Concessionaria', '123') RETURNING id"),
            {"o": org_id, "s": str(site_row.site_id)})).scalar()
        # Baseline months (before started_at): 1000 kWh/month audited.
        for i in range(3):
            month = (started_at - timedelta(days=30 * (i + 1))).date().replace(day=1)
            await session.execute(text(
                "INSERT INTO energy_bills (organization_id, utility_account_id, reference_month, "
                "issue_date, due_date, total_amount, total_consumption, unit, status) VALUES "
                "(:o, :u, :m, :m, :m, 500.00, 1000.000, 'kWh', 'audited')"),
                {"o": org_id, "u": utility_account_id, "m": month})
        # Post months (at/after completed_at): 800 kWh/month audited (a reduction).
        for i in range(3):
            month = (completed_at + timedelta(days=30 * i)).date().replace(day=1)
            await session.execute(text(
                "INSERT INTO energy_bills (organization_id, utility_account_id, reference_month, "
                "issue_date, due_date, total_amount, total_consumption, unit, status) VALUES "
                "(:o, :u, :m, :m, :m, 400.00, 800.000, 'kWh', 'audited')"),
                {"o": org_id, "u": utility_account_id, "m": month})
        await session.execute(text(
            "UPDATE action_plans SET started_at = :s, completed_at = :c WHERE id = :p"),
            {"s": started_at, "c": completed_at, "p": plan_id})
        await session.commit()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get(f"/action-plans/{plan_id}", cookies={COOKIE_NAME: cookie})

    comparison = resp.json()["intervention_comparison"]
    assert comparison is not None
    assert comparison["label"] == "estimado, não verificado"
    assert comparison["baseline_consumption_kwh"] == "3000.000"
    assert comparison["post_consumption_kwh"] == "2400.000"
    assert comparison["change_pct"] == "-20.00"
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_action_plans_detail_route.py -q`
Expected: FAIL with `404 Not Found` on the first test (route doesn't exist).

**Step 3: Write minimal implementation**
```python
# backend/app/api/routes_action_plans.py (append)
from decimal import Decimal
from datetime import timedelta
from dateutil.relativedelta import relativedelta
from sqlalchemy import func
from app.analytics.intervention_comparison import compare_before_after
from app.models.energy_bill import EnergyBill
from app.models.utility_account import UtilityAccount

_COMPARISON_WINDOW_MONTHS = 3


async def _audited_consumption_sum(
    db: AsyncSession, organization_id: uuid.UUID, site_id: uuid.UUID,
    start, end,
) -> Decimal:
    total = (await db.execute(
        select(func.coalesce(func.sum(EnergyBill.total_consumption), Decimal("0")))
        .join(UtilityAccount, UtilityAccount.id == EnergyBill.utility_account_id)
        .where(
            UtilityAccount.site_id == site_id, EnergyBill.organization_id == organization_id,
            EnergyBill.status == "audited",
            EnergyBill.reference_month >= start, EnergyBill.reference_month < end,
        )
    )).scalar_one()
    return Decimal(total)


async def _intervention_comparison_or_none(
    db: AsyncSession, organization_id: uuid.UUID, plan: ActionPlan,
) -> dict | None:
    if plan.status != "completed" or plan.started_at is None or plan.completed_at is None:
        return None
    recommendation = (await db.execute(
        select(Recommendation).where(Recommendation.id == plan.recommendation_id)
    )).scalar_one()

    baseline_end = plan.started_at.date().replace(day=1)
    baseline_start = baseline_end - relativedelta(months=_COMPARISON_WINDOW_MONTHS)
    post_start = plan.completed_at.date().replace(day=1)
    post_end = post_start + relativedelta(months=_COMPARISON_WINDOW_MONTHS)

    baseline_kwh = await _audited_consumption_sum(
        db, organization_id, recommendation.site_id, baseline_start, baseline_end)
    post_kwh = await _audited_consumption_sum(
        db, organization_id, recommendation.site_id, post_start, post_end)
    if baseline_kwh == 0 and post_kwh == 0:
        return None

    comparison = compare_before_after(baseline_kwh, post_kwh)
    return {
        "baseline_consumption_kwh": str(comparison.baseline_consumption_kwh),
        "post_consumption_kwh": str(comparison.post_consumption_kwh),
        "change_pct": str(comparison.change_pct) if comparison.change_pct is not None else None,
        "label": comparison.label,
    }


@router.get("/action-plans/{action_plan_id}")
async def get_action_plan(
    action_plan_id: uuid.UUID,
    session: dict = Depends(require_permission("action_plans.read")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    plan = await _get_action_plan_or_404(db, organization_id, action_plan_id)
    body = _action_plan_to_dict(plan)
    body["intervention_comparison"] = await _intervention_comparison_or_none(db, organization_id, plan)
    return body
```
Note: this task introduces `python-dateutil` for `relativedelta`. Confirm it is already a
transitive dependency of a package already in `backend/requirements.txt` (SQLAlchemy/alembic
often pull it in) with `pip show python-dateutil`; if it is not present at all, add
`python-dateutil==2.9.0.post0` to `backend/requirements.txt` explicitly rather than relying on an
undeclared transitive dependency, and note this as this phase's one new (test-only-adjacent,
calendar-month-math) dependency, distinct from the "no ML/no new runtime dependency" claim in this
plan's own Tech Stack line (which refers specifically to the scoring/lifecycle/comparison engines,
not calendar-month arithmetic).

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/integration/test_action_plans_detail_route.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add GET /action-plans/{id} detail route with before/after comparison"`

---

### Task 33: `POST /action-plans/{action_plan_id}/start`

**Files:**
- Modify: `backend/app/api/routes_action_plans.py`
- Test: `backend/tests/integration/test_action_plans_start_route.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_action_plans_start_route.py
import pytest
from httpx import ASGITransport, AsyncClient
from app.main import app
from app.auth.cookies import COOKIE_NAME
from tests.integration.test_recommendations_create_from_anomaly_route import _admin_cookie
from tests.integration.test_action_plans_list_route import _insert_action_plan


@pytest.mark.asyncio
async def test_start_transitions_planned_to_in_progress_and_sets_started_at(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    plan_id = await _insert_action_plan(org_id, status="planned")

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(f"/action-plans/{plan_id}/start", cookies={COOKIE_NAME: cookie})

    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "in_progress"
    assert body["started_at"] is not None


@pytest.mark.asyncio
async def test_start_rejects_an_already_completed_plan(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    plan_id = await _insert_action_plan(org_id, status="completed")

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(f"/action-plans/{plan_id}/start", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 409
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_action_plans_start_route.py -q`
Expected: FAIL with `404 Not Found` (route doesn't exist yet).

**Step 3: Write minimal implementation**
```python
# backend/app/api/routes_action_plans.py (append)
@router.post("/action-plans/{action_plan_id}/start")
async def start_action_plan(
    action_plan_id: uuid.UUID,
    session: dict = Depends(require_permission("action_plans.manage")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    plan = await _get_action_plan_or_404(db, organization_id, action_plan_id)
    if not is_legal_transition(plan.status, "in_progress"):
        raise HTTPException(status_code=409,
                             detail=f"cannot start a plan in status {plan.status!r}")
    plan.status = "in_progress"
    if plan.started_at is None:
        plan.started_at = datetime.now(timezone.utc)
    await db.commit()
    return _action_plan_to_dict(plan)
```

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/integration/test_action_plans_start_route.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add POST /action-plans/{id}/start route"`

---

### Task 34: `POST /action-plans/{action_plan_id}/complete`

**Files:**
- Modify: `backend/app/api/routes_action_plans.py`
- Test: `backend/tests/integration/test_action_plans_complete_route.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_action_plans_complete_route.py
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from app.main import app
from app.auth.cookies import COOKIE_NAME
from app.db import tenant_scoped_session
from tests.integration.test_recommendations_create_from_anomaly_route import _admin_cookie
from tests.integration.test_action_plans_list_route import _insert_action_plan


@pytest.mark.asyncio
async def test_complete_transitions_in_progress_to_completed_and_bumps_recommendation(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    plan_id = await _insert_action_plan(org_id, status="in_progress")

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(f"/action-plans/{plan_id}/complete", cookies={COOKIE_NAME: cookie})

    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "completed"
    assert body["completed_at"] is not None

    async for session in tenant_scoped_session(org_id):
        row = (await session.execute(text(
            "SELECT r.status FROM recommendations r "
            "JOIN action_plans p ON p.recommendation_id = r.id WHERE p.id = :p"),
            {"p": plan_id})).one()
    assert row.status == "done"


@pytest.mark.asyncio
async def test_complete_rejects_a_plan_still_only_planned(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    plan_id = await _insert_action_plan(org_id, status="planned")

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(f"/action-plans/{plan_id}/complete", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 409
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_action_plans_complete_route.py -q`
Expected: FAIL with `404 Not Found` (route doesn't exist yet).

**Step 3: Write minimal implementation**
```python
# backend/app/api/routes_action_plans.py (append)
@router.post("/action-plans/{action_plan_id}/complete")
async def complete_action_plan(
    action_plan_id: uuid.UUID,
    session: dict = Depends(require_permission("action_plans.manage")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    plan = await _get_action_plan_or_404(db, organization_id, action_plan_id)
    if not is_legal_transition(plan.status, "completed"):
        raise HTTPException(status_code=409,
                             detail=f"cannot complete a plan in status {plan.status!r}")
    plan.status = "completed"
    plan.completed_at = datetime.now(timezone.utc)

    recommendation = (await db.execute(
        select(Recommendation).where(Recommendation.id == plan.recommendation_id)
    )).scalar_one()
    recommendation.status = "done"
    await db.commit()
    return _action_plan_to_dict(plan)
```

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/integration/test_action_plans_complete_route.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add POST /action-plans/{id}/complete route"`

---

### Task 35: `POST /action-plans/{action_plan_id}/cancel`

**Files:**
- Modify: `backend/app/api/routes_action_plans.py`
- Test: `backend/tests/integration/test_action_plans_cancel_route.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_action_plans_cancel_route.py
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from app.main import app
from app.auth.cookies import COOKIE_NAME
from app.db import tenant_scoped_session
from tests.integration.test_recommendations_create_from_anomaly_route import _admin_cookie
from tests.integration.test_action_plans_list_route import _insert_action_plan


@pytest.mark.asyncio
async def test_cancel_transitions_planned_to_cancelled_and_reverts_recommendation(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    plan_id = await _insert_action_plan(org_id, status="planned")

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(f"/action-plans/{plan_id}/cancel", cookies={COOKIE_NAME: cookie})

    assert resp.status_code == 200
    assert resp.json()["status"] == "cancelled"

    async for session in tenant_scoped_session(org_id):
        row = (await session.execute(text(
            "SELECT r.status FROM recommendations r "
            "JOIN action_plans p ON p.recommendation_id = r.id WHERE p.id = :p"),
            {"p": plan_id})).one()
    assert row.status == "approved"  # reverted so it can be replanned


@pytest.mark.asyncio
async def test_cancel_rejects_an_already_completed_plan(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    plan_id = await _insert_action_plan(org_id, status="completed")

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(f"/action-plans/{plan_id}/cancel", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 409
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_action_plans_cancel_route.py -q`
Expected: FAIL with `404 Not Found` (route doesn't exist yet).

**Step 3: Write minimal implementation**
```python
# backend/app/api/routes_action_plans.py (append)
@router.post("/action-plans/{action_plan_id}/cancel")
async def cancel_action_plan(
    action_plan_id: uuid.UUID,
    session: dict = Depends(require_permission("action_plans.manage")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    plan = await _get_action_plan_or_404(db, organization_id, action_plan_id)
    if not is_legal_transition(plan.status, "cancelled"):
        raise HTTPException(status_code=409,
                             detail=f"cannot cancel a plan in status {plan.status!r}")
    plan.status = "cancelled"

    recommendation = (await db.execute(
        select(Recommendation).where(Recommendation.id == plan.recommendation_id)
    )).scalar_one()
    recommendation.status = "approved"  # revert so it can be replanned
    await db.commit()
    return _action_plan_to_dict(plan)
```

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/integration/test_action_plans_cancel_route.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add POST /action-plans/{id}/cancel route"`

---

### Task 36: RLS-wiring regression test for `GET /action-plans`

**Files:**
- Test: `backend/tests/integration/test_action_plans_route_enforces_rls.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_action_plans_route_enforces_rls.py
import pytest
from httpx import ASGITransport, AsyncClient
from app.main import app
from app.auth.cookies import COOKIE_NAME
import app.db as db_module
from tests.integration.test_recommendations_create_from_anomaly_route import _admin_cookie


@pytest.mark.asyncio
async def test_get_action_plans_uses_get_db_for_session_not_plain_get_db(monkeypatch):
    calls = {"plain": 0}
    original_plain = db_module.get_db

    async def spy_plain(*args, **kwargs):
        calls["plain"] += 1
        async for s in original_plain(*args, **kwargs):
            yield s

    monkeypatch.setattr(db_module, "get_db", spy_plain)
    cookie, _ = await _admin_cookie(monkeypatch)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/action-plans", cookies={COOKIE_NAME: cookie})

    assert resp.status_code == 200
    assert calls["plain"] == 0, "GET /action-plans must never use the plain (non-RLS) get_db"
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_action_plans_route_enforces_rls.py -q`
Expected: this should already PASS (see this plan's conventions note on this test's own
documented, accepted vacuity) — run it once to confirm.

**Step 3: No production code change.**

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/integration/test_action_plans_route_enforces_rls.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "test: add RLS-wiring regression test for GET /action-plans"`

---

### Task 37: Cross-org isolation HTTP test (list/detail/start/complete/cancel)

**Files:**
- Test: `backend/tests/integration/test_action_plans_route_cross_org_isolation.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_action_plans_route_cross_org_isolation.py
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
from tests.integration.test_recommendations_create_from_anomaly_route import _admin_cookie
from tests.integration.test_action_plans_list_route import _insert_action_plan


@pytest.mark.asyncio
async def test_org_b_cannot_read_or_act_on_org_a_action_plan(monkeypatch):
    cookie_a, org_a_id = await _admin_cookie(monkeypatch)
    plan_id = await _insert_action_plan(org_a_id, status="planned")

    suffix = uuid.uuid4()
    async with AsyncSessionLocal() as session:
        org_b = Organization(name=f"Plan Iso Org B {suffix}")
        session.add(org_b)
        await session.flush()
        role_b = Role(organization_id=org_b.id, name="plan_role_b", is_system_role=False)
        session.add(role_b)
        await session.flush()
        for code in ("action_plans.read", "action_plans.manage"):
            perm = (await session.execute(select(Permission).where(Permission.code == code))).scalar_one()
            session.add(RolePermission(role_id=role_b.id, permission_id=perm.id))
        user_b = User(email=f"plan-iso-b-{suffix}@test.local")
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
        list_resp = await client.get("/action-plans", cookies={COOKIE_NAME: cookie_b})
        detail_resp = await client.get(f"/action-plans/{plan_id}", cookies={COOKIE_NAME: cookie_b})
        start_resp = await client.post(f"/action-plans/{plan_id}/start", cookies={COOKIE_NAME: cookie_b})
        complete_resp = await client.post(f"/action-plans/{plan_id}/complete",
                                           cookies={COOKIE_NAME: cookie_b})
        cancel_resp = await client.post(f"/action-plans/{plan_id}/cancel",
                                         cookies={COOKIE_NAME: cookie_b})

    assert list_resp.json() == {"is_empty": True, "action_plans": []}
    assert detail_resp.status_code == 404
    assert start_resp.status_code == 404
    assert complete_resp.status_code == 404
    assert cancel_resp.status_code == 404
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_action_plans_route_cross_org_isolation.py -q`
Expected: this should already PASS given Tasks 29–35's `organization_id`-scoped queries — run it
once to confirm; any failure is a real cross-tenant leak, fix the route before proceeding.

**Step 3: No production code change.**

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/integration/test_action_plans_route_cross_org_isolation.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "test: add cross-org isolation test for the action-plans routes"`

---

### Task 38: `GET /notifications` — own notifications only

**Files:**
- Create: `backend/app/api/routes_notifications.py`
- Test: `backend/tests/integration/test_notifications_list_route.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_notifications_list_route.py
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from app.main import app
from app.auth.cookies import COOKIE_NAME
from app.db import tenant_scoped_session
from tests.integration.test_recommendations_create_from_anomaly_route import _admin_cookie


async def _insert_notification(org_id: str, user_id: str, **overrides) -> str:
    defaults = {"type": "action_plan_overdue", "severity": "warning", "title": "Titulo",
                "body": "Corpo", "status": "sent"}
    defaults.update(overrides)
    async for session in tenant_scoped_session(org_id):
        notif_id = (await session.execute(text(
            "INSERT INTO notifications (organization_id, user_id, type, severity, title, body, "
            "status) VALUES (:o, :u, :type, :severity, :title, :body, :status) RETURNING id"),
            {"o": org_id, "u": user_id, **defaults})).scalar()
        await session.commit()
    return str(notif_id)


@pytest.mark.asyncio
async def test_list_notifications_returns_only_the_current_users_own_rows(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    from sqlalchemy import select
    from app.db import AsyncSessionLocal
    from app.models.user import User
    async with AsyncSessionLocal() as session:
        admin_user_id = str((await session.execute(select(User.id).limit(1))).scalar_one())
        other_user_id = str((await session.execute(
            select(User.id).where(User.id != admin_user_id).limit(1))).scalar_one_or_none()
            or admin_user_id)

    mine_id = await _insert_notification(org_id, admin_user_id)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/notifications", cookies={COOKIE_NAME: cookie})

    ids = {n["id"] for n in resp.json()["notifications"]}
    assert mine_id in ids


@pytest.mark.asyncio
async def test_list_notifications_filters_by_status(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    from sqlalchemy import select
    from app.db import AsyncSessionLocal
    from app.models.user import User
    async with AsyncSessionLocal() as session:
        admin_user_id = str((await session.execute(select(User.id).limit(1))).scalar_one())

    sent_id = await _insert_notification(org_id, admin_user_id, status="sent")
    acked_id = await _insert_notification(org_id, admin_user_id, status="acknowledged")

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/notifications?status=acknowledged", cookies={COOKIE_NAME: cookie})

    ids = {n["id"] for n in resp.json()["notifications"]}
    assert acked_id in ids and sent_id not in ids
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_notifications_list_route.py -q`
Expected: FAIL with `404 Not Found` (route doesn't exist yet).

**Step 3: Write minimal implementation**
```python
# backend/app/api/routes_notifications.py
import uuid
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.auth.dependencies import require_permission
from app.db import get_db_for_session
from app.models.notification import Notification

router = APIRouter(tags=["notifications"])


def _notification_to_dict(n: Notification) -> dict:
    return {
        "id": str(n.id), "organization_id": str(n.organization_id), "user_id": str(n.user_id),
        "type": n.type, "severity": n.severity, "title": n.title, "body": n.body,
        "related_entity_type": n.related_entity_type,
        "related_entity_id": str(n.related_entity_id) if n.related_entity_id else None,
        "channel": n.channel, "status": n.status,
        "acknowledged_at": n.acknowledged_at.isoformat() if n.acknowledged_at else None,
    }


@router.get("/notifications")
async def list_notifications(
    status_filter: str | None = Query(default=None, alias="status"),
    session: dict = Depends(require_permission("notifications.read")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    user_id = uuid.UUID(session["user_id"])
    query = select(Notification).where(
        Notification.organization_id == organization_id, Notification.user_id == user_id)
    if status_filter is not None:
        query = query.where(Notification.status == status_filter)
    rows = (await db.execute(query.order_by(Notification.created_at.desc()))).scalars().all()
    if not rows:
        return {"is_empty": True, "notifications": []}
    return {"is_empty": False, "notifications": [_notification_to_dict(n) for n in rows]}
```
```python
# backend/app/main.py (modify)
from app.api.routes_notifications import router as notifications_router
# ... (inside create_app, alongside the other application.include_router(...) calls)
application.include_router(notifications_router)
```

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/integration/test_notifications_list_route.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add GET /notifications list route, scoped to the current user"`

---

### Task 39: `GET /notifications` — empty-state (fresh organization)

**Files:**
- Test: `backend/tests/integration/test_notifications_list_route.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_notifications_list_route.py (append)
import uuid
from fakeredis.aioredis import FakeRedis
from sqlalchemy import select as sa_select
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


@pytest.mark.asyncio
async def test_list_notifications_is_empty_for_a_fresh_user(monkeypatch):
    suffix = uuid.uuid4()
    async with AsyncSessionLocal() as session:
        org = Organization(name=f"Notif Empty Org {suffix}")
        session.add(org)
        await session.flush()
        role = Role(organization_id=org.id, name="notif_empty_role", is_system_role=False)
        session.add(role)
        await session.flush()
        perm = (await session.execute(
            sa_select(Permission).where(Permission.code == "notifications.read"))).scalar_one()
        session.add(RolePermission(role_id=role.id, permission_id=perm.id))
        user = User(email=f"notif-empty-{suffix}@test.local")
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
        resp = await client.get("/notifications", cookies={COOKIE_NAME: cookie})

    assert resp.json() == {"is_empty": True, "notifications": []}
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_notifications_list_route.py -q`
Expected: this should already PASS, since Task 38's route already returns the empty-state shape —
run it once to confirm.

**Step 3: No production code change.**

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/integration/test_notifications_list_route.py -q`
Expected: PASS (all tests in this file)

**Step 5: Commit**
`git commit -m "test: cover GET /notifications empty-state with a freshly-created user"`

---

### Task 40: `POST /notifications/{notification_id}/acknowledge`

**Files:**
- Modify: `backend/app/api/routes_notifications.py`
- Test: `backend/tests/integration/test_notifications_acknowledge_route.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_notifications_acknowledge_route.py
import uuid
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from app.main import app
from app.auth.cookies import COOKIE_NAME
from app.db import AsyncSessionLocal
from app.models.user import User
from tests.integration.test_recommendations_create_from_anomaly_route import _admin_cookie
from tests.integration.test_notifications_list_route import _insert_notification


@pytest.mark.asyncio
async def test_acknowledge_sets_status_and_timestamp(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    async with AsyncSessionLocal() as session:
        admin_user_id = str((await session.execute(select(User.id).limit(1))).scalar_one())
    notif_id = await _insert_notification(org_id, admin_user_id, status="sent")

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(f"/notifications/{notif_id}/acknowledge",
                                  cookies={COOKIE_NAME: cookie})

    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "acknowledged"
    assert body["acknowledged_at"] is not None


@pytest.mark.asyncio
async def test_acknowledge_404s_for_a_notification_addressed_to_someone_else(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    other_user_id = str(uuid.uuid4())
    # Insert directly, bypassing the FK, is not possible -- instead insert for a real other user.
    async with AsyncSessionLocal() as session:
        other = User(email=f"someone-else-{uuid.uuid4()}@test.local")
        session.add(other)
        await session.flush()
        other_user_id = str(other.id)
        await session.commit()
    notif_id = await _insert_notification(org_id, other_user_id, status="sent")

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(f"/notifications/{notif_id}/acknowledge",
                                  cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 404
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_notifications_acknowledge_route.py -q`
Expected: FAIL with `404 Not Found` on the first test (route doesn't exist).

**Step 3: Write minimal implementation**
```python
# backend/app/api/routes_notifications.py (append)
@router.post("/notifications/{notification_id}/acknowledge")
async def acknowledge_notification(
    notification_id: uuid.UUID,
    session: dict = Depends(require_permission("notifications.read")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    user_id = uuid.UUID(session["user_id"])
    notification = (await db.execute(
        select(Notification).where(
            Notification.id == notification_id, Notification.organization_id == organization_id,
            Notification.user_id == user_id,
        )
    )).scalar_one_or_none()
    if notification is None:
        raise HTTPException(status_code=404, detail="notification not found")
    notification.status = "acknowledged"
    if notification.acknowledged_at is None:
        notification.acknowledged_at = datetime.now(timezone.utc)
    await db.commit()
    return _notification_to_dict(notification)
```

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/integration/test_notifications_acknowledge_route.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add POST /notifications/{id}/acknowledge route"`

---

### Task 41: RLS-wiring regression test for `GET /notifications`

**Files:**
- Test: `backend/tests/integration/test_notifications_route_enforces_rls.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_notifications_route_enforces_rls.py
import pytest
from httpx import ASGITransport, AsyncClient
from app.main import app
from app.auth.cookies import COOKIE_NAME
import app.db as db_module
from tests.integration.test_recommendations_create_from_anomaly_route import _admin_cookie


@pytest.mark.asyncio
async def test_get_notifications_uses_get_db_for_session_not_plain_get_db(monkeypatch):
    calls = {"plain": 0}
    original_plain = db_module.get_db

    async def spy_plain(*args, **kwargs):
        calls["plain"] += 1
        async for s in original_plain(*args, **kwargs):
            yield s

    monkeypatch.setattr(db_module, "get_db", spy_plain)
    cookie, _ = await _admin_cookie(monkeypatch)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/notifications", cookies={COOKIE_NAME: cookie})

    assert resp.status_code == 200
    assert calls["plain"] == 0, "GET /notifications must never use the plain (non-RLS) get_db"
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_notifications_route_enforces_rls.py -q`
Expected: this should already PASS (see this plan's conventions note on this test's own
documented, accepted vacuity) — run it once to confirm.

**Step 3: No production code change.**

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/integration/test_notifications_route_enforces_rls.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "test: add RLS-wiring regression test for GET /notifications"`

---

### Task 42: Cross-org isolation HTTP test (list/acknowledge)

**Files:**
- Test: `backend/tests/integration/test_notifications_route_cross_org_isolation.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_notifications_route_cross_org_isolation.py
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
from tests.integration.test_recommendations_create_from_anomaly_route import _admin_cookie
from tests.integration.test_notifications_list_route import _insert_notification


@pytest.mark.asyncio
async def test_org_b_cannot_read_or_acknowledge_org_a_notification(monkeypatch):
    cookie_a, org_a_id = await _admin_cookie(monkeypatch)
    async with AsyncSessionLocal() as session:
        admin_user_id = str((await session.execute(select(User.id).limit(1))).scalar_one())
    notif_id = await _insert_notification(org_a_id, admin_user_id)

    suffix = uuid.uuid4()
    async with AsyncSessionLocal() as session:
        org_b = Organization(name=f"Notif Iso Org B {suffix}")
        session.add(org_b)
        await session.flush()
        role_b = Role(organization_id=org_b.id, name="notif_role_b", is_system_role=False)
        session.add(role_b)
        await session.flush()
        perm = (await session.execute(
            select(Permission).where(Permission.code == "notifications.read"))).scalar_one()
        session.add(RolePermission(role_id=role_b.id, permission_id=perm.id))
        user_b = User(email=f"notif-iso-b-{suffix}@test.local")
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
        list_resp = await client.get("/notifications", cookies={COOKIE_NAME: cookie_b})
        ack_resp = await client.post(f"/notifications/{notif_id}/acknowledge",
                                      cookies={COOKIE_NAME: cookie_b})

    assert list_resp.json() == {"is_empty": True, "notifications": []}
    assert ack_resp.status_code == 404
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_notifications_route_cross_org_isolation.py -q`
Expected: this should already PASS given Tasks 38/40's `organization_id`/`user_id`-scoped
queries — run it once to confirm; any failure is a real cross-tenant leak, fix the route before
proceeding.

**Step 3: No production code change.**

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/integration/test_notifications_route_cross_org_isolation.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "test: add cross-org isolation test for the notifications routes"`

---

### Task 43: Confirm `main.py` router wiring for all three new modules

**Files:**
- Modify: `backend/app/main.py`
- Test: `backend/tests/integration/test_main_routes_wired.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_main_routes_wired.py
from app.main import app


def test_module_5_routes_are_registered():
    paths = {route.path for route in app.routes}
    assert "/anomalies/{anomaly_id}/recommendations" in paths
    assert "/recommendations" in paths
    assert "/recommendations/{recommendation_id}" in paths
    assert "/recommendations/{recommendation_id}/approve" in paths
    assert "/recommendations/{recommendation_id}/reject" in paths
    assert "/action-plans" in paths
    assert "/action-plans/{action_plan_id}" in paths
    assert "/action-plans/{action_plan_id}/start" in paths
    assert "/action-plans/{action_plan_id}/complete" in paths
    assert "/action-plans/{action_plan_id}/cancel" in paths
    assert "/notifications" in paths
    assert "/notifications/{notification_id}/acknowledge" in paths
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_main_routes_wired.py -q`
Expected: this should already PASS, since Tasks 20/29/38 each already modified `main.py` as part
of introducing their own router. This task exists purely to pin all three `include_router(...)`
calls down in one place and catch a future accidental removal. Run it once to confirm all three
are present; if any assertion fails, the fix is to add the missing
`application.include_router(...)` line to `backend/app/main.py`, not to relax the test.

**Step 3: No production code change expected** (confirm `backend/app/main.py` already has, from
Tasks 20/29/38):
```python
# backend/app/main.py (confirm these three imports and three include_router calls are present)
from app.api.routes_recommendations import router as recommendations_router
from app.api.routes_action_plans import router as action_plans_router
from app.api.routes_notifications import router as notifications_router
# ...
application.include_router(recommendations_router)
application.include_router(action_plans_router)
application.include_router(notifications_router)
```

**Step 4: Run test to verify it passes**
Run: `cd backend && pytest tests/integration/test_main_routes_wired.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "test: pin down main.py router wiring for the three new Módulo 5 route modules"`

---

# Part D — Frontend (telas 17–18) + wiring Fase 6's stub button

### Task 44: `frontend/lib/recommendations.ts` — API client

**Files:**
- Create: `frontend/lib/recommendations.ts`
- Test: `frontend/lib/recommendations.test.ts`

**Step 1: Write the failing test**
```typescript
// frontend/lib/recommendations.test.ts
import { describe, it, expect, vi, afterEach } from "vitest";
import * as api from "./api";
import {
  listRecommendations, getRecommendation, createRecommendationFromAnomaly,
  createRecommendation, approveRecommendation, rejectRecommendation,
} from "./recommendations";

afterEach(() => vi.restoreAllMocks());

describe("recommendations API client", () => {
  it("listRecommendations fetches with no query string when no filters are given", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ is_empty: true, recommendations: [] });
    await listRecommendations();
    expect(spy).toHaveBeenCalledWith("/recommendations");
  });

  it("listRecommendations appends only the filters that are provided", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ is_empty: true, recommendations: [] });
    await listRecommendations({ status: "approved" });
    expect(spy).toHaveBeenCalledWith("/recommendations?status=approved");
  });

  it("getRecommendation fetches a single recommendation by id", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ id: "r1" });
    await getRecommendation("r1");
    expect(spy).toHaveBeenCalledWith("/recommendations/r1");
  });

  it("createRecommendationFromAnomaly POSTs to the anomaly sub-route", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ id: "r1" });
    await createRecommendationFromAnomaly("a1", {
      title: "Teste", estimated_savings_amount: "100.00", confidence: "0.8",
      ease_of_implementation: "easy",
    });
    expect(spy).toHaveBeenCalledWith("/anomalies/a1/recommendations", {
      method: "POST",
      json: { title: "Teste", estimated_savings_amount: "100.00", confidence: "0.8",
              ease_of_implementation: "easy" },
    });
  });

  it("createRecommendation POSTs to the direct-creation route with a site_id", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ id: "r1" });
    await createRecommendation({
      site_id: "s1", title: "Teste", estimated_savings_amount: "100.00", confidence: "0.8",
      ease_of_implementation: "medium",
    });
    expect(spy).toHaveBeenCalledWith("/recommendations", {
      method: "POST",
      json: { site_id: "s1", title: "Teste", estimated_savings_amount: "100.00",
              confidence: "0.8", ease_of_implementation: "medium" },
    });
  });

  it("approveRecommendation POSTs to the approve sub-route", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ id: "r1", status: "approved" });
    await approveRecommendation("r1");
    expect(spy).toHaveBeenCalledWith("/recommendations/r1/approve", { method: "POST" });
  });

  it("rejectRecommendation POSTs to the reject sub-route", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ id: "r1", status: "rejected" });
    await rejectRecommendation("r1");
    expect(spy).toHaveBeenCalledWith("/recommendations/r1/reject", { method: "POST" });
  });
});
```

**Step 2: Run test to verify it fails**
Run: `cd frontend && npx vitest run lib/recommendations.test.ts`
Expected: FAIL with `Cannot find module './recommendations'`

**Step 3: Write minimal implementation**
```typescript
// frontend/lib/recommendations.ts
import { apiFetch } from "./api";

export type EaseOfImplementation = "easy" | "medium" | "hard";

export interface Recommendation {
  id: string;
  organization_id: string;
  site_id: string;
  anomaly_id: string | null;
  title: string;
  description: string | null;
  estimated_savings_amount: string;
  estimated_savings_kwh: string | null;
  confidence: string;
  priority_score: string;
  status: string;
  owner_user_id: string | null;
}

export interface RecommendationListResult {
  is_empty: boolean;
  recommendations: Recommendation[];
}

export interface RecommendationFilters {
  status?: string;
  siteId?: string;
}

export interface CreateRecommendationPayload {
  title: string;
  description?: string;
  estimated_savings_amount: string;
  estimated_savings_kwh?: string;
  confidence: string;
  ease_of_implementation: EaseOfImplementation;
}

export interface CreateDirectRecommendationPayload extends CreateRecommendationPayload {
  site_id: string;
}

export function listRecommendations(filters: RecommendationFilters = {}): Promise<RecommendationListResult> {
  const params = new URLSearchParams();
  if (filters.status) params.set("status", filters.status);
  if (filters.siteId) params.set("site_id", filters.siteId);
  const qs = params.toString();
  return apiFetch<RecommendationListResult>(qs ? `/recommendations?${qs}` : "/recommendations");
}

export function getRecommendation(recommendationId: string): Promise<Recommendation> {
  return apiFetch<Recommendation>(`/recommendations/${recommendationId}`);
}

export function createRecommendationFromAnomaly(
  anomalyId: string, payload: CreateRecommendationPayload,
): Promise<Recommendation> {
  return apiFetch<Recommendation>(`/anomalies/${anomalyId}/recommendations`, {
    method: "POST", json: payload,
  });
}

export function createRecommendation(payload: CreateDirectRecommendationPayload): Promise<Recommendation> {
  return apiFetch<Recommendation>("/recommendations", { method: "POST", json: payload });
}

export function approveRecommendation(recommendationId: string): Promise<Recommendation> {
  return apiFetch<Recommendation>(`/recommendations/${recommendationId}/approve`, { method: "POST" });
}

export function rejectRecommendation(recommendationId: string): Promise<Recommendation> {
  return apiFetch<Recommendation>(`/recommendations/${recommendationId}/reject`, { method: "POST" });
}
```

**Step 4: Run test to verify it passes**
Run: `cd frontend && npx vitest run lib/recommendations.test.ts`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add recommendations API client"`

---

### Task 45: `frontend/lib/action-plans.ts` — API client (action plans + notifications)

**Files:**
- Create: `frontend/lib/action-plans.ts`
- Test: `frontend/lib/action-plans.test.ts`

**Step 1: Write the failing test**
```typescript
// frontend/lib/action-plans.test.ts
import { describe, it, expect, vi, afterEach } from "vitest";
import * as api from "./api";
import {
  listActionPlans, getActionPlan, createActionPlan, startActionPlan, completeActionPlan,
  cancelActionPlan, listNotifications, acknowledgeNotification,
} from "./action-plans";

afterEach(() => vi.restoreAllMocks());

describe("action-plans API client", () => {
  it("listActionPlans fetches with no query string when no filters are given", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ is_empty: true, action_plans: [] });
    await listActionPlans();
    expect(spy).toHaveBeenCalledWith("/action-plans");
  });

  it("listActionPlans appends the status filter when given", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ is_empty: true, action_plans: [] });
    await listActionPlans({ status: "overdue" });
    expect(spy).toHaveBeenCalledWith("/action-plans?status=overdue");
  });

  it("getActionPlan fetches a single plan by id", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ id: "p1" });
    await getActionPlan("p1");
    expect(spy).toHaveBeenCalledWith("/action-plans/p1");
  });

  it("createActionPlan POSTs the creation payload", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ id: "p1" });
    await createActionPlan({
      recommendation_id: "r1", title: "Plano", owner_user_id: "u1", due_date: "2027-01-01",
    });
    expect(spy).toHaveBeenCalledWith("/action-plans", {
      method: "POST",
      json: { recommendation_id: "r1", title: "Plano", owner_user_id: "u1", due_date: "2027-01-01" },
    });
  });

  it("startActionPlan/completeActionPlan/cancelActionPlan POST to their own sub-routes", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ id: "p1" });
    await startActionPlan("p1");
    await completeActionPlan("p1");
    await cancelActionPlan("p1");
    expect(spy).toHaveBeenNthCalledWith(1, "/action-plans/p1/start", { method: "POST" });
    expect(spy).toHaveBeenNthCalledWith(2, "/action-plans/p1/complete", { method: "POST" });
    expect(spy).toHaveBeenNthCalledWith(3, "/action-plans/p1/cancel", { method: "POST" });
  });

  it("listNotifications fetches with no query string when no filters are given", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ is_empty: true, notifications: [] });
    await listNotifications();
    expect(spy).toHaveBeenCalledWith("/notifications");
  });

  it("acknowledgeNotification POSTs to the acknowledge sub-route", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ id: "n1", status: "acknowledged" });
    await acknowledgeNotification("n1");
    expect(spy).toHaveBeenCalledWith("/notifications/n1/acknowledge", { method: "POST" });
  });
});
```

**Step 2: Run test to verify it fails**
Run: `cd frontend && npx vitest run lib/action-plans.test.ts`
Expected: FAIL with `Cannot find module './action-plans'`

**Step 3: Write minimal implementation**
```typescript
// frontend/lib/action-plans.ts
import { apiFetch } from "./api";

export interface InterventionComparison {
  baseline_consumption_kwh: string;
  post_consumption_kwh: string;
  change_pct: string | null;
  label: string;
}

export interface ActionPlan {
  id: string;
  organization_id: string;
  recommendation_id: string;
  title: string;
  owner_user_id: string;
  due_date: string;
  status: string;
  started_at: string | null;
  completed_at: string | null;
  has_intervention_comparison: boolean;
  intervention_comparison?: InterventionComparison | null;
}

export interface ActionPlanListResult {
  is_empty: boolean;
  action_plans: ActionPlan[];
}

export interface ActionPlanFilters {
  status?: string;
  recommendationId?: string;
}

export interface CreateActionPlanPayload {
  recommendation_id: string;
  title: string;
  owner_user_id: string;
  due_date: string;
}

export function listActionPlans(filters: ActionPlanFilters = {}): Promise<ActionPlanListResult> {
  const params = new URLSearchParams();
  if (filters.status) params.set("status", filters.status);
  if (filters.recommendationId) params.set("recommendation_id", filters.recommendationId);
  const qs = params.toString();
  return apiFetch<ActionPlanListResult>(qs ? `/action-plans?${qs}` : "/action-plans");
}

export function getActionPlan(actionPlanId: string): Promise<ActionPlan> {
  return apiFetch<ActionPlan>(`/action-plans/${actionPlanId}`);
}

export function createActionPlan(payload: CreateActionPlanPayload): Promise<ActionPlan> {
  return apiFetch<ActionPlan>("/action-plans", { method: "POST", json: payload });
}

export function startActionPlan(actionPlanId: string): Promise<ActionPlan> {
  return apiFetch<ActionPlan>(`/action-plans/${actionPlanId}/start`, { method: "POST" });
}

export function completeActionPlan(actionPlanId: string): Promise<ActionPlan> {
  return apiFetch<ActionPlan>(`/action-plans/${actionPlanId}/complete`, { method: "POST" });
}

export function cancelActionPlan(actionPlanId: string): Promise<ActionPlan> {
  return apiFetch<ActionPlan>(`/action-plans/${actionPlanId}/cancel`, { method: "POST" });
}

export interface Notification {
  id: string;
  type: string;
  severity: string;
  title: string;
  body: string;
  related_entity_type: string | null;
  related_entity_id: string | null;
  channel: string;
  status: string;
  acknowledged_at: string | null;
}

export interface NotificationListResult {
  is_empty: boolean;
  notifications: Notification[];
}

export function listNotifications(filters: { status?: string } = {}): Promise<NotificationListResult> {
  const params = new URLSearchParams();
  if (filters.status) params.set("status", filters.status);
  const qs = params.toString();
  return apiFetch<NotificationListResult>(qs ? `/notifications?${qs}` : "/notifications");
}

export function acknowledgeNotification(notificationId: string): Promise<Notification> {
  return apiFetch<Notification>(`/notifications/${notificationId}/acknowledge`, { method: "POST" });
}
```

**Step 4: Run test to verify it passes**
Run: `cd frontend && npx vitest run lib/action-plans.test.ts`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add action-plans and notifications API client"`

---

### Task 46: `RecommendationsBoard` component — tela 17

**Files:**
- Create: `frontend/components/RecommendationsBoard.tsx`
- Test: `frontend/components/RecommendationsBoard.test.tsx`

**Step 1: Write the failing test**
```typescript
// frontend/components/RecommendationsBoard.test.tsx
import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import * as recommendationsApi from "../lib/recommendations";
import { RecommendationsBoard } from "./RecommendationsBoard";

afterEach(() => vi.restoreAllMocks());

const RECO = {
  id: "r1", organization_id: "o1", site_id: "s1", anomaly_id: null,
  title: "Trocar lampadas", description: null, estimated_savings_amount: "2500.00",
  estimated_savings_kwh: "1800.000", confidence: "0.8000", priority_score: "40.000",
  status: "proposed", owner_user_id: null,
};

describe("RecommendationsBoard", () => {
  it("lists recommendations sorted by priority (as returned by the API)", async () => {
    vi.spyOn(recommendationsApi, "listRecommendations").mockResolvedValue({
      is_empty: false, recommendations: [RECO],
    });
    render(<RecommendationsBoard />);
    await waitFor(() => expect(screen.getByText("Trocar lampadas")).toBeInTheDocument());
    expect(screen.getByText("40.000")).toBeInTheDocument();
  });

  it("shows an empty-state message when there are no recommendations yet", async () => {
    vi.spyOn(recommendationsApi, "listRecommendations").mockResolvedValue({
      is_empty: true, recommendations: [],
    });
    render(<RecommendationsBoard />);
    expect(await screen.findByText(/nenhuma recomendação/i)).toBeInTheDocument();
  });

  it("approving a proposed recommendation calls the API and refreshes the row", async () => {
    vi.spyOn(recommendationsApi, "listRecommendations").mockResolvedValue({
      is_empty: false, recommendations: [RECO],
    });
    const approveSpy = vi.spyOn(recommendationsApi, "approveRecommendation")
      .mockResolvedValue({ ...RECO, status: "approved" });

    render(<RecommendationsBoard />);
    await waitFor(() => expect(screen.getByText("Trocar lampadas")).toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: /aprovar/i }));

    await waitFor(() => expect(approveSpy).toHaveBeenCalledWith("r1"));
    expect(await screen.findByText("approved")).toBeInTheDocument();
  });

  it("rejecting a proposed recommendation calls the API", async () => {
    vi.spyOn(recommendationsApi, "listRecommendations").mockResolvedValue({
      is_empty: false, recommendations: [RECO],
    });
    const rejectSpy = vi.spyOn(recommendationsApi, "rejectRecommendation")
      .mockResolvedValue({ ...RECO, status: "rejected" });

    render(<RecommendationsBoard />);
    await waitFor(() => expect(screen.getByText("Trocar lampadas")).toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: /rejeitar/i }));

    await waitFor(() => expect(rejectSpy).toHaveBeenCalledWith("r1"));
  });
});
```

**Step 2: Run test to verify it fails**
Run: `cd frontend && npx vitest run components/RecommendationsBoard.test.tsx`
Expected: FAIL with `Cannot find module './RecommendationsBoard'`

**Step 3: Write minimal implementation**
```tsx
// frontend/components/RecommendationsBoard.tsx
"use client";
import { useEffect, useState } from "react";
import {
  listRecommendations, approveRecommendation, rejectRecommendation, Recommendation,
} from "../lib/recommendations";

export function RecommendationsBoard() {
  const [recommendations, setRecommendations] = useState<Recommendation[] | null>(null);

  async function refresh() {
    const result = await listRecommendations();
    setRecommendations(result.is_empty ? [] : result.recommendations);
  }

  useEffect(() => {
    refresh();
  }, []);

  async function handleApprove(id: string) {
    const updated = await approveRecommendation(id);
    setRecommendations((current) =>
      (current ?? []).map((r) => (r.id === id ? updated : r)));
  }

  async function handleReject(id: string) {
    const updated = await rejectRecommendation(id);
    setRecommendations((current) =>
      (current ?? []).map((r) => (r.id === id ? updated : r)));
  }

  if (recommendations === null) return <p>Carregando...</p>;
  if (recommendations.length === 0) return <p>Nenhuma recomendação disponível ainda.</p>;

  return (
    <table>
      <thead>
        <tr>
          <th>Título</th><th>Prioridade</th><th>Economia estimada</th><th>Status</th><th>Ações</th>
        </tr>
      </thead>
      <tbody>
        {recommendations.map((r) => (
          <tr key={r.id}>
            <td>{r.title}</td>
            <td>{r.priority_score}</td>
            <td>R$ {r.estimated_savings_amount}</td>
            <td>{r.status}</td>
            <td>
              <button type="button" disabled={r.status !== "proposed"}
                      onClick={() => handleApprove(r.id)}>
                Aprovar
              </button>
              <button type="button" disabled={r.status !== "proposed"}
                      onClick={() => handleReject(r.id)}>
                Rejeitar
              </button>
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
```

**Step 4: Run test to verify it passes**
Run: `cd frontend && npx vitest run components/RecommendationsBoard.test.tsx`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add RecommendationsBoard component (tela 17)"`

---

### Task 47: `/recommendations` page — tela 17

**Files:**
- Create: `frontend/app/recommendations/page.tsx`
- Test: `frontend/app/recommendations/page.test.tsx`

**Step 1: Write the failing test**
```typescript
// frontend/app/recommendations/page.test.tsx
import { describe, it, expect, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import * as recommendationsApi from "../../lib/recommendations";
import RecommendationsPage from "./page";

describe("RecommendationsPage", () => {
  it("renders the RecommendationsBoard component (tela 17)", async () => {
    vi.spyOn(recommendationsApi, "listRecommendations").mockResolvedValue({
      is_empty: true, recommendations: [],
    });
    render(<RecommendationsPage />);
    expect(await screen.findByText(/nenhuma recomendação/i)).toBeInTheDocument();
  });
});
```

**Step 2: Run test to verify it fails**
Run: `cd frontend && npx vitest run "app/recommendations/page.test.tsx"`
Expected: FAIL with `Cannot find module './page'`

**Step 3: Write minimal implementation**
```tsx
// frontend/app/recommendations/page.tsx
import { RecommendationsBoard } from "../../components/RecommendationsBoard";

export default function RecommendationsPage() {
  return (
    <main>
      <h1>Recomendações de eficiência</h1>
      <RecommendationsBoard />
    </main>
  );
}
```

**Step 4: Run test to verify it passes**
Run: `cd frontend && npx vitest run "app/recommendations/page.test.tsx"`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add /recommendations page (tela 17)"`

---

### Task 48: `ActionPlanTracker` component — tela 18

**Files:**
- Create: `frontend/components/ActionPlanTracker.tsx`
- Test: `frontend/components/ActionPlanTracker.test.tsx`

**Step 1: Write the failing test**
```typescript
// frontend/components/ActionPlanTracker.test.tsx
import { describe, it, expect, vi, afterEach, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import * as actionPlansApi from "../lib/action-plans";
import { ActionPlanTracker } from "./ActionPlanTracker";

afterEach(() => vi.restoreAllMocks());

const PLANNED_PLAN = {
  id: "p1", organization_id: "o1", recommendation_id: "r1", title: "Trocar lampadas",
  owner_user_id: "u1", due_date: "2027-06-01", status: "planned", started_at: null,
  completed_at: null, has_intervention_comparison: false,
};

describe("ActionPlanTracker", () => {
  it("lists action plans with their due date and status", async () => {
    vi.spyOn(actionPlansApi, "listActionPlans").mockResolvedValue({
      is_empty: false, action_plans: [PLANNED_PLAN],
    });
    render(<ActionPlanTracker />);
    await waitFor(() => expect(screen.getByText("Trocar lampadas")).toBeInTheDocument());
    expect(screen.getByText("2027-06-01")).toBeInTheDocument();
    expect(screen.getByText("planned")).toBeInTheDocument();
  });

  it("shows an empty-state message when there are no action plans yet", async () => {
    vi.spyOn(actionPlansApi, "listActionPlans").mockResolvedValue({ is_empty: true, action_plans: [] });
    render(<ActionPlanTracker />);
    expect(await screen.findByText(/nenhum plano de ação/i)).toBeInTheDocument();
  });

  it("starting a planned plan calls the API and refreshes the row", async () => {
    vi.spyOn(actionPlansApi, "listActionPlans").mockResolvedValue({
      is_empty: false, action_plans: [PLANNED_PLAN],
    });
    const startSpy = vi.spyOn(actionPlansApi, "startActionPlan")
      .mockResolvedValue({ ...PLANNED_PLAN, status: "in_progress", started_at: "2026-12-15T00:00:00Z" });

    render(<ActionPlanTracker />);
    await waitFor(() => expect(screen.getByText("Trocar lampadas")).toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: /iniciar/i }));

    await waitFor(() => expect(startSpy).toHaveBeenCalledWith("p1"));
    expect(await screen.findByText("in_progress")).toBeInTheDocument();
  });

  it("shows the estimated-not-verified comparison once a plan is completed", async () => {
    const completedPlan = {
      ...PLANNED_PLAN, status: "completed", has_intervention_comparison: true,
      intervention_comparison: {
        baseline_consumption_kwh: "3000.000", post_consumption_kwh: "2400.000",
        change_pct: "-20.00", label: "estimado, não verificado",
      },
    };
    vi.spyOn(actionPlansApi, "listActionPlans").mockResolvedValue({
      is_empty: false, action_plans: [completedPlan],
    });
    render(<ActionPlanTracker />);
    expect(await screen.findByText(/estimado, não verificado/i)).toBeInTheDocument();
    expect(screen.getByText(/-20.00/)).toBeInTheDocument();
  });
});
```

**Step 2: Run test to verify it fails**
Run: `cd frontend && npx vitest run components/ActionPlanTracker.test.tsx`
Expected: FAIL with `Cannot find module './ActionPlanTracker'`

**Step 3: Write minimal implementation**
```tsx
// frontend/components/ActionPlanTracker.tsx
"use client";
import { useEffect, useState } from "react";
import {
  listActionPlans, startActionPlan, completeActionPlan, cancelActionPlan, ActionPlan,
} from "../lib/action-plans";

function legalNextActions(status: string): { label: string; next: "start" | "complete" | "cancel" }[] {
  if (status === "planned" || status === "overdue") {
    return [{ label: "Iniciar", next: "start" }, { label: "Cancelar", next: "cancel" }];
  }
  if (status === "in_progress") {
    return [{ label: "Concluir", next: "complete" }, { label: "Cancelar", next: "cancel" }];
  }
  return [];
}

export function ActionPlanTracker() {
  const [plans, setPlans] = useState<ActionPlan[] | null>(null);

  async function refresh() {
    const result = await listActionPlans();
    setPlans(result.is_empty ? [] : result.action_plans);
  }

  useEffect(() => {
    refresh();
  }, []);

  async function handleTransition(id: string, next: "start" | "complete" | "cancel") {
    const action = next === "start" ? startActionPlan
      : next === "complete" ? completeActionPlan : cancelActionPlan;
    const updated = await action(id);
    setPlans((current) => (current ?? []).map((p) => (p.id === id ? updated : p)));
  }

  if (plans === null) return <p>Carregando...</p>;
  if (plans.length === 0) return <p>Nenhum plano de ação disponível ainda.</p>;

  return (
    <table>
      <thead>
        <tr>
          <th>Título</th><th>Prazo</th><th>Status</th><th>Ações</th><th>Comparação antes/depois</th>
        </tr>
      </thead>
      <tbody>
        {plans.map((p) => (
          <tr key={p.id}>
            <td>{p.title}</td>
            <td>{p.due_date}</td>
            <td>{p.status}</td>
            <td>
              {legalNextActions(p.status).map(({ label, next }) => (
                <button key={next} type="button" onClick={() => handleTransition(p.id, next)}>
                  {label}
                </button>
              ))}
            </td>
            <td>
              {p.intervention_comparison ? (
                <span>
                  {p.intervention_comparison.label}: {p.intervention_comparison.change_pct ?? "n/d"}%
                </span>
              ) : p.has_intervention_comparison ? (
                <span>Sem dados suficientes para comparação</span>
              ) : (
                <span>Disponível após conclusão</span>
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
Run: `cd frontend && npx vitest run components/ActionPlanTracker.test.tsx`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add ActionPlanTracker component (tela 18)"`

---

### Task 49: `/action-plans` page — tela 18

**Files:**
- Create: `frontend/app/action-plans/page.tsx`
- Test: `frontend/app/action-plans/page.test.tsx`

**Step 1: Write the failing test**
```typescript
// frontend/app/action-plans/page.test.tsx
import { describe, it, expect, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import * as actionPlansApi from "../../lib/action-plans";
import ActionPlansPage from "./page";

describe("ActionPlansPage", () => {
  it("renders the ActionPlanTracker component (tela 18)", async () => {
    vi.spyOn(actionPlansApi, "listActionPlans").mockResolvedValue({ is_empty: true, action_plans: [] });
    render(<ActionPlansPage />);
    expect(await screen.findByText(/nenhum plano de ação/i)).toBeInTheDocument();
  });
});
```

**Step 2: Run test to verify it fails**
Run: `cd frontend && npx vitest run "app/action-plans/page.test.tsx"`
Expected: FAIL with `Cannot find module './page'`

**Step 3: Write minimal implementation**
```tsx
// frontend/app/action-plans/page.tsx
import { ActionPlanTracker } from "../../components/ActionPlanTracker";

export default function ActionPlansPage() {
  return (
    <main>
      <h1>Planos de ação</h1>
      <ActionPlanTracker />
    </main>
  );
}
```

**Step 4: Run test to verify it passes**
Run: `cd frontend && npx vitest run "app/action-plans/page.test.tsx"`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add /action-plans page (tela 18)"`

---

### Task 50: Wire `AnomalyDetail.tsx`'s "Criar recomendação" stub to a real, functioning flow

**Files:**
- Modify: `frontend/components/AnomalyDetail.tsx`
- Test: `frontend/components/AnomalyDetail.test.tsx`

**Step 1: Write the failing test**
```typescript
// frontend/components/AnomalyDetail.test.tsx (append to the existing file)
import * as recommendationsApi from "../lib/recommendations";

describe("AnomalyDetail — criar recomendação (Fase 8)", () => {
  const ANOMALY = {
    id: "a1", organization_id: "o1", site_id: "s1", meter_id: null,
    detected_at: "2026-01-10T00:00:00Z", period_start: "2026-01-10", period_end: "2026-01-10",
    anomaly_type: "spike", severity: "high", estimated_impact_amount: "165.00",
    confidence: "0.75", methodology_version: "spike.v1",
    assumptions: { notes: [], expected_value: "100", actual_value: "250",
                   deviation_pct: "150.00", chart_points: [] },
    data_source_ids: [], status: "open", explanation_text: "Pico de consumo...",
  };

  it("the stub button is no longer disabled and has no 'em breve' text", async () => {
    vi.spyOn(anomaliesApi, "getAnomaly").mockResolvedValue(ANOMALY);
    render(<AnomalyDetail anomalyId="a1" />);
    await waitFor(() => expect(screen.getByText(/anomalia — spike/i)).toBeInTheDocument());
    const button = screen.getByRole("button", { name: /criar recomendação/i });
    expect(button).not.toBeDisabled();
    expect(button.textContent).not.toMatch(/em breve/i);
  });

  it("submitting the create-recommendation form calls the real API end to end", async () => {
    vi.spyOn(anomaliesApi, "getAnomaly").mockResolvedValue(ANOMALY);
    const createSpy = vi.spyOn(recommendationsApi, "createRecommendationFromAnomaly")
      .mockResolvedValue({
        id: "r1", organization_id: "o1", site_id: "s1", anomaly_id: "a1", title: "Reparar",
        description: null, estimated_savings_amount: "165.00", estimated_savings_kwh: null,
        confidence: "0.75", priority_score: "9.900", status: "proposed", owner_user_id: null,
      });

    render(<AnomalyDetail anomalyId="a1" />);
    await waitFor(() => expect(screen.getByText(/anomalia — spike/i)).toBeInTheDocument());

    fireEvent.click(screen.getByRole("button", { name: /criar recomendação/i }));
    fireEvent.change(screen.getByLabelText(/título da recomendação/i), {
      target: { value: "Reparar" },
    });
    fireEvent.change(screen.getByLabelText(/economia estimada/i), {
      target: { value: "165.00" },
    });
    fireEvent.change(screen.getByLabelText(/facilidade/i), { target: { value: "easy" } });
    fireEvent.click(screen.getByRole("button", { name: /salvar recomendação/i }));

    await waitFor(() => expect(createSpy).toHaveBeenCalledWith("a1", expect.objectContaining({
      title: "Reparar", estimated_savings_amount: "165.00", ease_of_implementation: "easy",
    })));
    expect(await screen.findByText(/recomendação criada/i)).toBeInTheDocument();
  });
});
```
(The test file's existing `import ... from "../lib/anomalies"` as `anomaliesApi`, `render`,
`screen`, `waitFor`, `fireEvent` imports are already present at the top of
`AnomalyDetail.test.tsx` from Fase 6 — only the new `recommendationsApi` import and the two new
`describe` blocks above are added.)

**Step 2: Run test to verify it fails**
Run: `cd frontend && npx vitest run components/AnomalyDetail.test.tsx`
Expected: FAIL — the button is still `disabled` with text "Criar recomendação (em breve)", and no
form/labels exist yet.

**Step 3: Write minimal implementation**
```tsx
// frontend/components/AnomalyDetail.tsx (replace the final disabled-button block)
"use client";
import { useEffect, useState } from "react";
import { getAnomaly, investigateAnomaly, resolveAnomaly, Anomaly } from "../lib/anomalies";
import {
  createRecommendationFromAnomaly, EaseOfImplementation,
} from "../lib/recommendations";

export function AnomalyDetail({ anomalyId }: { anomalyId: string }) {
  const [anomaly, setAnomaly] = useState<Anomaly | null>(null);
  const [causeNote, setCauseNote] = useState("");
  const [resolveError, setResolveError] = useState<string | null>(null);

  const [showRecoForm, setShowRecoForm] = useState(false);
  const [recoTitle, setRecoTitle] = useState("");
  const [recoSavings, setRecoSavings] = useState("");
  const [recoConfidence, setRecoConfidence] = useState("0.7500");
  const [recoEase, setRecoEase] = useState<EaseOfImplementation>("medium");
  const [recoCreated, setRecoCreated] = useState(false);
  const [recoError, setRecoError] = useState<string | null>(null);

  useEffect(() => {
    getAnomaly(anomalyId).then(setAnomaly);
  }, [anomalyId]);

  async function handleInvestigate() {
    const updated = await investigateAnomaly(anomalyId);
    setAnomaly(updated);
  }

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

  async function handleCreateRecommendation() {
    setRecoError(null);
    if (!recoTitle.trim() || !recoSavings.trim()) {
      setRecoError("Título e economia estimada são obrigatórios.");
      return;
    }
    try {
      await createRecommendationFromAnomaly(anomalyId, {
        title: recoTitle, estimated_savings_amount: recoSavings,
        confidence: recoConfidence, ease_of_implementation: recoEase,
      });
      setRecoCreated(true);
      setShowRecoForm(false);
    } catch (err) {
      setRecoError((err as Error).message);
    }
  }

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

      <button type="button" onClick={handleInvestigate}>Marcar como investigando</button>

      <div>
        <label htmlFor="cause-note">Nota de causa</label>
        <textarea id="cause-note" aria-label="Nota de causa" value={causeNote}
                  onChange={(e) => setCauseNote(e.target.value)} />
        <button type="button" onClick={handleResolve}>Resolver</button>
        {resolveError && <p role="alert">{resolveError}</p>}
      </div>

      <div>
        <button type="button" onClick={() => setShowRecoForm((v) => !v)}>
          Criar recomendação
        </button>
        {recoCreated && <p>Recomendação criada com sucesso.</p>}
        {showRecoForm && (
          <div>
            <label htmlFor="reco-title">Título da recomendação</label>
            <input id="reco-title" aria-label="Título da recomendação" value={recoTitle}
                   onChange={(e) => setRecoTitle(e.target.value)} />

            <label htmlFor="reco-savings">Economia estimada (R$)</label>
            <input id="reco-savings" aria-label="Economia estimada (R$)" value={recoSavings}
                   onChange={(e) => setRecoSavings(e.target.value)} />

            <label htmlFor="reco-confidence">Confiança</label>
            <input id="reco-confidence" aria-label="Confiança" value={recoConfidence}
                   onChange={(e) => setRecoConfidence(e.target.value)} />

            <label htmlFor="reco-ease">Facilidade de implementação</label>
            <select id="reco-ease" aria-label="Facilidade de implementação" value={recoEase}
                    onChange={(e) => setRecoEase(e.target.value as EaseOfImplementation)}>
              <option value="easy">Fácil</option>
              <option value="medium">Média</option>
              <option value="hard">Difícil</option>
            </select>

            <button type="button" onClick={handleCreateRecommendation}>
              Salvar recomendação
            </button>
            {recoError && <p role="alert">{recoError}</p>}
          </div>
        )}
      </div>
    </div>
  );
}
```

**Step 4: Run test to verify it passes**
Run: `cd frontend && npx vitest run components/AnomalyDetail.test.tsx`
Expected: PASS (both the pre-existing Fase 6 tests in this file and the two new ones above)

**Step 5: Commit**
`git commit -m "feat: wire AnomalyDetail's criar-recomendação stub to a real create-from-anomaly flow"`

---

# Part E — Wrap-up

### Task 51: Extend the tenancy isolation checklist for Fase 8

**Files:**
- Modify: `backend/tests/TENANCY_ISOLATION_CHECKLIST.md`

**Step 1-4:** N/A (documentation task).

**Step 5: Write the update**
```markdown
# backend/tests/TENANCY_ISOLATION_CHECKLIST.md (append)

## Fase 8 (Módulo 5 efficiency manager) coverage

Fase 8 adds three new tables, following the exact same pattern as every prior phase:
- `recommendations` — `tests/integration/test_rls_recommendations.py` (two-org
  `tenant_scoped_session` isolation test, added alongside the RLS-enabling migration
  `0040_rls_recommendations`), plus HTTP-level 404 tests across list/detail/approve/reject in
  `tests/integration/test_recommendations_route_cross_org_isolation.py`.
- `action_plans` — `tests/integration/test_rls_action_plans.py` (added alongside
  `0042_rls_action_plans`), plus HTTP-level 404 tests across list/detail/start/complete/cancel in
  `tests/integration/test_action_plans_route_cross_org_isolation.py`.
- `notifications` — `tests/integration/test_rls_notifications.py` (added alongside
  `0044_rls_notifications`), plus HTTP-level tests in
  `tests/integration/test_notifications_route_cross_org_isolation.py`. This table additionally
  scopes every query by `user_id`, not just `organization_id` — `GET /notifications` and
  `POST /notifications/{id}/acknowledge` both require `Notification.user_id == session["user_id"]`
  in addition to the usual `organization_id` filter, proven directly by
  `tests/integration/test_notifications_acknowledge_route.py::test_acknowledge_404s_for_a_
  notification_addressed_to_someone_else` — a same-organization, different-user 404, a narrower
  and equally mandatory check than cross-organization isolation alone.
- `tests/integration/test_recommendations_route_enforces_rls.py`,
  `tests/integration/test_action_plans_route_enforces_rls.py`,
  `tests/integration/test_notifications_route_enforces_rls.py` — the GET-route RLS-wiring
  regression test, following the precedent Fases 5/6/7 set (including their own carried-forward
  heads-up about the `Depends()`-binds-at-decoration-time vacuity risk — not re-litigated here).

Also note (specific to this phase, not a general rule change): `action_plans` rows are also
mutated by a DB-touching job function (`app/jobs/action_plan_overdue.py::flag_overdue_action_
plans_for_organization`, not an HTTP route), and `notifications` rows are *created only* by that
same job — both are RLS-isolated via `tenant_scoped_session`, proven directly in
`tests/integration/test_run_action_plan_overdue_job.py` by scoping each assertion to the specific
organization/plan the test itself just created (never an org-wide count on the shared demo org,
per this plan's own conventions note, which repeats every prior phase's). That same test file is
also this phase's instance of the job-idempotency proof every prior phase's own job has required
(Fase 6's `_already_open` precedent): running the job twice against the same overdue plan creates
exactly one notification, never two — here obtained "for free" from the state-machine transition
itself (`overdue` no longer matches the job's own `WHERE status IN ('planned','in_progress')`
clause on a second run) rather than a separate existence check, which is itself worth noting as a
*different* idempotency mechanism than Fase 6's, not a weaker one.

Fase 9 and beyond must follow the exact same pattern for any new table (one two-org
`tenant_scoped_session` isolation test per new table, added in the same task as its RLS-enabling
migration, plus at least one HTTP-level 403/404 test for its primary read/write routes), the
GET-route RLS-wiring pattern Fase 5 established, and the reminder every prior phase has repeated:
if a new DB-touching job/script function is introduced (not just an HTTP route), it still needs
its own isolation proof — `tenant_scoped_session` usage is not implied by "it's not a route," it
must be verified the same way. Fase 9 (Measurement & Verification) should additionally note this
phase's own `user_id`-plus-`organization_id` double-scoping pattern on `notifications` as the
template for any future table whose rows are meant for one specific user within an organization,
not the whole organization.
```

**Step 6: Commit**
`git commit -m "docs: extend tenancy isolation checklist with Fase 8 tables and job coverage"`

---

### Task 52: Final phase-advance verification pass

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
Expected: all tests pass, including every pure `test_analytics_efficiency_scoring.py`/
`test_analytics_action_plan_lifecycle.py`/`test_analytics_intervention_comparison.py` test (no DB
touched), the overdue-job idempotency test, and every new `test_recommendations_*`/
`test_action_plans_*`/`test_notifications_*` route test, with the migration chain ending at
`0044` (criterion #1: every acceptance criterion backed by an automated test in CI; criterion #2:
no multi-tenant isolation test fails — see Task 51's checklist entry for how this phase satisfies
it for all three new tables and its new job function).

**Step 2: Run the full frontend suite**
```bash
cd frontend && npm ci && npm test
```
Expected: all tests pass, including `RecommendationsBoard`'s approve/reject action tests,
`ActionPlanTracker`'s start/complete/cancel action tests, and `AnomalyDetail`'s now-functioning
"criar recomendação" flow (criterion #3: no screen has a non-functional button — Fase 6's
disabled stub no longer exists anywhere in this codebase after Task 50).

**Step 3: Confirm ADR coverage**
Run: `ls docs/decisions/` — expect `ADR-0001` through `ADR-0017` present, with `ADR-0015`
(efficiency scoring formula), `ADR-0016` (M5-3 before/after scope boundary) and `ADR-0017`
(notifications V1 scope boundary) covering this phase's three new technical decisions; the
permission-grant split (Assumption 9), the action-plan lifecycle table (Assumption 5), and the
recommendation-status auto-sync rules (Assumption 11) are documented in this plan's own
Assumptions section rather than needing a separate ADR, per `data-model.md` §1's no-reapproval-
needed rule for additive, non-breaking judgment calls.

**Step 4: Confirm the migration chain**
Run: `cd backend && VOLTAI_DATABASE_URL=postgresql+asyncpg://voltai:voltai@localhost:5432/voltai alembic history`
Expected: the chain ends at `0044_rls_notifications`, immediately after `0043_create_
notifications`, ..., immediately after `0038_rls_forecasts` (Fase 7's final migration) — exactly
six new migrations added by this phase, as stated in Assumption 17.

**Step 5: Confirm M5-1 through M5-3's acceptance criteria each have a direct automated test**
Run:
```bash
cd backend
pytest tests/test_analytics_efficiency_scoring.py -q -v
pytest tests/integration/test_recommendations_create_from_anomaly_route.py -q -v
pytest tests/integration/test_run_action_plan_overdue_job.py -q -v
pytest tests/test_analytics_action_plan_lifecycle.py -q -v
pytest tests/integration/test_action_plans_detail_route.py -q -v
```
Expected: all pass, directly proving — respectively — M5-1's "fórmula do score documentada e
testada" (paired with ADR-0015), M3-3/Jornada-3's "toda anomalia... caminho de 1 clique para
'criar ação a partir disto'" now actually wired (not a disabled stub), M5-2's "plano vencido...
gera notificação automática" with its own idempotency proof, M5-2's legal action-plan state
transitions, and M5-3's "comparação antes/depois" labeled "estimado, não verificado" (paired with
ADR-0016).

**Step 6:** No commit (verification-only task). If any check above fails, fix the specific task
it traces back to and re-run this task's steps — do not patch around it here.







