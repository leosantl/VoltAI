# Fase 5 — Dashboard e Monitoramento (M1-4, M1-5, M7-1; telas 3, 4, 12) Implementation Plan

**Goal:** Deliver consumption-by-site/region/equipment dashboards with a real, never-interpolated
"período anterior" comparison (tela 12, M1-4), documented+unit-tested energy-performance indicators
(kWh/m², kWh/ocupante, custo por site) (M1-5), a portfolio drill-down by region/site (tela 4), and an
executive dashboard with a deterministic cost ranking (tela 3, M7-1) — all computed as read-only
aggregations over the `sites`/`energy_bills`/`bill_line_items`/`utility_accounts`/`meters`/
`meter_readings` tables Fases 2-4 already shipped (`main` @ `74a8463`, migration head `0034`). No new
database table is introduced in this phase.

**Architecture:** Every number this phase displays is produced by two layers, mirroring Fase 4's
`compare_bill`/parser split: (1) a set of **pure, DB-free functions** in a new `app/analytics/`
package — `period_series.py` (never-interpolated monthly series + "período anterior" window
shifting), `kpi.py` (the three M1-5 formulas, also written up in a new ADR), and `ranking.py` (M7-1's
deterministic cost ranking) — each unit-tested with plain Python values, no Postgres; (2) a single new
route module, `app/api/routes_dashboard.py`, that fetches real rows (`energy_bills` with
`status='audited'` only, per Jornada 2's acceptance rule, joined through `utility_accounts.site_id`
for site/region views; `meter_readings` for the "por equipamento" view, since a bill has no
per-equipment breakdown) and feeds them into the pure functions — never computing a number any other
way. Every route is read-only (`GET`), gated by one new cross-cutting permission (`dashboard.read`,
granted to all four existing system roles, following the precedent every other `*.read` permission in
this codebase already set), and returns an explicit `"is_empty": true` payload (HTTP `200`, never an
error, never a silently-wrong zero) whenever the organization has no sites yet, or the specific site
being queried has no meters yet — satisfying Jornada 1's "dashboard mostra estado vazio até existir ao
menos 1 site com 1 medidor" literally. No new migration, no new RLS policy, and no new table are
needed: the underlying tables' existing RLS (via `get_db_for_session`) and this plan's explicit
`organization_id` filters are the only isolation mechanism required, exactly as `architecture.md` §6
describes for any read of existing domain data.

**Tech Stack:** Same as Fases 2-4 (Python 3.12, FastAPI, SQLAlchemy 2.0 async/asyncpg, PostgreSQL 16,
pytest + pytest-asyncio + httpx + fakeredis, Next.js 15, Vitest + `@testing-library/react` + jsdom).
No new runtime dependency.

## Assumptions

Every judgment call below is a deliberate, reversible default — flag any of these to the client/
architect if it turns out wrong; none of them are load-bearing for later phases to work around.

1. **Repo state (verified live, not assumed):** `git log -1` shows `HEAD` at `74a8463` ("docs: extend
   tenancy isolation checklist with Fase 4 table coverage"), `git status --short` is empty (clean
   tree), and `backend/migrations/versions/` tops out at `0034_rls_bill_line_items.py` — matching
   exactly what Fase 4's final task left behind. This plan adds **zero** new migrations.
2. **No new database table, by explicit scope constraint.** `docs/implementation-plan.md`'s Fase 5
   row says these screens show "dados vindos de faturas auditadas" — i.e. this phase is aggregation
   over data Fases 3-4 already persist, not a new domain entity. `docs/implementation-plan.md`'s
   "Critério de avanço" rule #2 ("toda fase nova adiciona pelo menos um teste [de isolamento
   multi-tenant] para suas próprias tabelas") is therefore vacuously satisfied — there is no new
   table to isolate — but this plan still treats its five new **routes** as new attack surface and
   adds an explicit cross-org HTTP isolation test for them (Task 30), plus a GET-flavored RLS-wiring
   regression test (Task 29, the first of its kind in this repo — every prior RLS-wiring regression
   test targeted a `POST`).
3. **Site/region data is sourced exclusively from `energy_bills` where `status = 'audited'`,
   equipment data exclusively from `meter_readings`.** Jornada 2's acceptance rule ("nenhuma fatura é
   usada por outro módulo... enquanto `imported`/`under_review`; só `audited` entram nos cálculos")
   and Jornada 5's acceptance rule ("todo número... rastreável a uma linha em `energy_bills` ou
   `meter_readings`") are both satisfied by construction: every site/region number in this plan is a
   `SUM` over `energy_bills` rows filtered to `status = 'audited'` (joined through
   `utility_accounts.site_id`), and every equipment number is a `SUM` over `meter_readings` rows for
   meters with `meter_type = 'equipment'`. No chart blends the two into one derived figure. A bill
   has no per-equipment line (a `bill_line_items.category` is `energy|demand|tax|fee|penalty|other`,
   never a specific piece of equipment), so `meter_readings` is the only existing table that can
   answer "por equipamento" at all — this is also real, traceable data, not a workaround.
4. **"Nunca interpolado, mostra gap visível" is a pure function, not a per-route ad hoc check.**
   `app/analytics/period_series.py::build_period_series` walks every calendar month in a window and
   emits a `PeriodPoint(period, value, has_data)` per month; a month absent from the underlying
   `dict[str, Decimal]` becomes `value=None, has_data=False` — never `0`, never an average of
   neighboring months. The "período anterior" toggle is implemented as
   `shift_period_back(start, end)` — a second, independent call to the exact same real-data query
   against the immediately-preceding window of the same length — never a formula derived from the
   current window's own numbers. Both guarantees are proven by unit test before any route exists.
5. **M1-5 formulas** (`app/analytics/kpi.py`): `kwh_per_m2 = total_consumption_kwh / sites.area_m2`;
   `kwh_per_occupant = total_consumption_kwh / occupancy_profile['occupant_count']` (returns `None`,
   not zero or a guess, when `occupancy_profile` is absent or has no positive `occupant_count` key —
   the explicit "não disponível" case `data-model.md`'s jsonb column already allows); `cost_per_kwh =
   total_cost_amount / total_consumption_kwh` (returns `None` for zero consumption, never a
   division-by-zero crash). All three are documented in a new **ADR-0008** (Task 10) and each has its
   own dedicated unit test (M1-5's literal "fórmulas documentadas em `docs/decisions/` e cobertas por
   teste unitário"). Reading `occupancy_profile['occupant_count']` is an additive, read-only
   interpretation of an existing `jsonb` column — no schema change, so no re-approval needed per
   `data-model.md` §1's own rule.
6. **M7-1's executive ranking is cost-only in this phase, not the full end-state.**
   `user-journeys.md` Jornada 5 step 1 describes a ranking also including "desvio vs. previsão" and
   "total de economia verificada" — `forecasts` (Fase 7) and `savings_measurements` (Fase 9) don't
   exist yet in this codebase. `app/analytics/ranking.py::rank_sites_by_cost` ranks strictly by
   audited-bill `total_cost_amount` (ties broken by `site_name` ascending, for a deterministic,
   reproducible order — never arbitrary DB row order), with `total_consumption_kwh` and
   `cost_per_kwh` shown alongside as the financial indicators M7-1 also asks for. This is an explicit,
   additive narrowing driven by prerequisite tables that don't exist yet, not a design regression —
   future phases extend this ranking's columns, they don't replace it. No ADR is needed for this one
   (same class of judgment as Fase 4's Assumption #9: a scope narrowing explained once here, not a
   deviation from a committed architecture document).
7. **One new permission, not one per screen:** `dashboard.read`, granted to all four existing system
   roles (`org_admin`, `facility_manager`, `auditor`, `executive_viewer`). Precedent: every
   pre-existing `*.read` permission (`sites.read`, `meters.read`, `readings.read`, `bills.read`,
   `tariffs.read`) is already granted to all four roles — only `.write`/`.audit` differentiate roles
   in this codebase so far. This phase introduces zero new mutation capability (every new route is
   `GET`), so there is nothing to differentiate roles on; one cross-cutting permission for "read any
   dashboard/portfolio/executive aggregation" is simpler than five near-identical ones and matches
   the single `readings.read`/`readings.write` precedent Fase 3 set for a whole sub-module at once.
8. **Empty-state rule, scoped to what a dashboard route can itself observe.** Jornada 1's literal
   compound criterion is "≥1 site com ≥1 medidor **e** ≥1 usuário `facility_manager` convidado". This
   plan's routes implement only the data-availability half: `GET /dashboard/consumption` and
   `GET /dashboard/consumption/equipment` return `"is_empty": true` when the queried site has zero
   meters (or, for the equipment route, zero `meter_type='equipment'` meters); `GET /dashboard/kpis`
   additionally treats zero audited bills in the window as empty (a KPI has nothing to divide);
   `GET /dashboard/portfolio` and `GET /dashboard/executive` return `"is_empty": true` when the
   organization has zero `sites` rows at all (and the executive route also treats "sites exist but
   none has an audited bill in the window" as empty). The membership/invitation half of Jornada 1's
   criterion is a Fase 2/3-owned fact about who can even reach these screens in the first place
   (navigation visibility), not something a read-only aggregation route re-derives.
9. **Route paths:** `/dashboard/consumption`, `/dashboard/consumption/equipment`, `/dashboard/kpis`,
   `/dashboard/portfolio`, `/dashboard/executive` — flat, one new router
   (`app/api/routes_dashboard.py`), matching the `/energy-bills/...`, `/tariffs/...` flat-route
   precedent. All five accept optional `start`/`end` (ISO date, truncated to the first of their
   month) query parameters for a deterministic window; omitting both defaults to the trailing 6
   calendar months ending at the current month. Tests always pass explicit `start`/`end` so their
   assertions never depend on wall-clock "today".
10. **SUM-derived numeric fields are asserted via `Decimal(...)` equality in every new integration
    test, never via exact string equality.** Unlike Fase 4's tests (which asserted direct-column
    reads like `total_amount` as exact strings), every number this phase's routes return is a
    Postgres `SUM(numeric(...))` aggregate; this plan doesn't assume a specific trailing-zero
    rendering from that aggregate and instead parses the response field back into a `Decimal` before
    comparing, which is correct regardless of scale. Pure-function unit tests (no DB) are unaffected
    and keep using plain `Decimal` literals.
11. **Migration/ADR numbering:** no new migration. ADR numbering continues from `ADR-0007` → this
    plan adds exactly one, `ADR-0008` (Task 10).
12. Numbering in this document restarts at Task 1 (new plan file).

---

# Part A — Permission (`dashboard.read`)

### Task 1: Extend permission catalog + role grants for Fase 5

**Files:**
- Modify: `backend/app/seed.py`
- Test: `backend/tests/integration/test_seed_dashboard_permission.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_seed_dashboard_permission.py
import pytest
from sqlalchemy import select
from app.db import AsyncSessionLocal
from app.models.permission import Permission
from app.models.role import Role
from app.models.role_permission import RolePermission
from app.seed import seed_permissions_and_system_roles


@pytest.mark.asyncio
async def test_dashboard_read_permission_exists_and_is_granted_to_every_system_role():
    async with AsyncSessionLocal() as session:
        await seed_permissions_and_system_roles(session)
        await session.commit()

        permission = (await session.execute(
            select(Permission).where(Permission.code == "dashboard.read")
        )).scalar_one_or_none()
        assert permission is not None

        for role_name in ("org_admin", "facility_manager", "auditor", "executive_viewer"):
            role = (await session.execute(
                select(Role).where(Role.name == role_name, Role.organization_id.is_(None))
            )).scalar_one()
            granted_codes = (await session.execute(
                select(Permission.code)
                .join(RolePermission, RolePermission.permission_id == Permission.id)
                .where(RolePermission.role_id == role.id)
            )).scalars().all()
            assert "dashboard.read" in granted_codes, f"{role_name} must have dashboard.read"
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_seed_dashboard_permission.py -q`
Expected: FAIL — `assert permission is not None` fails, the code doesn't exist yet.

**Step 3: Write minimal implementation**
```python
# backend/app/seed.py (extend PERMISSION_CATALOG and every SYSTEM_ROLES list)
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
]

SYSTEM_ROLES = {
    "org_admin": ["users.manage", "users.view", "memberships.manage",
                  "sites.write", "sites.read", "meters.write", "meters.read",
                  "readings.write", "readings.read",
                  "bills.write", "bills.read", "bills.audit", "tariffs.write", "tariffs.read",
                  "dashboard.read"],
    "facility_manager": ["users.view", "sites.write", "sites.read",
                          "meters.write", "meters.read",
                          "readings.write", "readings.read",
                          "bills.write", "bills.read", "tariffs.read",
                          "dashboard.read"],
    "auditor": ["users.view", "sites.read", "meters.read", "readings.read",
                "bills.write", "bills.read", "bills.audit", "tariffs.read",
                "dashboard.read"],
    "executive_viewer": ["sites.read", "meters.read", "readings.read",
                          "bills.read", "tariffs.read",
                          "dashboard.read"],
}
```

**Step 4: Run test to verify it passes**
Run: `pytest tests/integration/test_seed_dashboard_permission.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: seed dashboard.read permission and grant to all system roles"`

---

# Part B — Pure analytics functions (DB-free, unit tested)

### Task 2: `build_period_series` — complete months, no gaps

**Files:**
- Create: `backend/app/analytics/__init__.py`
- Create: `backend/app/analytics/period_series.py`
- Test: `backend/tests/test_analytics_period_series.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_analytics_period_series.py
from datetime import date
from decimal import Decimal


def test_build_period_series_returns_every_month_with_real_values_when_complete():
    from app.analytics.period_series import build_period_series

    values = {"2026-01": Decimal("100.000"), "2026-02": Decimal("150.000"), "2026-03": Decimal("120.000")}
    points = build_period_series(values, date(2026, 1, 1), date(2026, 3, 1))

    assert [p.period for p in points] == ["2026-01", "2026-02", "2026-03"]
    assert [p.value for p in points] == [Decimal("100.000"), Decimal("150.000"), Decimal("120.000")]
    assert all(p.has_data for p in points)
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/test_analytics_period_series.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.analytics'`

**Step 3: Write minimal implementation**
```python
# backend/app/analytics/__init__.py
```
```python
# backend/app/analytics/period_series.py
from dataclasses import dataclass
from datetime import date
from decimal import Decimal


@dataclass
class PeriodPoint:
    period: str  # "YYYY-MM"
    value: Decimal | None
    has_data: bool


def _month_sequence(start: date, end: date) -> list[str]:
    """Every "YYYY-MM" label from start's month through end's month, inclusive."""
    labels: list[str] = []
    year, month = start.year, start.month
    while (year, month) <= (end.year, end.month):
        labels.append(f"{year:04d}-{month:02d}")
        month += 1
        if month > 12:
            month = 1
            year += 1
    return labels


def build_period_series(
    values_by_month: dict[str, Decimal], start: date, end: date,
) -> list[PeriodPoint]:
    """Walks every calendar month in [start, end] and emits one PeriodPoint per month. A month
    with no matching key in `values_by_month` becomes value=None, has_data=False — a visible gap.
    Never substitutes 0, never averages/interpolates from neighboring months (M1-4's acceptance
    criterion: "nunca interpolado quando faltam leituras... mostra gap visível")."""
    return [
        PeriodPoint(period=label, value=values_by_month.get(label), has_data=label in values_by_month)
        for label in _month_sequence(start, end)
    ]
```

**Step 4: Run test to verify it passes**
Run: `pytest tests/test_analytics_period_series.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add build_period_series for complete monthly series"`

---

### Task 3: `build_period_series` — a missing month is a visible gap, never interpolated

**Files:**
- Modify: `backend/tests/test_analytics_period_series.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_analytics_period_series.py (append)
def test_build_period_series_never_interpolates_a_missing_month():
    from app.analytics.period_series import build_period_series

    values = {"2026-01": Decimal("100.000"), "2026-03": Decimal("120.000")}  # 2026-02 missing
    points = build_period_series(values, date(2026, 1, 1), date(2026, 3, 1))

    assert len(points) == 3
    gap = points[1]
    assert gap.period == "2026-02"
    assert gap.value is None
    assert gap.has_data is False
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/test_analytics_period_series.py::test_build_period_series_never_interpolates_a_missing_month -q`
Expected: PASS already (Task 2's implementation already leaves a missing key as `None`/`False`) —
run it now to confirm green, then keep it permanently as the literal proof of M1-4's "nunca
interpolado... mostra gap visível" rule.

**Step 3-5:** No new implementation.
Run: `pytest tests/test_analytics_period_series.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "test: confirm build_period_series never interpolates a missing month"`

---

### Task 4: `build_period_series` — spans a year boundary correctly

**Files:**
- Modify: `backend/tests/test_analytics_period_series.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_analytics_period_series.py (append)
def test_build_period_series_spans_a_year_boundary():
    from app.analytics.period_series import build_period_series

    points = build_period_series({}, date(2025, 11, 1), date(2026, 2, 1))
    assert [p.period for p in points] == ["2025-11", "2025-12", "2026-01", "2026-02"]
    assert all(not p.has_data for p in points)
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/test_analytics_period_series.py::test_build_period_series_spans_a_year_boundary -q`
Expected: PASS already (Task 2's `_month_sequence` already rolls `month` from 12 to 1 and
increments `year`) — run it now to confirm green, then keep as the permanent regression test for
the year-rollover edge case.

**Step 3-5:** No new implementation.
Run: `pytest tests/test_analytics_period_series.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "test: confirm build_period_series spans a year boundary correctly"`

---

### Task 5: `shift_period_back` — the "período anterior" window

**Files:**
- Modify: `backend/app/analytics/period_series.py`
- Modify: `backend/tests/test_analytics_period_series.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_analytics_period_series.py (append)
def test_shift_period_back_returns_immediately_preceding_window_of_same_length():
    from app.analytics.period_series import shift_period_back

    prev_start, prev_end = shift_period_back(date(2026, 1, 1), date(2026, 6, 1))
    assert (prev_start, prev_end) == (date(2025, 7, 1), date(2025, 12, 1))


def test_shift_period_back_handles_a_single_month_window():
    from app.analytics.period_series import shift_period_back

    prev_start, prev_end = shift_period_back(date(2026, 1, 1), date(2026, 1, 1))
    assert (prev_start, prev_end) == (date(2025, 12, 1), date(2025, 12, 1))
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/test_analytics_period_series.py::test_shift_period_back_returns_immediately_preceding_window_of_same_length -q`
Expected: FAIL with `ImportError: cannot import name 'shift_period_back'`

**Step 3: Write minimal implementation**
```python
# backend/app/analytics/period_series.py (append)
def shift_period_back(start: date, end: date) -> tuple[date, date]:
    """Returns the window of the same number of months immediately preceding [start, end], for
    the "período anterior" toggle — e.g. (2026-01, 2026-06) -> (2025-07, 2025-12). The caller
    re-queries real rows for this window; it is never derived by formula from the current
    window's own values (that would be a form of interpolation, which M1-4 forbids)."""
    months = len(_month_sequence(start, end))
    end_year, end_month = start.year, start.month - 1
    if end_month == 0:
        end_month = 12
        end_year -= 1
    new_end = date(end_year, end_month, 1)

    year, month = new_end.year, new_end.month
    for _ in range(months - 1):
        month -= 1
        if month == 0:
            month = 12
            year -= 1
    new_start = date(year, month, 1)
    return new_start, new_end
```

**Step 4: Run test to verify it passes**
Run: `pytest tests/test_analytics_period_series.py -q`
Expected: PASS (all tests in the file, including the single-month edge case)

**Step 5: Commit**
`git commit -m "feat: add shift_period_back for the periodo anterior toggle"`

---

### Task 6: `kwh_per_m2`

**Files:**
- Create: `backend/app/analytics/kpi.py`
- Test: `backend/tests/test_analytics_kpi.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_analytics_kpi.py
from decimal import Decimal
import pytest


def test_kwh_per_m2_divides_total_consumption_by_area():
    from app.analytics.kpi import kwh_per_m2
    assert kwh_per_m2(Decimal("1000.000"), Decimal("200.00")) == Decimal("5.00")


def test_kwh_per_m2_rejects_non_positive_area():
    from app.analytics.kpi import kwh_per_m2
    with pytest.raises(ValueError):
        kwh_per_m2(Decimal("1000.000"), Decimal("0"))
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/test_analytics_kpi.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.analytics.kpi'`

**Step 3: Write minimal implementation**
```python
# backend/app/analytics/kpi.py
from decimal import Decimal, ROUND_HALF_UP

# Formulas documented in docs/decisions/ADR-0008-kpi-formulas.md (M1-5's literal acceptance
# criterion: "formulas documentadas em docs/decisions/ e cobertas por teste unitario").

_AREA_SCALE = Decimal("0.01")
_COST_SCALE = Decimal("0.0001")


def kwh_per_m2(total_consumption_kwh: Decimal, area_m2: Decimal) -> Decimal:
    """kWh/m2 = consumo total do periodo (kWh) / sites.area_m2. `sites.area_m2` already has a
    `CHECK (area_m2 > 0)` constraint at the database level (ck_sites_area_m2_positive), so this
    never sees a non-positive value in production; the guard below is still enforced here so the
    formula is correct in isolation, independent of any caller's own validation."""
    if area_m2 <= 0:
        raise ValueError("area_m2 must be positive")
    return (total_consumption_kwh / area_m2).quantize(_AREA_SCALE, rounding=ROUND_HALF_UP)
```

**Step 4: Run test to verify it passes**
Run: `pytest tests/test_analytics_kpi.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add kwh_per_m2 KPI formula"`

---

### Task 7: `occupant_count_from_profile`

**Files:**
- Modify: `backend/app/analytics/kpi.py`
- Modify: `backend/tests/test_analytics_kpi.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_analytics_kpi.py (append)
def test_occupant_count_from_profile_reads_the_occupant_count_key():
    from app.analytics.kpi import occupant_count_from_profile
    assert occupant_count_from_profile({"occupant_count": 50}) == 50


def test_occupant_count_from_profile_returns_none_when_missing_or_invalid():
    from app.analytics.kpi import occupant_count_from_profile
    assert occupant_count_from_profile(None) is None
    assert occupant_count_from_profile({}) is None
    assert occupant_count_from_profile({"occupant_count": 0}) is None
    assert occupant_count_from_profile({"occupant_count": -5}) is None
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/test_analytics_kpi.py::test_occupant_count_from_profile_reads_the_occupant_count_key -q`
Expected: FAIL with `ImportError: cannot import name 'occupant_count_from_profile'`

**Step 3: Write minimal implementation**
```python
# backend/app/analytics/kpi.py (append)
def occupant_count_from_profile(occupancy_profile: dict | None) -> int | None:
    """Number of occupants = sites.occupancy_profile['occupant_count'] when present and a
    positive integer; None (not zero, not assumed) when the site has no occupancy_profile or no
    usable occupant_count — the explicit "nao disponivel" case, distinct from a genuinely
    zero-occupant site."""
    if not occupancy_profile:
        return None
    count = occupancy_profile.get("occupant_count")
    if not isinstance(count, int) or isinstance(count, bool) or count <= 0:
        return None
    return count
```

**Step 4: Run test to verify it passes**
Run: `pytest tests/test_analytics_kpi.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add occupant_count_from_profile reader"`

---

### Task 8: `kwh_per_occupant`

**Files:**
- Modify: `backend/app/analytics/kpi.py`
- Modify: `backend/tests/test_analytics_kpi.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_analytics_kpi.py (append)
def test_kwh_per_occupant_divides_total_consumption_by_occupant_count():
    from app.analytics.kpi import kwh_per_occupant
    assert kwh_per_occupant(Decimal("1000.000"), {"occupant_count": 40}) == Decimal("25.00")


def test_kwh_per_occupant_returns_none_when_occupancy_is_unknown():
    from app.analytics.kpi import kwh_per_occupant
    assert kwh_per_occupant(Decimal("1000.000"), None) is None
    assert kwh_per_occupant(Decimal("1000.000"), {}) is None
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/test_analytics_kpi.py::test_kwh_per_occupant_divides_total_consumption_by_occupant_count -q`
Expected: FAIL with `ImportError: cannot import name 'kwh_per_occupant'`

**Step 3: Write minimal implementation**
```python
# backend/app/analytics/kpi.py (append)
def kwh_per_occupant(total_consumption_kwh: Decimal, occupancy_profile: dict | None) -> Decimal | None:
    """kWh/ocupante = consumo total do periodo (kWh) / nro de ocupantes extraido de
    sites.occupancy_profile. Returns None (never a guessed or zero value) when the occupant
    count is not available for this site."""
    occupants = occupant_count_from_profile(occupancy_profile)
    if occupants is None:
        return None
    return (total_consumption_kwh / occupants).quantize(_AREA_SCALE, rounding=ROUND_HALF_UP)
```

**Step 4: Run test to verify it passes**
Run: `pytest tests/test_analytics_kpi.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add kwh_per_occupant KPI formula"`

---

### Task 9: `cost_per_kwh`

**Files:**
- Modify: `backend/app/analytics/kpi.py`
- Modify: `backend/tests/test_analytics_kpi.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_analytics_kpi.py (append)
def test_cost_per_kwh_divides_total_cost_by_total_consumption():
    from app.analytics.kpi import cost_per_kwh
    assert cost_per_kwh(Decimal("1500.00"), Decimal("1000.000")) == Decimal("1.5000")


def test_cost_per_kwh_returns_none_for_zero_consumption():
    from app.analytics.kpi import cost_per_kwh
    assert cost_per_kwh(Decimal("100.00"), Decimal("0")) is None
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/test_analytics_kpi.py::test_cost_per_kwh_divides_total_cost_by_total_consumption -q`
Expected: FAIL with `ImportError: cannot import name 'cost_per_kwh'`

**Step 3: Write minimal implementation**
```python
# backend/app/analytics/kpi.py (append)
def cost_per_kwh(total_cost_amount: Decimal, total_consumption_kwh: Decimal) -> Decimal | None:
    """Custo por kWh = valor total do periodo (R$) / consumo total do periodo (kWh) — the "analise
    de custo por site" indicator M1-5 asks for. Returns None for zero consumption rather than
    raising or returning an infinite/garbage value."""
    if total_consumption_kwh == 0:
        return None
    return (total_cost_amount / total_consumption_kwh).quantize(_COST_SCALE, rounding=ROUND_HALF_UP)
```

**Step 4: Run test to verify it passes**
Run: `pytest tests/test_analytics_kpi.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add cost_per_kwh KPI formula"`

---

### Task 10: ADR-0008 — document the M1-5 KPI formulas

**Files:**
- Create: `docs/decisions/ADR-0008-kpi-formulas.md`

**Step 1-4:** N/A (documentation task, no test — M1-5's unit-test half of its acceptance criterion
is already satisfied by Tasks 6-9).

**Step 5: Write the ADR**
```markdown
# ADR-0008: M1-5 energy-performance KPI formulas

**Status:** Accepted
**Context:** `docs/backlog.md`'s M1-5 requires "indicadores de desempenho energetico (ex.: kWh/m2,
kWh/ocupante) e analise de custo por site", with the explicit acceptance criterion "formulas
documentadas em docs/decisions/ e cobertas por teste unitario." `data-model.md`'s `sites` entity
already carries `area_m2 numeric(10,2) not null` and `occupancy_profile jsonb` (nullable) — no
schema change is needed to compute these three indicators.
**Decision:** Three pure, DB-free functions in `backend/app/analytics/kpi.py`:
- `kwh_per_m2(total_consumption_kwh, area_m2) = total_consumption_kwh / area_m2`, rounded to 2
  decimal places. Raises `ValueError` for `area_m2 <= 0` (defensive only — `sites.area_m2` already
  has `CHECK (area_m2 > 0)` at the database level, so this never fires in production).
- `kwh_per_occupant(total_consumption_kwh, occupancy_profile) = total_consumption_kwh /
  occupancy_profile['occupant_count']`, rounded to 2 decimal places. Returns `None` — never `0`,
  never a guessed default — whenever `occupancy_profile` is absent, or has no `occupant_count` key,
  or that key is not a positive integer. `occupant_count_from_profile` is the single place this
  extraction happens, so every caller (the KPI endpoint, and any future one) reads it the same way.
- `cost_per_kwh(total_cost_amount, total_consumption_kwh) = total_cost_amount /
  total_consumption_kwh`, rounded to 4 decimal places (money-per-unit needs finer precision than a
  money total). Returns `None` for zero consumption, never raises and never divides by zero.
`total_consumption_kwh` and `total_cost_amount` are always a `SUM` over `energy_bills` rows with
`status = 'audited'` for the site's period window (see `app/api/routes_dashboard.py`) — never a
meter-reading-derived number, and never a bill in `imported`/`under_review`/`disputed`/`paid`
without first having passed through `audited` (Jornada 2's acceptance rule).
**Why:** Keeping these as pure functions (no DB session, no FastAPI dependency) makes them testable
with plain `Decimal` values in milliseconds, and keeps the *formula* separable from *where the
inputs come from* — mirroring Fase 4's `compare_bill` split between a pure comparison function and
the route that fetches its inputs. Returning `None` instead of `0`/an exception for the
"not computable" cases is the same discipline M1-4's `build_period_series` applies to a missing
month: an absence of data is never silently rendered as a real zero.
**Consequences:** `GET /dashboard/kpis`'s response has `kwh_per_occupant: null` for any site whose
`occupancy_profile` doesn't carry an `occupant_count` — frontend components must render that as
"nao disponivel", not as `0` or as a parse error. A future module that wants additional KPIs
(ex.: kWh/funcionario, R$/m2) adds a new pure function to this same file following the identical
pattern, not a change to how `total_consumption_kwh`/`total_cost_amount` are sourced.
**Revisit when:** `forecasts` (Fase 7) or `savings_measurements` (Fase 9) land and a KPI needs to
blend an audited-bill total with a forecast or a verified-savings number — at that point, the
"inputs always come from `energy_bills`/`meter_readings`" invariant this ADR documents needs an
explicit extension, not a silent blend.
```

**Step 6: Commit**
`git commit -m "docs: add ADR-0008 documenting the M1-5 KPI formulas"`

---

### Task 11: `rank_sites_by_cost` — deterministic descending cost ranking

**Files:**
- Create: `backend/app/analytics/ranking.py`
- Test: `backend/tests/test_analytics_ranking.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_analytics_ranking.py
from decimal import Decimal


def test_rank_sites_by_cost_orders_descending_by_total_cost():
    from app.analytics.ranking import SiteMetric, rank_sites_by_cost

    metrics = [
        SiteMetric(site_id="s1", site_name="Loja A", total_cost_amount=Decimal("1000.00"),
                   total_consumption_kwh=Decimal("500.000")),
        SiteMetric(site_id="s2", site_name="Loja B", total_cost_amount=Decimal("3000.00"),
                   total_consumption_kwh=Decimal("1000.000")),
    ]
    ranked = rank_sites_by_cost(metrics)

    assert [r.site_id for r in ranked] == ["s2", "s1"]
    assert [r.rank for r in ranked] == [1, 2]
    assert ranked[0].cost_per_kwh == Decimal("3.0000")
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/test_analytics_ranking.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.analytics.ranking'`

**Step 3: Write minimal implementation**
```python
# backend/app/analytics/ranking.py
from dataclasses import dataclass
from decimal import Decimal
from app.analytics.kpi import cost_per_kwh


@dataclass
class SiteMetric:
    site_id: str
    site_name: str
    total_cost_amount: Decimal
    total_consumption_kwh: Decimal


@dataclass
class RankedSite:
    rank: int
    site_id: str
    site_name: str
    total_cost_amount: Decimal
    total_consumption_kwh: Decimal
    cost_per_kwh: Decimal | None


def rank_sites_by_cost(metrics: list[SiteMetric]) -> list[RankedSite]:
    """M7-1's "ranking de unidades por custo" — descending by total_cost_amount; ties broken by
    site_name ascending for a stable, reproducible order (never an arbitrary DB row order, which
    would make the ranking non-deterministic across requests)."""
    ordered = sorted(metrics, key=lambda m: (-m.total_cost_amount, m.site_name))
    return [
        RankedSite(
            rank=i + 1, site_id=m.site_id, site_name=m.site_name,
            total_cost_amount=m.total_cost_amount, total_consumption_kwh=m.total_consumption_kwh,
            cost_per_kwh=cost_per_kwh(m.total_cost_amount, m.total_consumption_kwh),
        )
        for i, m in enumerate(ordered)
    ]
```

**Step 4: Run test to verify it passes**
Run: `pytest tests/test_analytics_ranking.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add rank_sites_by_cost for the M7-1 executive ranking"`

---

### Task 12: `rank_sites_by_cost` — ties broken deterministically by name

**Files:**
- Modify: `backend/tests/test_analytics_ranking.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_analytics_ranking.py (append)
def test_rank_sites_by_cost_breaks_ties_by_site_name_ascending():
    from app.analytics.ranking import SiteMetric, rank_sites_by_cost

    metrics = [
        SiteMetric(site_id="s2", site_name="Zeta", total_cost_amount=Decimal("1000.00"),
                   total_consumption_kwh=Decimal("100.000")),
        SiteMetric(site_id="s1", site_name="Alfa", total_cost_amount=Decimal("1000.00"),
                   total_consumption_kwh=Decimal("100.000")),
    ]
    ranked = rank_sites_by_cost(metrics)
    assert [r.site_id for r in ranked] == ["s1", "s2"]
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/test_analytics_ranking.py::test_rank_sites_by_cost_breaks_ties_by_site_name_ascending -q`
Expected: PASS already (Task 11's `sorted` key already includes `m.site_name` as the tie-breaker) —
run it now to confirm green, then keep as the permanent regression test for deterministic ordering.

**Step 3-5:** No new implementation.
Run: `pytest tests/test_analytics_ranking.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "test: confirm rank_sites_by_cost breaks ties deterministically by site name"`

---

# Part C — Backend routes (`app/api/routes_dashboard.py`)

### Task 13: `GET /dashboard/consumption` — site-level consumption, current + previous period

**Files:**
- Create: `backend/app/api/routes_dashboard.py`
- Modify: `backend/app/main.py`
- Test: `backend/tests/integration/test_dashboard_consumption_route.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_dashboard_consumption_route.py
import uuid
from decimal import Decimal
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


async def _seed_site_with_audited_bills(org_id: str, suffix, months: list[str]):
    site_id = None
    async for session in tenant_scoped_session(org_id):
        site_id = (await session.execute(text(
            "INSERT INTO sites (organization_id, name, area_m2) VALUES (:o, 'Dash Site', 1000) "
            "RETURNING id"), {"o": org_id})).scalar()
        await session.execute(text(
            "INSERT INTO meters (organization_id, site_id, serial_number, meter_type, unit) "
            "VALUES (:o, :s, :sn, 'utility_billing', 'kWh')"),
            {"o": org_id, "s": site_id, "sn": f"MTR-{suffix}"})
        ua_id = (await session.execute(text(
            "INSERT INTO utility_accounts (organization_id, site_id, utility_provider_name, "
            "account_number) VALUES (:o, :s, 'Prov', :a) RETURNING id"),
            {"o": org_id, "s": site_id, "a": f"ACC-{suffix}"})).scalar()
        ds_id = (await session.execute(text(
            "INSERT INTO data_sources (organization_id, type, name) VALUES (:o, 'spreadsheet', 'dash') "
            "RETURNING id"), {"o": org_id})).scalar()
        batch_id = (await session.execute(text(
            "INSERT INTO ingestion_batches (organization_id, data_source_id, status) "
            "VALUES (:o, :d, 'succeeded') RETURNING id"), {"o": org_id, "d": ds_id})).scalar()
        file_id = (await session.execute(text(
            "INSERT INTO files (organization_id, bucket_key, original_filename, mime_type, "
            "size_bytes, purpose) VALUES (:o, 'k', 'f.csv', 'text/csv', 10, 'bill_source') "
            "RETURNING id"), {"o": org_id})).scalar()
        for month in months:
            await session.execute(text(
                "INSERT INTO energy_bills (organization_id, utility_account_id, "
                "ingestion_batch_id, reference_month, issue_date, total_amount, "
                "total_consumption, source_file_id, status) VALUES "
                "(:o, :u, :b, :m, :m, 1000.00, 500.000, :f, 'audited')"),
                {"o": org_id, "u": ua_id, "b": batch_id, "m": month, "f": file_id})
        await session.commit()
    return site_id


@pytest.mark.asyncio
async def test_consumption_dashboard_returns_real_values_for_every_month_with_an_audited_bill(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    suffix = uuid.uuid4()
    site_id = await _seed_site_with_audited_bills(
        org_id, suffix, ["2026-01-01", "2026-02-01", "2026-03-01"])

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get(
            f"/dashboard/consumption?site_id={site_id}&start=2026-01-01&end=2026-03-01",
            cookies={COOKIE_NAME: cookie},
        )
    assert resp.status_code == 200
    body = resp.json()
    assert body["is_empty"] is False
    assert [p["period"] for p in body["current_period"]] == ["2026-01", "2026-02", "2026-03"]
    assert all(p["has_data"] for p in body["current_period"])
    assert Decimal(body["current_period"][0]["consumption_kwh"]) == Decimal("500")
    assert [p["period"] for p in body["previous_period"]] == ["2025-10", "2025-11", "2025-12"]
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_dashboard_consumption_route.py -q`
Expected: FAIL with `404 Not Found` (route doesn't exist yet).

**Step 3: Write minimal implementation**
```python
# backend/app/api/routes_dashboard.py
import uuid
from datetime import date
from decimal import Decimal
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.analytics.period_series import PeriodPoint, build_period_series, shift_period_back
from app.auth.dependencies import require_permission
from app.db import get_db_for_session
from app.models.energy_bill import EnergyBill
from app.models.meter import Meter
from app.models.site import Site
from app.models.utility_account import UtilityAccount

router = APIRouter(tags=["dashboard"])


def _month_start(d: date) -> date:
    return date(d.year, d.month, 1)


def _month_end_exclusive(d: date) -> date:
    return date(d.year + 1, 1, 1) if d.month == 12 else date(d.year, d.month + 1, 1)


def _default_window(months: int = 6) -> tuple[date, date]:
    today = date.today()
    end = _month_start(today)
    year, month = end.year, end.month - (months - 1)
    while month <= 0:
        month += 12
        year -= 1
    return date(year, month, 1), end


def _resolve_window(start: date | None, end: date | None) -> tuple[date, date]:
    if start is not None and end is not None:
        return _month_start(start), _month_start(end)
    return _default_window()


def _points_to_dicts(points: list[PeriodPoint]) -> list[dict]:
    return [
        {"period": p.period, "consumption_kwh": str(p.value) if p.value is not None else None,
         "has_data": p.has_data}
        for p in points
    ]


async def _get_site_or_404(db: AsyncSession, organization_id: uuid.UUID, site_id: uuid.UUID) -> Site:
    site = (await db.execute(
        select(Site).where(Site.id == site_id, Site.organization_id == organization_id)
    )).scalar_one_or_none()
    if site is None:
        raise HTTPException(status_code=404, detail="site not found")
    return site


async def _meter_count(db: AsyncSession, site_id: uuid.UUID, meter_type: str | None = None) -> int:
    query = select(func.count()).select_from(Meter).where(Meter.site_id == site_id)
    if meter_type is not None:
        query = query.where(Meter.meter_type == meter_type)
    return (await db.execute(query)).scalar_one()


async def _audited_consumption_by_month(
    db: AsyncSession, organization_id: uuid.UUID, site_id: uuid.UUID, start: date, end: date,
) -> dict[str, Decimal]:
    rows = (await db.execute(
        select(func.to_char(EnergyBill.reference_month, "YYYY-MM"), func.sum(EnergyBill.total_consumption))
        .join(UtilityAccount, UtilityAccount.id == EnergyBill.utility_account_id)
        .where(
            UtilityAccount.site_id == site_id,
            EnergyBill.organization_id == organization_id,
            EnergyBill.status == "audited",
            EnergyBill.reference_month >= start,
            EnergyBill.reference_month < _month_end_exclusive(end),
        )
        .group_by(func.to_char(EnergyBill.reference_month, "YYYY-MM"))
    )).all()
    return {label: total for label, total in rows}


@router.get("/dashboard/consumption")
async def get_consumption_dashboard(
    site_id: uuid.UUID,
    start: date | None = Query(default=None),
    end: date | None = Query(default=None),
    session: dict = Depends(require_permission("dashboard.read")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    await _get_site_or_404(db, organization_id, site_id)

    if await _meter_count(db, site_id) == 0:
        return {"site_id": str(site_id), "is_empty": True, "current_period": [], "previous_period": []}

    window_start, window_end = _resolve_window(start, end)
    previous_start, previous_end = shift_period_back(window_start, window_end)

    current_values = await _audited_consumption_by_month(db, organization_id, site_id, window_start, window_end)
    previous_values = await _audited_consumption_by_month(db, organization_id, site_id, previous_start, previous_end)

    return {
        "site_id": str(site_id),
        "is_empty": False,
        "current_period": _points_to_dicts(build_period_series(current_values, window_start, window_end)),
        "previous_period": _points_to_dicts(build_period_series(previous_values, previous_start, previous_end)),
    }
```
```python
# backend/app/main.py
from app.api.routes_dashboard import router as dashboard_router
# ... application.include_router(dashboard_router)
```

**Step 4: Run test to verify it passes**
Run: `pytest tests/integration/test_dashboard_consumption_route.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add GET /dashboard/consumption (tela 12, M1-4)"`

---

### Task 14: `GET /dashboard/consumption` — a month without an audited bill is a visible gap

**Files:**
- Modify: `backend/tests/integration/test_dashboard_consumption_route.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_dashboard_consumption_route.py (append)
@pytest.mark.asyncio
async def test_consumption_dashboard_shows_a_gap_for_a_month_with_no_audited_bill(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    suffix = uuid.uuid4()
    # No bill for 2026-02 — must appear as a gap, never as 0 or an interpolated value.
    site_id = await _seed_site_with_audited_bills(org_id, suffix, ["2026-01-01", "2026-03-01"])

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get(
            f"/dashboard/consumption?site_id={site_id}&start=2026-01-01&end=2026-03-01",
            cookies={COOKIE_NAME: cookie},
        )
    body = resp.json()
    gap = body["current_period"][1]
    assert gap["period"] == "2026-02"
    assert gap["consumption_kwh"] is None
    assert gap["has_data"] is False
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_dashboard_consumption_route.py::test_consumption_dashboard_shows_a_gap_for_a_month_with_no_audited_bill -q`
Expected: PASS already (Task 13's implementation delegates to `build_period_series`, already
proven gap-safe in Task 3) — run it now to confirm green, then keep as the HTTP-level proof of
M1-4's gap rule.

**Step 3-5:** No new implementation.
Run: `pytest tests/integration/test_dashboard_consumption_route.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "test: confirm GET /dashboard/consumption shows a visible gap for a missing month"`

---

### Task 15: `GET /dashboard/consumption` — empty state when the site has no meters yet

**Files:**
- Modify: `backend/tests/integration/test_dashboard_consumption_route.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_dashboard_consumption_route.py (append)
@pytest.mark.asyncio
async def test_consumption_dashboard_is_empty_for_a_site_with_no_meters(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    site_id = None
    async for session in tenant_scoped_session(org_id):
        site_id = (await session.execute(text(
            "INSERT INTO sites (organization_id, name, area_m2) VALUES (:o, 'No Meter Site', 10) "
            "RETURNING id"), {"o": org_id})).scalar()
        await session.commit()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get(f"/dashboard/consumption?site_id={site_id}", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 200
    body = resp.json()
    assert body == {"site_id": str(site_id), "is_empty": True, "current_period": [], "previous_period": []}
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_dashboard_consumption_route.py::test_consumption_dashboard_is_empty_for_a_site_with_no_meters -q`
Expected: PASS already (Task 13's `_meter_count(db, site_id) == 0` branch already handles this) —
run it now to confirm green, then keep as the HTTP-level proof of Jornada 1's empty-state rule.

**Step 3-5:** No new implementation.
Run: `pytest tests/integration/test_dashboard_consumption_route.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "test: confirm GET /dashboard/consumption returns an empty state, not an error, for a meter-less site"`

---

### Task 16: `GET /dashboard/consumption` — unknown `site_id` returns 404

**Files:**
- Modify: `backend/tests/integration/test_dashboard_consumption_route.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_dashboard_consumption_route.py (append)
@pytest.mark.asyncio
async def test_consumption_dashboard_returns_404_for_unknown_site(monkeypatch):
    cookie, _ = await _admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get(f"/dashboard/consumption?site_id={uuid.uuid4()}", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 404
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_dashboard_consumption_route.py::test_consumption_dashboard_returns_404_for_unknown_site -q`
Expected: PASS already (Task 13's `_get_site_or_404` already raises) — run it now to confirm
green, then keep as a permanent regression test.

**Step 3-5:** No new implementation.
Run: `pytest tests/integration/test_dashboard_consumption_route.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "test: confirm GET /dashboard/consumption 404s for an unknown site_id"`

---

### Task 17: `GET /dashboard/consumption/equipment` — per-equipment series from `meter_readings`

**Files:**
- Modify: `backend/app/api/routes_dashboard.py`
- Test: `backend/tests/integration/test_dashboard_equipment_route.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_dashboard_equipment_route.py
import uuid
from decimal import Decimal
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


async def _seed_site_with_equipment_readings(org_id: str, suffix):
    site_id = meter_id = None
    async for session in tenant_scoped_session(org_id):
        site_id = (await session.execute(text(
            "INSERT INTO sites (organization_id, name, area_m2) VALUES (:o, 'Equip Site', 500) "
            "RETURNING id"), {"o": org_id})).scalar()
        meter_id = (await session.execute(text(
            "INSERT INTO meters (organization_id, site_id, serial_number, meter_type, unit) "
            "VALUES (:o, :s, :sn, 'equipment', 'kWh') RETURNING id"),
            {"o": org_id, "s": site_id, "sn": f"EQ-{suffix}"})).scalar()
        for ts, value in (("2026-01-15T00:00:00+00:00", "100.000"), ("2026-03-15T00:00:00+00:00", "80.000")):
            await session.execute(text(
                "INSERT INTO meter_readings (organization_id, meter_id, ts, value, unit) "
                "VALUES (:o, :m, :t, :v, 'kWh')"),
                {"o": org_id, "m": meter_id, "t": ts, "v": value})
        await session.commit()
    return site_id, meter_id


@pytest.mark.asyncio
async def test_equipment_dashboard_returns_real_monthly_sums_per_meter(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    suffix = uuid.uuid4()
    site_id, meter_id = await _seed_site_with_equipment_readings(org_id, suffix)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get(
            f"/dashboard/consumption/equipment?site_id={site_id}&start=2026-01-01&end=2026-03-01",
            cookies={COOKIE_NAME: cookie},
        )
    assert resp.status_code == 200
    body = resp.json()
    assert body["is_empty"] is False
    assert len(body["equipment"]) == 1
    equipment = body["equipment"][0]
    assert equipment["meter_id"] == str(meter_id)
    points_by_period = {p["period"]: p for p in equipment["current_period"]}
    assert Decimal(points_by_period["2026-01"]["consumption_kwh"]) == Decimal("100")
    assert Decimal(points_by_period["2026-03"]["consumption_kwh"]) == Decimal("80")


@pytest.mark.asyncio
async def test_equipment_dashboard_is_empty_when_the_site_has_no_equipment_meters(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    site_id = None
    async for session in tenant_scoped_session(org_id):
        site_id = (await session.execute(text(
            "INSERT INTO sites (organization_id, name, area_m2) VALUES (:o, 'No Equip Site', 10) "
            "RETURNING id"), {"o": org_id})).scalar()
        await session.execute(text(
            "INSERT INTO meters (organization_id, site_id, serial_number, meter_type, unit) "
            "VALUES (:o, :s, 'MTR-UB', 'utility_billing', 'kWh')"), {"o": org_id, "s": site_id})
        await session.commit()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get(f"/dashboard/consumption/equipment?site_id={site_id}", cookies={COOKIE_NAME: cookie})
    body = resp.json()
    assert body == {"site_id": str(site_id), "is_empty": True, "equipment": []}
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_dashboard_equipment_route.py -q`
Expected: FAIL with `404 Not Found` (route doesn't exist yet).

**Step 3: Write minimal implementation**
```python
# backend/app/api/routes_dashboard.py (append)
from datetime import datetime, timezone
from app.models.meter_reading import MeterReading


async def _reading_sum_by_month(
    db: AsyncSession, organization_id: uuid.UUID, meter_id: uuid.UUID, start: date, end: date,
) -> dict[str, Decimal]:
    start_dt = datetime(start.year, start.month, start.day, tzinfo=timezone.utc)
    end_exclusive = _month_end_exclusive(end)
    end_dt = datetime(end_exclusive.year, end_exclusive.month, end_exclusive.day, tzinfo=timezone.utc)
    rows = (await db.execute(
        select(func.to_char(MeterReading.ts, "YYYY-MM"), func.sum(MeterReading.value))
        .where(
            MeterReading.meter_id == meter_id,
            MeterReading.organization_id == organization_id,
            MeterReading.ts >= start_dt,
            MeterReading.ts < end_dt,
        )
        .group_by(func.to_char(MeterReading.ts, "YYYY-MM"))
    )).all()
    return {label: total for label, total in rows}


@router.get("/dashboard/consumption/equipment")
async def get_equipment_consumption_dashboard(
    site_id: uuid.UUID,
    start: date | None = Query(default=None),
    end: date | None = Query(default=None),
    session: dict = Depends(require_permission("dashboard.read")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    await _get_site_or_404(db, organization_id, site_id)

    equipment_meters = (await db.execute(
        select(Meter).where(Meter.site_id == site_id, Meter.meter_type == "equipment")
    )).scalars().all()
    if not equipment_meters:
        return {"site_id": str(site_id), "is_empty": True, "equipment": []}

    window_start, window_end = _resolve_window(start, end)
    previous_start, previous_end = shift_period_back(window_start, window_end)

    equipment_payload = []
    for meter in equipment_meters:
        current_values = await _reading_sum_by_month(db, organization_id, meter.id, window_start, window_end)
        previous_values = await _reading_sum_by_month(db, organization_id, meter.id, previous_start, previous_end)
        equipment_payload.append({
            "meter_id": str(meter.id),
            "serial_number": meter.serial_number,
            "current_period": _points_to_dicts(build_period_series(current_values, window_start, window_end)),
            "previous_period": _points_to_dicts(build_period_series(previous_values, previous_start, previous_end)),
        })

    return {"site_id": str(site_id), "is_empty": False, "equipment": equipment_payload}
```

**Step 4: Run test to verify it passes**
Run: `pytest tests/integration/test_dashboard_equipment_route.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add GET /dashboard/consumption/equipment (tela 12, M1-4 per-equipment view)"`

---

### Task 18: `GET /dashboard/consumption/equipment` — a month without readings is a visible gap

**Files:**
- Modify: `backend/tests/integration/test_dashboard_equipment_route.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_dashboard_equipment_route.py (append)
@pytest.mark.asyncio
async def test_equipment_dashboard_shows_a_gap_for_a_month_with_no_readings(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    suffix = uuid.uuid4()
    site_id, _ = await _seed_site_with_equipment_readings(org_id, suffix)  # Jan + Mar only, no Feb

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get(
            f"/dashboard/consumption/equipment?site_id={site_id}&start=2026-01-01&end=2026-03-01",
            cookies={COOKIE_NAME: cookie},
        )
    body = resp.json()
    points_by_period = {p["period"]: p for p in body["equipment"][0]["current_period"]}
    assert points_by_period["2026-02"]["has_data"] is False
    assert points_by_period["2026-02"]["consumption_kwh"] is None
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_dashboard_equipment_route.py::test_equipment_dashboard_shows_a_gap_for_a_month_with_no_readings -q`
Expected: PASS already (same `build_period_series` guarantee as Task 14) — run it now to confirm
green, then keep as a permanent regression test.

**Step 3-5:** No new implementation.
Run: `pytest tests/integration/test_dashboard_equipment_route.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "test: confirm GET /dashboard/consumption/equipment shows a visible gap for a missing month"`

---

### Task 19: `GET /dashboard/kpis` — kWh/m², kWh/ocupante, custo/kWh for a site

**Files:**
- Modify: `backend/app/api/routes_dashboard.py`
- Test: `backend/tests/integration/test_dashboard_kpis_route.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_dashboard_kpis_route.py
import uuid
from decimal import Decimal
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


async def _seed_kpi_site(org_id: str, suffix, area_m2: str, occupancy_profile_sql: str, with_bill: bool):
    site_id = None
    async for session in tenant_scoped_session(org_id):
        site_id = (await session.execute(text(
            f"INSERT INTO sites (organization_id, name, area_m2, occupancy_profile) "
            f"VALUES (:o, 'KPI Site', {area_m2}, {occupancy_profile_sql}) RETURNING id"),
            {"o": org_id})).scalar()
        await session.execute(text(
            "INSERT INTO meters (organization_id, site_id, serial_number, meter_type, unit) "
            "VALUES (:o, :s, :sn, 'utility_billing', 'kWh')"),
            {"o": org_id, "s": site_id, "sn": f"MTR-{suffix}"})
        if with_bill:
            ua_id = (await session.execute(text(
                "INSERT INTO utility_accounts (organization_id, site_id, utility_provider_name, "
                "account_number) VALUES (:o, :s, 'Prov', :a) RETURNING id"),
                {"o": org_id, "s": site_id, "a": f"ACC-{suffix}"})).scalar()
            ds_id = (await session.execute(text(
                "INSERT INTO data_sources (organization_id, type, name) VALUES "
                "(:o, 'spreadsheet', 'kpi') RETURNING id"), {"o": org_id})).scalar()
            batch_id = (await session.execute(text(
                "INSERT INTO ingestion_batches (organization_id, data_source_id, status) "
                "VALUES (:o, :d, 'succeeded') RETURNING id"), {"o": org_id, "d": ds_id})).scalar()
            file_id = (await session.execute(text(
                "INSERT INTO files (organization_id, bucket_key, original_filename, mime_type, "
                "size_bytes, purpose) VALUES (:o, 'k', 'f.csv', 'text/csv', 10, 'bill_source') "
                "RETURNING id"), {"o": org_id})).scalar()
            await session.execute(text(
                "INSERT INTO energy_bills (organization_id, utility_account_id, "
                "ingestion_batch_id, reference_month, issue_date, total_amount, "
                "total_consumption, source_file_id, status) VALUES "
                "(:o, :u, :b, '2026-01-01', '2026-01-10', 1500.00, 1000.000, :f, 'audited')"),
                {"o": org_id, "u": ua_id, "b": batch_id, "f": file_id})
        await session.commit()
    return site_id


@pytest.mark.asyncio
async def test_kpis_route_computes_all_three_m1_5_indicators(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    suffix = uuid.uuid4()
    site_id = await _seed_kpi_site(
        org_id, suffix, area_m2="200.00", occupancy_profile_sql="'{\"occupant_count\": 40}'::jsonb",
        with_bill=True,
    )

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get(
            f"/dashboard/kpis?site_id={site_id}&start=2026-01-01&end=2026-01-01",
            cookies={COOKIE_NAME: cookie},
        )
    assert resp.status_code == 200
    body = resp.json()
    assert body["is_empty"] is False
    assert Decimal(body["total_consumption_kwh"]) == Decimal("1000")
    assert Decimal(body["total_cost_amount"]) == Decimal("1500.00")
    assert Decimal(body["kwh_per_m2"]) == Decimal("5.00")
    assert Decimal(body["kwh_per_occupant"]) == Decimal("25.00")
    assert Decimal(body["cost_per_kwh"]) == Decimal("1.5000")
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_dashboard_kpis_route.py -q`
Expected: FAIL with `404 Not Found` (route doesn't exist yet).

**Step 3: Write minimal implementation**
```python
# backend/app/api/routes_dashboard.py (append)
from app.analytics.kpi import cost_per_kwh, kwh_per_m2, kwh_per_occupant


def _empty_kpis(site_id: uuid.UUID) -> dict:
    return {"site_id": str(site_id), "is_empty": True, "total_consumption_kwh": None,
            "total_cost_amount": None, "kwh_per_m2": None, "kwh_per_occupant": None,
            "cost_per_kwh": None}


@router.get("/dashboard/kpis")
async def get_site_kpis(
    site_id: uuid.UUID,
    start: date | None = Query(default=None),
    end: date | None = Query(default=None),
    session: dict = Depends(require_permission("dashboard.read")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    site = await _get_site_or_404(db, organization_id, site_id)

    if await _meter_count(db, site_id) == 0:
        return _empty_kpis(site_id)

    window_start, window_end = _resolve_window(start, end)
    total_consumption, total_cost = (await db.execute(
        select(func.sum(EnergyBill.total_consumption), func.sum(EnergyBill.total_amount))
        .join(UtilityAccount, UtilityAccount.id == EnergyBill.utility_account_id)
        .where(
            UtilityAccount.site_id == site_id,
            EnergyBill.organization_id == organization_id,
            EnergyBill.status == "audited",
            EnergyBill.reference_month >= window_start,
            EnergyBill.reference_month < _month_end_exclusive(window_end),
        )
    )).one()

    if total_consumption is None:
        return _empty_kpis(site_id)

    occupant_kwh = kwh_per_occupant(total_consumption, site.occupancy_profile)
    kwh_cost = cost_per_kwh(total_cost, total_consumption)
    return {
        "site_id": str(site_id), "is_empty": False,
        "total_consumption_kwh": str(total_consumption), "total_cost_amount": str(total_cost),
        "kwh_per_m2": str(kwh_per_m2(total_consumption, site.area_m2)),
        "kwh_per_occupant": str(occupant_kwh) if occupant_kwh is not None else None,
        "cost_per_kwh": str(kwh_cost) if kwh_cost is not None else None,
    }
```

**Step 4: Run test to verify it passes**
Run: `pytest tests/integration/test_dashboard_kpis_route.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add GET /dashboard/kpis (M1-5 energy-performance indicators)"`

---

### Task 20: `GET /dashboard/kpis` — empty state when there are zero audited bills in the window

**Files:**
- Modify: `backend/tests/integration/test_dashboard_kpis_route.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_dashboard_kpis_route.py (append)
@pytest.mark.asyncio
async def test_kpis_route_is_empty_when_the_site_has_a_meter_but_no_audited_bill(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    suffix = uuid.uuid4()
    site_id = await _seed_kpi_site(org_id, suffix, area_m2="100.00", occupancy_profile_sql="NULL",
                                    with_bill=False)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get(f"/dashboard/kpis?site_id={site_id}", cookies={COOKIE_NAME: cookie})
    body = resp.json()
    assert body["is_empty"] is True
    assert body["total_consumption_kwh"] is None
    assert body["kwh_per_m2"] is None
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_dashboard_kpis_route.py::test_kpis_route_is_empty_when_the_site_has_a_meter_but_no_audited_bill -q`
Expected: PASS already (Task 19's `total_consumption is None` branch already handles this) — run it
now to confirm green, then keep as a permanent regression test.

**Step 3-5:** No new implementation.
Run: `pytest tests/integration/test_dashboard_kpis_route.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "test: confirm GET /dashboard/kpis returns an empty state for zero audited bills"`

---

### Task 21: `GET /dashboard/kpis` — `kwh_per_occupant` is `null` when occupancy is unknown

**Files:**
- Modify: `backend/tests/integration/test_dashboard_kpis_route.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_dashboard_kpis_route.py (append)
@pytest.mark.asyncio
async def test_kpis_route_kwh_per_occupant_is_null_without_an_occupancy_profile(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    suffix = uuid.uuid4()
    site_id = await _seed_kpi_site(org_id, suffix, area_m2="100.00", occupancy_profile_sql="NULL",
                                    with_bill=True)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get(
            f"/dashboard/kpis?site_id={site_id}&start=2026-01-01&end=2026-01-01",
            cookies={COOKIE_NAME: cookie},
        )
    body = resp.json()
    assert body["is_empty"] is False
    assert body["kwh_per_occupant"] is None
    assert body["kwh_per_m2"] is not None  # area_m2 is always known, unlike occupancy
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_dashboard_kpis_route.py::test_kpis_route_kwh_per_occupant_is_null_without_an_occupancy_profile -q`
Expected: PASS already (Task 19's `kwh_per_occupant` already returns `None` for a `NULL`
`occupancy_profile`, via Task 7's `occupant_count_from_profile`) — run it now to confirm green,
then keep as a permanent regression test for ADR-0008's "returns None, never a guess" rule.

**Step 3-5:** No new implementation.
Run: `pytest tests/integration/test_dashboard_kpis_route.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "test: confirm kwh_per_occupant is null, not a guess, without an occupancy profile"`

---

### Task 22: `GET /dashboard/portfolio` — region/site drill-down (tela 4)

**Files:**
- Modify: `backend/app/api/routes_dashboard.py`
- Test: `backend/tests/integration/test_dashboard_portfolio_route.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_dashboard_portfolio_route.py
import uuid
from decimal import Decimal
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


@pytest.mark.asyncio
async def test_portfolio_route_groups_sites_by_region_with_audited_bill_totals(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    suffix = uuid.uuid4()
    async for session in tenant_scoped_session(org_id):
        region_id = (await session.execute(text(
            "INSERT INTO regions (organization_id, name) VALUES (:o, :n) RETURNING id"),
            {"o": org_id, "n": f"Sudeste {suffix}"})).scalar()
        site_id = (await session.execute(text(
            "INSERT INTO sites (organization_id, region_id, name, area_m2) VALUES "
            "(:o, :r, 'Portfolio Site', 300) RETURNING id"), {"o": org_id, "r": region_id})).scalar()
        ua_id = (await session.execute(text(
            "INSERT INTO utility_accounts (organization_id, site_id, utility_provider_name, "
            "account_number) VALUES (:o, :s, 'Prov', :a) RETURNING id"),
            {"o": org_id, "s": site_id, "a": f"ACC-{suffix}"})).scalar()
        ds_id = (await session.execute(text(
            "INSERT INTO data_sources (organization_id, type, name) VALUES "
            "(:o, 'spreadsheet', 'pf') RETURNING id"), {"o": org_id})).scalar()
        batch_id = (await session.execute(text(
            "INSERT INTO ingestion_batches (organization_id, data_source_id, status) "
            "VALUES (:o, :d, 'succeeded') RETURNING id"), {"o": org_id, "d": ds_id})).scalar()
        file_id = (await session.execute(text(
            "INSERT INTO files (organization_id, bucket_key, original_filename, mime_type, "
            "size_bytes, purpose) VALUES (:o, 'k', 'f.csv', 'text/csv', 10, 'bill_source') "
            "RETURNING id"), {"o": org_id})).scalar()
        await session.execute(text(
            "INSERT INTO energy_bills (organization_id, utility_account_id, "
            "ingestion_batch_id, reference_month, issue_date, total_amount, "
            "total_consumption, source_file_id, status) VALUES "
            "(:o, :u, :b, '2026-01-01', '2026-01-10', 900.00, 600.000, :f, 'audited')"),
            {"o": org_id, "u": ua_id, "b": batch_id, "f": file_id})
        await session.commit()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get(
            f"/dashboard/portfolio?start=2026-01-01&end=2026-01-01", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 200
    body = resp.json()
    assert body["is_empty"] is False
    region = next(r for r in body["regions"] if r["name"] == f"Sudeste {suffix}")
    site = region["sites"][0]
    assert site["name"] == "Portfolio Site"
    assert Decimal(site["total_consumption_kwh"]) == Decimal("600")
    assert Decimal(site["total_cost_amount"]) == Decimal("900.00")


@pytest.mark.asyncio
async def test_portfolio_route_is_empty_for_an_organization_with_no_sites(monkeypatch):
    cookie, _ = await _admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/dashboard/portfolio", cookies={COOKIE_NAME: cookie})
    assert resp.json() == {"is_empty": True, "regions": []}
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_dashboard_portfolio_route.py -q`
Expected: FAIL with `404 Not Found` (route doesn't exist yet).

**Step 3: Write minimal implementation**
```python
# backend/app/api/routes_dashboard.py (append)
from app.models.region import Region


async def _site_totals(
    db: AsyncSession, organization_id: uuid.UUID, site_id: uuid.UUID, start: date, end: date,
) -> tuple[Decimal | None, Decimal | None]:
    return (await db.execute(
        select(func.sum(EnergyBill.total_consumption), func.sum(EnergyBill.total_amount))
        .join(UtilityAccount, UtilityAccount.id == EnergyBill.utility_account_id)
        .where(
            UtilityAccount.site_id == site_id,
            EnergyBill.organization_id == organization_id,
            EnergyBill.status == "audited",
            EnergyBill.reference_month >= start,
            EnergyBill.reference_month < _month_end_exclusive(end),
        )
    )).one()


@router.get("/dashboard/portfolio")
async def get_portfolio_dashboard(
    start: date | None = Query(default=None),
    end: date | None = Query(default=None),
    session: dict = Depends(require_permission("dashboard.read")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    sites = (await db.execute(select(Site).where(Site.organization_id == organization_id))).scalars().all()
    if not sites:
        return {"is_empty": True, "regions": []}

    window_start, window_end = _resolve_window(start, end)
    regions = (await db.execute(select(Region).where(Region.organization_id == organization_id))).scalars().all()
    region_by_id = {r.id: r for r in regions}

    buckets: dict[uuid.UUID | None, list[dict]] = {}
    for site in sites:
        total_consumption, total_cost = await _site_totals(db, organization_id, site.id, window_start, window_end)
        buckets.setdefault(site.region_id, []).append({
            "id": str(site.id), "name": site.name, "type": site.type,
            "total_consumption_kwh": str(total_consumption) if total_consumption is not None else None,
            "total_cost_amount": str(total_cost) if total_cost is not None else None,
        })

    region_payload = [
        {
            "id": str(region_id) if region_id is not None else None,
            "name": region_by_id[region_id].name if region_id in region_by_id else "Sem região",
            "sites": site_rows,
        }
        for region_id, site_rows in buckets.items()
    ]
    return {"is_empty": False, "regions": region_payload}
```

**Step 4: Run test to verify it passes**
Run: `pytest tests/integration/test_dashboard_portfolio_route.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add GET /dashboard/portfolio (tela 4, region/site drill-down)"`

---

### Task 23: `GET /dashboard/portfolio` — a site with no `region_id` falls into a "Sem região" bucket

**Files:**
- Modify: `backend/tests/integration/test_dashboard_portfolio_route.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_dashboard_portfolio_route.py (append)
@pytest.mark.asyncio
async def test_portfolio_route_groups_a_site_without_a_region_under_sem_regiao(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    async for session in tenant_scoped_session(org_id):
        await session.execute(text(
            "INSERT INTO sites (organization_id, name, area_m2) VALUES (:o, 'Standalone Site', 50)"),
            {"o": org_id})
        await session.commit()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/dashboard/portfolio", cookies={COOKIE_NAME: cookie})
    body = resp.json()
    no_region_bucket = next(r for r in body["regions"] if r["id"] is None)
    assert no_region_bucket["name"] == "Sem região"
    assert any(s["name"] == "Standalone Site" for s in no_region_bucket["sites"])
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_dashboard_portfolio_route.py::test_portfolio_route_groups_a_site_without_a_region_under_sem_regiao -q`
Expected: PASS already (Task 22's `buckets.setdefault(site.region_id, ...)` with `region_id=None`
already falls into the `"Sem região"` branch) — run it now to confirm green, then keep as a
permanent regression test.

**Step 3-5:** No new implementation.
Run: `pytest tests/integration/test_dashboard_portfolio_route.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "test: confirm GET /dashboard/portfolio groups region-less sites under Sem região"`

---

### Task 24: `GET /dashboard/executive` — M7-1 cost ranking (tela 3)

**Files:**
- Modify: `backend/app/api/routes_dashboard.py`
- Test: `backend/tests/integration/test_dashboard_executive_route.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_dashboard_executive_route.py
import uuid
from decimal import Decimal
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


async def _seed_site_with_bill(org_id, name, total_amount, total_consumption):
    async for session in tenant_scoped_session(org_id):
        site_id = (await session.execute(text(
            "INSERT INTO sites (organization_id, name, area_m2) VALUES (:o, :n, 100) RETURNING id"),
            {"o": org_id, "n": name})).scalar()
        ua_id = (await session.execute(text(
            "INSERT INTO utility_accounts (organization_id, site_id, utility_provider_name, "
            "account_number) VALUES (:o, :s, 'Prov', :a) RETURNING id"),
            {"o": org_id, "s": site_id, "a": f"ACC-{uuid.uuid4()}"})).scalar()
        ds_id = (await session.execute(text(
            "INSERT INTO data_sources (organization_id, type, name) VALUES "
            "(:o, 'spreadsheet', 'exec') RETURNING id"), {"o": org_id})).scalar()
        batch_id = (await session.execute(text(
            "INSERT INTO ingestion_batches (organization_id, data_source_id, status) "
            "VALUES (:o, :d, 'succeeded') RETURNING id"), {"o": org_id, "d": ds_id})).scalar()
        file_id = (await session.execute(text(
            "INSERT INTO files (organization_id, bucket_key, original_filename, mime_type, "
            "size_bytes, purpose) VALUES (:o, 'k', 'f.csv', 'text/csv', 10, 'bill_source') "
            "RETURNING id"), {"o": org_id})).scalar()
        await session.execute(text(
            "INSERT INTO energy_bills (organization_id, utility_account_id, "
            "ingestion_batch_id, reference_month, issue_date, total_amount, "
            "total_consumption, source_file_id, status) VALUES "
            "(:o, :u, :b, '2026-01-01', '2026-01-10', :amt, :cons, :f, 'audited')"),
            {"o": org_id, "u": ua_id, "b": batch_id, "f": file_id, "amt": total_amount, "cons": total_consumption})
        await session.commit()
    return site_id


@pytest.mark.asyncio
async def test_executive_route_ranks_sites_by_audited_cost_descending(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    await _seed_site_with_bill(org_id, f"Loja Pequena {uuid.uuid4()}", "900.00", "500.000")
    await _seed_site_with_bill(org_id, f"Loja Grande {uuid.uuid4()}", "3000.00", "1800.000")

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get(
            "/dashboard/executive?start=2026-01-01&end=2026-01-01", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 200
    body = resp.json()
    assert body["is_empty"] is False
    assert len(body["ranking"]) == 2
    assert body["ranking"][0]["rank"] == 1
    assert "Grande" in body["ranking"][0]["site_name"]
    assert Decimal(body["ranking"][0]["total_cost_amount"]) == Decimal("3000.00")
    assert Decimal(body["total_cost_amount"]) == Decimal("3900.00")
    assert Decimal(body["total_consumption_kwh"]) == Decimal("2300.000")


@pytest.mark.asyncio
async def test_executive_route_is_empty_for_an_organization_with_no_sites(monkeypatch):
    cookie, _ = await _admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/dashboard/executive", cookies={COOKIE_NAME: cookie})
    assert resp.json() == {"is_empty": True, "ranking": [], "total_cost_amount": None,
                            "total_consumption_kwh": None}
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_dashboard_executive_route.py -q`
Expected: FAIL with `404 Not Found` (route doesn't exist yet).

**Step 3: Write minimal implementation**
```python
# backend/app/api/routes_dashboard.py (append)
from app.analytics.ranking import SiteMetric, rank_sites_by_cost


@router.get("/dashboard/executive")
async def get_executive_dashboard(
    start: date | None = Query(default=None),
    end: date | None = Query(default=None),
    session: dict = Depends(require_permission("dashboard.read")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    sites = (await db.execute(select(Site).where(Site.organization_id == organization_id))).scalars().all()
    if not sites:
        return {"is_empty": True, "ranking": [], "total_cost_amount": None, "total_consumption_kwh": None}

    window_start, window_end = _resolve_window(start, end)
    metrics: list[SiteMetric] = []
    for site in sites:
        total_consumption, total_cost = await _site_totals(db, organization_id, site.id, window_start, window_end)
        if total_consumption is not None and total_cost is not None:
            metrics.append(SiteMetric(site_id=str(site.id), site_name=site.name,
                                       total_cost_amount=total_cost, total_consumption_kwh=total_consumption))

    if not metrics:
        return {"is_empty": True, "ranking": [], "total_cost_amount": None, "total_consumption_kwh": None}

    ranked = rank_sites_by_cost(metrics)
    total_cost_amount = sum((m.total_cost_amount for m in metrics), Decimal("0"))
    total_consumption_kwh = sum((m.total_consumption_kwh for m in metrics), Decimal("0"))

    return {
        "is_empty": False,
        "ranking": [
            {"rank": r.rank, "site_id": r.site_id, "site_name": r.site_name,
             "total_cost_amount": str(r.total_cost_amount),
             "total_consumption_kwh": str(r.total_consumption_kwh),
             "cost_per_kwh": str(r.cost_per_kwh) if r.cost_per_kwh is not None else None}
            for r in ranked
        ],
        "total_cost_amount": str(total_cost_amount),
        "total_consumption_kwh": str(total_consumption_kwh),
    }
```

**Step 4: Run test to verify it passes**
Run: `pytest tests/integration/test_dashboard_executive_route.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add GET /dashboard/executive (tela 3, M7-1 cost ranking)"`

---

### Task 25: `GET /dashboard/executive` — empty state when sites exist but none has an audited bill

**Files:**
- Modify: `backend/tests/integration/test_dashboard_executive_route.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_dashboard_executive_route.py (append)
@pytest.mark.asyncio
async def test_executive_route_is_empty_when_sites_exist_but_none_has_an_audited_bill(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    async for session in tenant_scoped_session(org_id):
        await session.execute(text(
            "INSERT INTO sites (organization_id, name, area_m2) VALUES (:o, 'No Bill Site', 10)"),
            {"o": org_id})
        await session.commit()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/dashboard/executive", cookies={COOKIE_NAME: cookie})
    assert resp.json()["is_empty"] is True
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_dashboard_executive_route.py::test_executive_route_is_empty_when_sites_exist_but_none_has_an_audited_bill -q`
Expected: PASS already (Task 24's `if not metrics` branch already handles a site with zero audited
bills, since `_site_totals` returns `(None, None)` for it) — run it now to confirm green, then keep
as a permanent regression test.

**Step 3-5:** No new implementation.
Run: `pytest tests/integration/test_dashboard_executive_route.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "test: confirm GET /dashboard/executive is empty when no site has an audited bill yet"`

---

### Task 26: RLS-wiring regression test for `GET /dashboard/consumption`

**Files:**
- Create: `backend/tests/integration/test_dashboard_route_enforces_rls.py`

Proves `get_consumption_dashboard` is wired to `get_db_for_session` (RLS-enforced), not the plain
`get_db` — the exact class of bug Fase 2 regressed on once. Uses the same spying-dependency-override
technique Fase 3/4 used, applied here to a `GET` route for the first time in this repo.

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_dashboard_route_enforces_rls.py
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
import app.db as db_module
from app.seed import seed_all, DEMO_USER_EMAIL
from app.models.user import User
from app.models.membership import Membership


@pytest.mark.asyncio
async def test_get_dashboard_consumption_uses_get_db_for_session_not_plain_get_db(monkeypatch):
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

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get(f"/dashboard/consumption?site_id={uuid.uuid4()}", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 404  # unknown site, but the route itself must still have run
    assert calls["plain"] == 0, "GET /dashboard/consumption must never use the plain (non-RLS) get_db"
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_dashboard_route_enforces_rls.py -q`
Expected: PASS already (Task 13's route already depends on `get_db_for_session`) — run it now to
confirm, then keep as the permanent RLS-wiring regression guard for this route.

**Step 3-5:** No new implementation.
Run: `pytest tests/integration/test_dashboard_route_enforces_rls.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "test: add RLS-wiring regression test for GET /dashboard/consumption"`

---

### Task 27: Cross-org isolation test for the dashboard routes

**Files:**
- Create: `backend/tests/integration/test_dashboard_route_cross_org_isolation.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_dashboard_route_cross_org_isolation.py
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
from app.models.role import Role
from app.models.permission import Permission
from app.models.role_permission import RolePermission
from app.models.organization import Organization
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
    return sign_session_id(session_id), str(membership.organization_id), fake


@pytest.mark.asyncio
async def test_org_b_cannot_read_org_a_site_via_dashboard_routes(monkeypatch):
    cookie_a, org_a_id, fake = await _admin_cookie(monkeypatch)
    suffix = uuid.uuid4()

    site_id = None
    async for session in tenant_scoped_session(org_a_id):
        site_id = (await session.execute(text(
            "INSERT INTO sites (organization_id, name, area_m2) VALUES (:o, 'Org A Site', 100) "
            "RETURNING id"), {"o": org_a_id})).scalar()
        await session.commit()

    async with AsyncSessionLocal() as session:
        org_b = Organization(name=f"Dashboard Iso Org B {suffix}")
        session.add(org_b)
        await session.flush()
        role_b = Role(organization_id=org_b.id, name="dashboard_role_b", is_system_role=False)
        session.add(role_b)
        await session.flush()
        dashboard_read = (await session.execute(
            select(Permission).where(Permission.code == "dashboard.read"))).scalar_one()
        session.add(RolePermission(role_id=role_b.id, permission_id=dashboard_read.id))
        user_b = User(email=f"dashboard-iso-b-{suffix}@test.local")
        session.add(user_b)
        await session.flush()
        session.add(Membership(organization_id=org_b.id, user_id=user_b.id, role_id=role_b.id,
                                status="active"))
        await session.commit()

    store = SessionStore(fake)
    session_id_b = await store.create({"user_id": str(user_b.id), "organization_id": str(org_b.id)})
    cookie_b = sign_session_id(session_id_b)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp_consumption = await client.get(
            f"/dashboard/consumption?site_id={site_id}", cookies={COOKIE_NAME: cookie_b})
        resp_portfolio = await client.get("/dashboard/portfolio", cookies={COOKIE_NAME: cookie_b})
        resp_executive = await client.get("/dashboard/executive", cookies={COOKIE_NAME: cookie_b})

    assert resp_consumption.status_code == 404
    assert resp_portfolio.json() == {"is_empty": True, "regions": []}
    assert resp_executive.json() == {"is_empty": True, "ranking": [], "total_cost_amount": None,
                                      "total_consumption_kwh": None}
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_dashboard_route_cross_org_isolation.py -q`
Expected: PASS already — every dashboard route filters by `organization_id` from the session
(never from client input) and relies on the same RLS the underlying tables already enforce, exactly
like every prior phase's routes. Run it now to confirm green, then keep it permanently as this
phase's cross-org isolation proof (per this plan's Assumption #2, since no new table exists to give
its own `tenant_scoped_session` test).

**Step 3-5:** No new implementation.
Run: `pytest tests/integration/test_dashboard_route_cross_org_isolation.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "test: add cross-org isolation test for the dashboard routes"`

---

# Part D — Frontend (telas 3, 4, 12)

### Task 28: `frontend/lib/dashboard.ts` — typed API client

**Files:**
- Create: `frontend/lib/dashboard.ts`
- Test: `frontend/lib/dashboard.test.ts`

**Step 1: Write the failing test**
```ts
// frontend/lib/dashboard.test.ts
import { describe, it, expect, vi, afterEach } from "vitest";
import * as api from "./api";
import {
  getConsumptionDashboard, getEquipmentConsumptionDashboard, getSiteKpis, getPortfolio,
  getExecutiveDashboard,
} from "./dashboard";

afterEach(() => vi.restoreAllMocks());

describe("dashboard API client", () => {
  it("getConsumptionDashboard fetches the consumption route for a site", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({});
    await getConsumptionDashboard("s1");
    expect(spy).toHaveBeenCalledWith("/dashboard/consumption?site_id=s1");
  });

  it("getEquipmentConsumptionDashboard fetches the equipment sub-route for a site", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({});
    await getEquipmentConsumptionDashboard("s1");
    expect(spy).toHaveBeenCalledWith("/dashboard/consumption/equipment?site_id=s1");
  });

  it("getSiteKpis fetches the kpis route for a site", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({});
    await getSiteKpis("s1");
    expect(spy).toHaveBeenCalledWith("/dashboard/kpis?site_id=s1");
  });

  it("getPortfolio and getExecutiveDashboard fetch their own routes with no params", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({});
    await getPortfolio();
    expect(spy).toHaveBeenCalledWith("/dashboard/portfolio");
    await getExecutiveDashboard();
    expect(spy).toHaveBeenCalledWith("/dashboard/executive");
  });
});
```

**Step 2: Run test to verify it fails**
Run: `cd frontend && npm test -- lib/dashboard.test.ts`
Expected: FAIL with a module-not-found error for `./dashboard`.

**Step 3: Write minimal implementation**
```ts
// frontend/lib/dashboard.ts
import { apiFetch } from "./api";

export interface PeriodPoint {
  period: string;
  consumption_kwh: string | null;
  has_data: boolean;
}

export interface ConsumptionDashboard {
  site_id: string;
  is_empty: boolean;
  current_period: PeriodPoint[];
  previous_period: PeriodPoint[];
}

export interface EquipmentSeries {
  meter_id: string;
  serial_number: string;
  current_period: PeriodPoint[];
  previous_period: PeriodPoint[];
}

export interface EquipmentConsumptionDashboard {
  site_id: string;
  is_empty: boolean;
  equipment: EquipmentSeries[];
}

export interface SiteKpis {
  site_id: string;
  is_empty: boolean;
  total_consumption_kwh: string | null;
  total_cost_amount: string | null;
  kwh_per_m2: string | null;
  kwh_per_occupant: string | null;
  cost_per_kwh: string | null;
}

export interface PortfolioSite {
  id: string;
  name: string;
  type: string;
  total_consumption_kwh: string | null;
  total_cost_amount: string | null;
}

export interface PortfolioRegion {
  id: string | null;
  name: string;
  sites: PortfolioSite[];
}

export interface Portfolio {
  is_empty: boolean;
  regions: PortfolioRegion[];
}

export interface ExecutiveRankedSite {
  rank: number;
  site_id: string;
  site_name: string;
  total_cost_amount: string;
  total_consumption_kwh: string;
  cost_per_kwh: string | null;
}

export interface ExecutiveDashboard {
  is_empty: boolean;
  ranking: ExecutiveRankedSite[];
  total_cost_amount: string | null;
  total_consumption_kwh: string | null;
}

export function getConsumptionDashboard(siteId: string): Promise<ConsumptionDashboard> {
  return apiFetch<ConsumptionDashboard>(`/dashboard/consumption?site_id=${siteId}`);
}

export function getEquipmentConsumptionDashboard(siteId: string): Promise<EquipmentConsumptionDashboard> {
  return apiFetch<EquipmentConsumptionDashboard>(`/dashboard/consumption/equipment?site_id=${siteId}`);
}

export function getSiteKpis(siteId: string): Promise<SiteKpis> {
  return apiFetch<SiteKpis>(`/dashboard/kpis?site_id=${siteId}`);
}

export function getPortfolio(): Promise<Portfolio> {
  return apiFetch<Portfolio>("/dashboard/portfolio");
}

export function getExecutiveDashboard(): Promise<ExecutiveDashboard> {
  return apiFetch<ExecutiveDashboard>("/dashboard/executive");
}
```

**Step 4: Run test to verify it passes**
Run: `npm test -- lib/dashboard.test.ts`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add frontend dashboard API client"`

---

### Task 29: `ConsumptionChart` — gap shown visibly, never as zero

**Files:**
- Create: `frontend/components/ConsumptionChart.tsx`
- Test: `frontend/components/ConsumptionChart.test.tsx`

**Step 1: Write the failing test**
```tsx
// frontend/components/ConsumptionChart.test.tsx
import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen } from "@testing-library/react";
import * as dashboardApi from "../lib/dashboard";
import { ConsumptionChart } from "./ConsumptionChart";

afterEach(() => vi.restoreAllMocks());

describe("ConsumptionChart", () => {
  it("shows a visible gap label for a month with has_data=false, never a zero", async () => {
    vi.spyOn(dashboardApi, "getConsumptionDashboard").mockResolvedValue({
      site_id: "s1", is_empty: false,
      current_period: [
        { period: "2026-01", consumption_kwh: "500.000", has_data: true },
        { period: "2026-02", consumption_kwh: null, has_data: false },
      ],
      previous_period: [
        { period: "2025-11", consumption_kwh: "400.000", has_data: true },
        { period: "2025-12", consumption_kwh: "450.000", has_data: true },
      ],
    });

    render(<ConsumptionChart siteId="s1" />);

    expect(await screen.findByText("500.000")).toBeInTheDocument();
    expect(screen.getByText("Sem dados (gap)")).toBeInTheDocument();
    expect(screen.queryByText("0")).not.toBeInTheDocument();
  });

  it("shows an empty-state message instead of a chart when is_empty is true", async () => {
    vi.spyOn(dashboardApi, "getConsumptionDashboard").mockResolvedValue({
      site_id: "s1", is_empty: true, current_period: [], previous_period: [],
    });

    render(<ConsumptionChart siteId="s1" />);

    expect(await screen.findByText(/nenhum medidor cadastrado/i)).toBeInTheDocument();
  });
});
```

**Step 2: Run test to verify it fails**
Run: `cd frontend && npm test -- components/ConsumptionChart.test.tsx`
Expected: FAIL with a module-not-found error for `./ConsumptionChart`.

**Step 3: Write minimal implementation**
```tsx
// frontend/components/ConsumptionChart.tsx
"use client";
import { useEffect, useState } from "react";
import { getConsumptionDashboard, ConsumptionDashboard, PeriodPoint } from "../lib/dashboard";

export function ConsumptionChart({ siteId }: { siteId: string }) {
  const [data, setData] = useState<ConsumptionDashboard | null>(null);
  const [showPrevious, setShowPrevious] = useState(false);

  useEffect(() => {
    getConsumptionDashboard(siteId).then(setData);
  }, [siteId]);

  if (!data) return <p>Carregando...</p>;
  if (data.is_empty) return <p>Nenhum medidor cadastrado para este site ainda.</p>;

  const points: PeriodPoint[] = showPrevious ? data.previous_period : data.current_period;

  return (
    <div>
      <h3>Consumo por período (site)</h3>
      <button type="button" onClick={() => setShowPrevious((prev) => !prev)}>
        {showPrevious ? "Ver período atual" : "Ver período anterior"}
      </button>
      <table>
        <thead><tr><th>Mês</th><th>Consumo (kWh)</th></tr></thead>
        <tbody>
          {points.map((p) => (
            <tr key={p.period}>
              <td>{p.period}</td>
              <td>{p.has_data ? p.consumption_kwh : "Sem dados (gap)"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
```

**Step 4: Run test to verify it passes**
Run: `npm test -- components/ConsumptionChart.test.tsx`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add ConsumptionChart component (tela 12, M1-4)"`

---

### Task 30: `ConsumptionChart` — toggle fetches and renders the real previous period

**Files:**
- Modify: `frontend/components/ConsumptionChart.test.tsx`

**Step 1: Write the failing test**
```tsx
// frontend/components/ConsumptionChart.test.tsx (append)
import { fireEvent } from "@testing-library/react";

describe("ConsumptionChart período anterior toggle", () => {
  it("switches the displayed table to the real previous-period values on click", async () => {
    vi.spyOn(dashboardApi, "getConsumptionDashboard").mockResolvedValue({
      site_id: "s1", is_empty: false,
      current_period: [{ period: "2026-01", consumption_kwh: "500.000", has_data: true }],
      previous_period: [{ period: "2025-01", consumption_kwh: "300.000", has_data: true }],
    });

    render(<ConsumptionChart siteId="s1" />);
    await screen.findByText("500.000");

    fireEvent.click(screen.getByText("Ver período anterior"));

    expect(await screen.findByText("300.000")).toBeInTheDocument();
    expect(screen.queryByText("500.000")).not.toBeInTheDocument();
    expect(screen.getByText("Ver período atual")).toBeInTheDocument();
  });
});
```

**Step 2: Run test to verify it fails**
Run: `npm test -- components/ConsumptionChart.test.tsx`
Expected: PASS already (Task 29's implementation already wires the button's `onClick` to toggle
`showPrevious`, which already switches `points` to `data.previous_period`) — run it now to confirm
green, then keep as the permanent proof that the toggle button has real, functional behavior (per
`docs/implementation-plan.md`'s "nenhum botão sem comportamento funcional" rule).

**Step 3-5:** No new implementation.
Run: `npm test -- components/ConsumptionChart.test.tsx`
Expected: PASS

**Step 5: Commit**
`git commit -m "test: confirm the periodo anterior toggle fetches and renders real previous-period data"`

---

### Task 31: `EquipmentConsumptionList` — per-equipment consumption with its own toggle

**Files:**
- Create: `frontend/components/EquipmentConsumptionList.tsx`
- Test: `frontend/components/EquipmentConsumptionList.test.tsx`

**Step 1: Write the failing test**
```tsx
// frontend/components/EquipmentConsumptionList.test.tsx
import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";
import * as dashboardApi from "../lib/dashboard";
import { EquipmentConsumptionList } from "./EquipmentConsumptionList";

afterEach(() => vi.restoreAllMocks());

describe("EquipmentConsumptionList", () => {
  it("renders one section per equipment meter, with a gap shown visibly", async () => {
    vi.spyOn(dashboardApi, "getEquipmentConsumptionDashboard").mockResolvedValue({
      site_id: "s1", is_empty: false,
      equipment: [{
        meter_id: "m1", serial_number: "EQ-001",
        current_period: [
          { period: "2026-01", consumption_kwh: "100.000", has_data: true },
          { period: "2026-02", consumption_kwh: null, has_data: false },
        ],
        previous_period: [{ period: "2025-01", consumption_kwh: "90.000", has_data: true }],
      }],
    });

    render(<EquipmentConsumptionList siteId="s1" />);

    expect(await screen.findByText("EQ-001")).toBeInTheDocument();
    expect(screen.getByText("100.000")).toBeInTheDocument();
    expect(screen.getByText("Sem dados (gap)")).toBeInTheDocument();
  });

  it("shows an empty-state message when the site has no equipment meters", async () => {
    vi.spyOn(dashboardApi, "getEquipmentConsumptionDashboard").mockResolvedValue({
      site_id: "s1", is_empty: true, equipment: [],
    });

    render(<EquipmentConsumptionList siteId="s1" />);

    expect(await screen.findByText(/nenhum medidor de equipamento/i)).toBeInTheDocument();
  });
});
```

**Step 2: Run test to verify it fails**
Run: `cd frontend && npm test -- components/EquipmentConsumptionList.test.tsx`
Expected: FAIL with a module-not-found error for `./EquipmentConsumptionList`.

**Step 3: Write minimal implementation**
```tsx
// frontend/components/EquipmentConsumptionList.tsx
"use client";
import { useEffect, useState } from "react";
import {
  getEquipmentConsumptionDashboard, EquipmentConsumptionDashboard, PeriodPoint,
} from "../lib/dashboard";

export function EquipmentConsumptionList({ siteId }: { siteId: string }) {
  const [data, setData] = useState<EquipmentConsumptionDashboard | null>(null);
  const [showPrevious, setShowPrevious] = useState(false);

  useEffect(() => {
    getEquipmentConsumptionDashboard(siteId).then(setData);
  }, [siteId]);

  if (!data) return <p>Carregando...</p>;
  if (data.is_empty) return <p>Nenhum medidor de equipamento cadastrado para este site ainda.</p>;

  return (
    <div>
      <h3>Consumo por equipamento</h3>
      <button type="button" onClick={() => setShowPrevious((prev) => !prev)}>
        {showPrevious ? "Ver período atual" : "Ver período anterior"}
      </button>
      {data.equipment.map((eq) => {
        const points: PeriodPoint[] = showPrevious ? eq.previous_period : eq.current_period;
        return (
          <div key={eq.meter_id}>
            <h4>{eq.serial_number}</h4>
            <table>
              <thead><tr><th>Mês</th><th>Consumo (kWh)</th></tr></thead>
              <tbody>
                {points.map((p) => (
                  <tr key={p.period}>
                    <td>{p.period}</td>
                    <td>{p.has_data ? p.consumption_kwh : "Sem dados (gap)"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        );
      })}
    </div>
  );
}
```

**Step 4: Run test to verify it passes**
Run: `npm test -- components/EquipmentConsumptionList.test.tsx`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add EquipmentConsumptionList component (tela 12, M1-4 per-equipment view)"`

---

### Task 32: `SiteKpiPanel` — M1-5 indicators, "não disponível" for unknown occupancy

**Files:**
- Create: `frontend/components/SiteKpiPanel.tsx`
- Test: `frontend/components/SiteKpiPanel.test.tsx`

**Step 1: Write the failing test**
```tsx
// frontend/components/SiteKpiPanel.test.tsx
import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen } from "@testing-library/react";
import * as dashboardApi from "../lib/dashboard";
import { SiteKpiPanel } from "./SiteKpiPanel";

afterEach(() => vi.restoreAllMocks());

describe("SiteKpiPanel", () => {
  it("renders the three M1-5 indicators when available", async () => {
    vi.spyOn(dashboardApi, "getSiteKpis").mockResolvedValue({
      site_id: "s1", is_empty: false, total_consumption_kwh: "1000.000",
      total_cost_amount: "1500.00", kwh_per_m2: "5.00", kwh_per_occupant: "25.00",
      cost_per_kwh: "1.5000",
    });

    render(<SiteKpiPanel siteId="s1" />);

    expect(await screen.findByText("5.00")).toBeInTheDocument();
    expect(screen.getByText("25.00")).toBeInTheDocument();
    expect(screen.getByText("1.5000")).toBeInTheDocument();
  });

  it("shows 'Não disponível' instead of a blank or a zero when kwh_per_occupant is null", async () => {
    vi.spyOn(dashboardApi, "getSiteKpis").mockResolvedValue({
      site_id: "s1", is_empty: false, total_consumption_kwh: "1000.000",
      total_cost_amount: "1500.00", kwh_per_m2: "5.00", kwh_per_occupant: null,
      cost_per_kwh: "1.5000",
    });

    render(<SiteKpiPanel siteId="s1" />);

    await screen.findByText("5.00");
    expect(screen.getByText("Não disponível")).toBeInTheDocument();
  });
});
```

**Step 2: Run test to verify it fails**
Run: `cd frontend && npm test -- components/SiteKpiPanel.test.tsx`
Expected: FAIL with a module-not-found error for `./SiteKpiPanel`.

**Step 3: Write minimal implementation**
```tsx
// frontend/components/SiteKpiPanel.tsx
"use client";
import { useEffect, useState } from "react";
import { getSiteKpis, SiteKpis } from "../lib/dashboard";

function displayOrUnavailable(value: string | null): string {
  return value ?? "Não disponível";
}

export function SiteKpiPanel({ siteId }: { siteId: string }) {
  const [kpis, setKpis] = useState<SiteKpis | null>(null);

  useEffect(() => {
    getSiteKpis(siteId).then(setKpis);
  }, [siteId]);

  if (!kpis) return <p>Carregando...</p>;
  if (kpis.is_empty) return <p>Nenhum indicador disponível para este site ainda.</p>;

  return (
    <dl>
      <dt>kWh/m²</dt><dd>{displayOrUnavailable(kpis.kwh_per_m2)}</dd>
      <dt>kWh/ocupante</dt><dd>{displayOrUnavailable(kpis.kwh_per_occupant)}</dd>
      <dt>Custo por kWh</dt><dd>{displayOrUnavailable(kpis.cost_per_kwh)}</dd>
      <dt>Consumo total (kWh)</dt><dd>{kpis.total_consumption_kwh}</dd>
      <dt>Custo total</dt><dd>{kpis.total_cost_amount}</dd>
    </dl>
  );
}
```

**Step 4: Run test to verify it passes**
Run: `npm test -- components/SiteKpiPanel.test.tsx`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add SiteKpiPanel component (M1-5 energy-performance indicators)"`

---

### Task 33: `/dashboard/[siteId]` page — tela 12 assembled

**Files:**
- Create: `frontend/app/dashboard/[siteId]/page.tsx`
- Test: `frontend/app/dashboard/[siteId]/page.test.tsx`

**Step 1: Write the failing test**
```tsx
// frontend/app/dashboard/[siteId]/page.test.tsx
import { describe, it, expect, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import * as dashboardApi from "../../../lib/dashboard";
import DashboardSitePage from "./page";

describe("DashboardSitePage", () => {
  it("renders the consumption chart, equipment list and KPI panel for the given site (tela 12)", async () => {
    vi.spyOn(dashboardApi, "getConsumptionDashboard").mockResolvedValue({
      site_id: "s1", is_empty: true, current_period: [], previous_period: [],
    });
    vi.spyOn(dashboardApi, "getEquipmentConsumptionDashboard").mockResolvedValue({
      site_id: "s1", is_empty: true, equipment: [],
    });
    vi.spyOn(dashboardApi, "getSiteKpis").mockResolvedValue({
      site_id: "s1", is_empty: true, total_consumption_kwh: null, total_cost_amount: null,
      kwh_per_m2: null, kwh_per_occupant: null, cost_per_kwh: null,
    });

    render(<DashboardSitePage params={{ siteId: "s1" }} />);

    expect(await screen.findByText("Nenhum medidor cadastrado para este site ainda.")).toBeInTheDocument();
    expect(screen.getByText(/nenhum medidor de equipamento/i)).toBeInTheDocument();
    expect(screen.getByText("Nenhum indicador disponível para este site ainda.")).toBeInTheDocument();
  });
});
```

**Step 2: Run test to verify it fails**
Run: `cd frontend && npm test -- "app/dashboard/\[siteId\]/page.test.tsx"`
Expected: FAIL with a module-not-found error for `./page`.

**Step 3: Write minimal implementation**
```tsx
// frontend/app/dashboard/[siteId]/page.tsx
import { ConsumptionChart } from "../../../components/ConsumptionChart";
import { EquipmentConsumptionList } from "../../../components/EquipmentConsumptionList";
import { SiteKpiPanel } from "../../../components/SiteKpiPanel";

export default function DashboardSitePage({ params }: { params: { siteId: string } }) {
  return (
    <main>
      <h1>Dashboard de consumo</h1>
      <SiteKpiPanel siteId={params.siteId} />
      <ConsumptionChart siteId={params.siteId} />
      <EquipmentConsumptionList siteId={params.siteId} />
    </main>
  );
}
```

**Step 4: Run test to verify it passes**
Run: `npm test -- "app/dashboard/\[siteId\]/page.test.tsx"`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add /dashboard/[siteId] page (tela 12)"`

---

### Task 34: `PortfolioDrilldown` component — tela 4

**Files:**
- Create: `frontend/components/PortfolioDrilldown.tsx`
- Test: `frontend/components/PortfolioDrilldown.test.tsx`

**Step 1: Write the failing test**
```tsx
// frontend/components/PortfolioDrilldown.test.tsx
import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen } from "@testing-library/react";
import * as dashboardApi from "../lib/dashboard";
import { PortfolioDrilldown } from "./PortfolioDrilldown";

afterEach(() => vi.restoreAllMocks());

describe("PortfolioDrilldown", () => {
  it("renders each region with its sites, linking each site to its dashboard page", async () => {
    vi.spyOn(dashboardApi, "getPortfolio").mockResolvedValue({
      is_empty: false,
      regions: [{
        id: "r1", name: "Sudeste",
        sites: [{ id: "s1", name: "Loja Centro", type: "retail",
                  total_consumption_kwh: "1000.000", total_cost_amount: "1500.00" }],
      }],
    });

    render(<PortfolioDrilldown />);

    expect(await screen.findByText("Sudeste")).toBeInTheDocument();
    const link = screen.getByText("Loja Centro").closest("a");
    expect(link).toHaveAttribute("href", "/dashboard/s1");
  });

  it("shows an empty-state message when the organization has no sites yet", async () => {
    vi.spyOn(dashboardApi, "getPortfolio").mockResolvedValue({ is_empty: true, regions: [] });

    render(<PortfolioDrilldown />);

    expect(await screen.findByText(/nenhuma unidade cadastrada/i)).toBeInTheDocument();
  });
});
```

**Step 2: Run test to verify it fails**
Run: `cd frontend && npm test -- components/PortfolioDrilldown.test.tsx`
Expected: FAIL with a module-not-found error for `./PortfolioDrilldown`.

**Step 3: Write minimal implementation**
```tsx
// frontend/components/PortfolioDrilldown.tsx
"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { getPortfolio, Portfolio } from "../lib/dashboard";

export function PortfolioDrilldown() {
  const [portfolio, setPortfolio] = useState<Portfolio | null>(null);

  useEffect(() => {
    getPortfolio().then(setPortfolio);
  }, []);

  if (!portfolio) return <p>Carregando...</p>;
  if (portfolio.is_empty) return <p>Nenhuma unidade cadastrada ainda.</p>;

  return (
    <div>
      {portfolio.regions.map((region) => (
        <section key={region.id ?? "sem-regiao"}>
          <h3>{region.name}</h3>
          <ul>
            {region.sites.map((site) => (
              <li key={site.id}>
                <Link href={`/dashboard/${site.id}`}>{site.name}</Link>
                {" — "}
                {site.total_consumption_kwh ?? "Sem dados"} kWh / {site.total_cost_amount ?? "Sem dados"}
              </li>
            ))}
          </ul>
        </section>
      ))}
    </div>
  );
}
```

**Step 4: Run test to verify it passes**
Run: `npm test -- components/PortfolioDrilldown.test.tsx`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add PortfolioDrilldown component (tela 4)"`

---

### Task 35: `/portfolio` page — tela 4 assembled

**Files:**
- Create: `frontend/app/portfolio/page.tsx`
- Test: `frontend/app/portfolio/page.test.tsx`

**Step 1: Write the failing test**
```tsx
// frontend/app/portfolio/page.test.tsx
import { describe, it, expect, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import * as dashboardApi from "../../lib/dashboard";
import PortfolioPage from "./page";

describe("PortfolioPage", () => {
  it("renders the PortfolioDrilldown (tela 4)", async () => {
    vi.spyOn(dashboardApi, "getPortfolio").mockResolvedValue({ is_empty: true, regions: [] });
    render(<PortfolioPage />);
    expect(await screen.findByText(/nenhuma unidade cadastrada/i)).toBeInTheDocument();
  });
});
```

**Step 2: Run test to verify it fails**
Run: `cd frontend && npm test -- app/portfolio/page.test.tsx`
Expected: FAIL with a module-not-found error for `./page`.

**Step 3: Write minimal implementation**
```tsx
// frontend/app/portfolio/page.tsx
import { PortfolioDrilldown } from "../../components/PortfolioDrilldown";

export default function PortfolioPage() {
  return (
    <main>
      <h1>Portfólio de unidades</h1>
      <PortfolioDrilldown />
    </main>
  );
}
```

**Step 4: Run test to verify it passes**
Run: `npm test -- app/portfolio/page.test.tsx`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add /portfolio page (tela 4)"`

---

### Task 36: `ExecutiveDashboard` component — tela 3

**Files:**
- Create: `frontend/components/ExecutiveDashboard.tsx`
- Test: `frontend/components/ExecutiveDashboard.test.tsx`

**Step 1: Write the failing test**
```tsx
// frontend/components/ExecutiveDashboard.test.tsx
import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen } from "@testing-library/react";
import * as dashboardApi from "../lib/dashboard";
import { ExecutiveDashboard } from "./ExecutiveDashboard";

afterEach(() => vi.restoreAllMocks());

describe("ExecutiveDashboard", () => {
  it("renders the cost ranking and the organization-wide financial totals", async () => {
    vi.spyOn(dashboardApi, "getExecutiveDashboard").mockResolvedValue({
      is_empty: false,
      ranking: [
        { rank: 1, site_id: "s2", site_name: "Loja Grande", total_cost_amount: "3000.00",
          total_consumption_kwh: "1800.000", cost_per_kwh: "1.6667" },
        { rank: 2, site_id: "s1", site_name: "Loja Pequena", total_cost_amount: "900.00",
          total_consumption_kwh: "500.000", cost_per_kwh: "1.8000" },
      ],
      total_cost_amount: "3900.00", total_consumption_kwh: "2300.000",
    });

    render(<ExecutiveDashboard />);

    const rows = await screen.findAllByRole("row");
    expect(rows[1]).toHaveTextContent("1");
    expect(rows[1]).toHaveTextContent("Loja Grande");
    expect(screen.getByText("3900.00")).toBeInTheDocument();
  });

  it("shows an empty-state message when there is no audited data yet", async () => {
    vi.spyOn(dashboardApi, "getExecutiveDashboard").mockResolvedValue({
      is_empty: true, ranking: [], total_cost_amount: null, total_consumption_kwh: null,
    });

    render(<ExecutiveDashboard />);

    expect(await screen.findByText(/nenhum dado de fatura auditada/i)).toBeInTheDocument();
  });
});
```

**Step 2: Run test to verify it fails**
Run: `cd frontend && npm test -- components/ExecutiveDashboard.test.tsx`
Expected: FAIL with a module-not-found error for `./ExecutiveDashboard`.

**Step 3: Write minimal implementation**
```tsx
// frontend/components/ExecutiveDashboard.tsx
"use client";
import { useEffect, useState } from "react";
import { getExecutiveDashboard, ExecutiveDashboard as ExecutiveDashboardData } from "../lib/dashboard";

export function ExecutiveDashboard() {
  const [data, setData] = useState<ExecutiveDashboardData | null>(null);

  useEffect(() => {
    getExecutiveDashboard().then(setData);
  }, []);

  if (!data) return <p>Carregando...</p>;
  if (data.is_empty) return <p>Nenhum dado de fatura auditada disponível ainda.</p>;

  return (
    <div>
      <h2>Ranking de unidades por custo</h2>
      <table>
        <thead><tr><th>#</th><th>Unidade</th><th>Custo total</th><th>Consumo (kWh)</th></tr></thead>
        <tbody>
          {data.ranking.map((r) => (
            <tr key={r.site_id}>
              <td>{r.rank}</td><td>{r.site_name}</td>
              <td>{r.total_cost_amount}</td><td>{r.total_consumption_kwh}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p>Custo total da organização: {data.total_cost_amount}</p>
      <p>Consumo total da organização: {data.total_consumption_kwh}</p>
    </div>
  );
}
```

**Step 4: Run test to verify it passes**
Run: `npm test -- components/ExecutiveDashboard.test.tsx`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add ExecutiveDashboard component (tela 3, M7-1)"`

---

### Task 37: `/executive` page — tela 3 assembled

**Files:**
- Create: `frontend/app/executive/page.tsx`
- Test: `frontend/app/executive/page.test.tsx`

**Step 1: Write the failing test**
```tsx
// frontend/app/executive/page.test.tsx
import { describe, it, expect, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import * as dashboardApi from "../../lib/dashboard";
import ExecutivePage from "./page";

describe("ExecutivePage", () => {
  it("renders the ExecutiveDashboard (tela 3)", async () => {
    vi.spyOn(dashboardApi, "getExecutiveDashboard").mockResolvedValue({
      is_empty: true, ranking: [], total_cost_amount: null, total_consumption_kwh: null,
    });
    render(<ExecutivePage />);
    expect(await screen.findByText(/nenhum dado de fatura auditada/i)).toBeInTheDocument();
  });
});
```

**Step 2: Run test to verify it fails**
Run: `cd frontend && npm test -- app/executive/page.test.tsx`
Expected: FAIL with a module-not-found error for `./page`.

**Step 3: Write minimal implementation**
```tsx
// frontend/app/executive/page.tsx
import { ExecutiveDashboard } from "../../components/ExecutiveDashboard";

export default function ExecutivePage() {
  return (
    <main>
      <h1>Dashboard executivo</h1>
      <ExecutiveDashboard />
    </main>
  );
}
```

**Step 4: Run test to verify it passes**
Run: `npm test -- app/executive/page.test.tsx`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add /executive page (tela 3)"`

---

# Part E — Wrap-up

### Task 38: Extend the tenancy isolation checklist for Fase 5

**Files:**
- Modify: `backend/tests/TENANCY_ISOLATION_CHECKLIST.md`

**Step 1-4:** N/A (documentation task).

**Step 5: Write the update**
```markdown
# backend/tests/TENANCY_ISOLATION_CHECKLIST.md (append)

## Fase 5 (Módulo 1/7 dashboards) coverage

Fase 5 adds **zero** new tables — every route in `app/api/routes_dashboard.py` is a read-only
aggregation over tables Fases 2-4 already created and already RLS-isolate (`sites`, `regions`,
`energy_bills`, `utility_accounts`, `meters`, `meter_readings`). Criterion #2 of
`docs/implementation-plan.md`'s "Critério de avanço" is therefore vacuously satisfied for new
*tables*, but this phase still proves its new *routes* don't leak across organizations:
- `tests/integration/test_dashboard_route_enforces_rls.py` — proves `GET /dashboard/consumption`
  is wired to `get_db_for_session` (RLS-enforced), not the plain `get_db` — the first GET-route
  RLS-wiring regression test in this repo (every prior one targeted a POST).
- `tests/integration/test_dashboard_route_cross_org_isolation.py` — proves an org B user (granted
  `dashboard.read` via its own role) gets `404`/an empty payload for org A's site, never org A's
  real data, across `GET /dashboard/consumption`, `GET /dashboard/portfolio` and
  `GET /dashboard/executive`.

Fase 6 and beyond must follow the exact same pattern as every prior phase for any **new table**
(one two-org `tenant_scoped_session` isolation test per new table, added in the same task as its
RLS-enabling migration, plus at least one HTTP-level 403/404 test for its primary read/write
routes) — and, as of this phase, the same pattern for any **new read-only aggregation route that
introduces no new table**: a GET-flavored RLS-wiring test plus a cross-org HTTP test, exactly as
Tasks 26-27 of this plan did.
```

**Step 6: Commit**
`git commit -m "docs: extend tenancy isolation checklist with Fase 5 route-level coverage"`

---

### Task 39: Final phase-advance verification pass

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
Expected: all tests pass, including every pure `test_analytics_*` test (no DB touched) and every
new `test_dashboard_*` integration test, with zero new migrations applied beyond `0034` (criterion
#1: every acceptance criterion backed by an automated test in CI; criterion #2: no multi-tenant
isolation test fails — see Task 38's note on how this phase satisfies it without new tables).

**Step 2: Run the full frontend suite**
```bash
cd frontend && npm ci && npm test
```
Expected: all tests pass, including every component test that clicks the "Ver período anterior"
toggle and asserts the real previous-period values render (criterion #3: no screen has a
non-functional button — Task 30 is this phase's direct proof for telas 12's required toggle).

**Step 3: Confirm ADR coverage**
Run: `ls docs/decisions/` — expect `ADR-0001` through `ADR-0008` present, with `ADR-0008` (Task 10)
covering this phase's one new technical decision (the M1-5 KPI formulas); the executive-ranking
scope narrowing (Assumption #6) and the single cross-cutting `dashboard.read` permission
(Assumption #7) are both documented in this plan's own Assumptions section rather than needing a
separate ADR, per `data-model.md` §1's no-reapproval-needed rule for additive, non-breaking
judgment calls.

**Step 4: Confirm the migration chain is unchanged**
Run: `cd backend && VOLTAI_DATABASE_URL=postgresql+asyncpg://voltai:voltai@localhost:5432/voltai alembic history`
Expected: the chain still ends at `0034_rls_bill_line_items` — this phase added zero migrations, as
stated in Assumption #2.

**Step 5: Confirm M1-4's and Jornada 2's core acceptance rules have direct automated tests**
Run: `pytest tests/test_analytics_period_series.py tests/integration/test_dashboard_consumption_route.py -q -v`
Expected: `test_build_period_series_never_interpolates_a_missing_month` (Task 3) and
`test_consumption_dashboard_shows_a_gap_for_a_month_with_no_audited_bill` (Task 14) both pass,
directly proving "nunca interpolado quando faltam leituras... mostra gap visível" end-to-end, from
the pure function up through the real HTTP route — not just at the unit level. Also run:
`pytest tests/integration/test_dashboard_consumption_route.py::test_consumption_dashboard_is_empty_for_a_site_with_no_meters tests/integration/test_dashboard_executive_route.py::test_executive_route_is_empty_for_an_organization_with_no_sites -q -v`
to confirm Jornada 1's empty-state rule holds for both Módulo 1's and Módulo 7's dashboards.

**Step 6:** No commit (verification-only task). If any check above fails, fix the specific task
that introduced the regression and re-run this task before declaring Fase 5 done.
