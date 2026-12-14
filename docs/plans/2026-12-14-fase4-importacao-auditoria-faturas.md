# Fase 4 — Importação e Auditoria de Faturas (Módulo 2: M2-1 a M2-4) Implementation Plan

**Goal:** Deliver upload of a bill (tela 9, M2-1), a confidence-driven parse + manual review queue
(tela 10, M2-2), bill-vs-tariff/bill-vs-history inconsistency detection (tela 11, M2-3), and
audit-trail visibility for a bill's own history (tela 11, M2-4) — on top of the identity/RBAC/RLS/
audit foundation Fase 2 shipped and the `organizations`/`sites`/`utility_accounts`/`meters`/
`files`/`data_sources`/`ingestion_batches` foundation Fase 3 shipped (`main` @ `78f6593`, migration
head `0028`). No anomaly detection, forecasting, M&V, or dashboard/KPI screens — those are later
phases (Módulos 3-7, Fase 5+).

**Architecture:** `tariffs`, `energy_bills`, `bill_line_items` are three new domain tables, each
with `organization_id not null` and its own RLS policy, following the exact `voltai_app` +
`NULLIF(current_setting('app.current_org', true), '')::uuid` pattern already used by every table
Fase 3 added — no new tenancy mechanism. Every new route uses `get_db_for_session` (never the
plain `get_db`), per the hard rule Fase 3's Assumption #15 established. The audit interceptor is
already global — every new model gets audit rows for free with zero per-route wiring, confirmed
explicitly by Task 2 (PK-shape check, mirroring Fase 3's Task 2) and Task 42 (an actual
insert/update is asserted to produce `audit_logs` rows, since M2-4's whole acceptance criterion
rides on that claim being true, not just assumed). Bill parsing in V1 is a **deterministic,
declarative CSV-template parser** (module `app/billing/bill_template_parser.py`), not a real PDF/
OCR engine — mirrors `app/ingestion/csv_parser.py`'s dataclass/never-crash-on-a-bad-row style,
extended with a per-field `confidence` score and a configurable review threshold
(`settings.bill_review_confidence_threshold`). Parsing stays **synchronous inside the request**
(no RQ worker wiring in this phase — see Assumption #2 and ADR-0007), exactly like M1-3's CSV
reading import. Bill comparison (M2-3) is a **pure, DB-free function**
(`app/billing/comparison.py::compare_bill`), unit-tested without touching Postgres, taking
pre-fetched inputs (the bill, its line items, its resolved effective tariff, the site's authorized
demand, and prior bills) and returning a list of named, machine-readable `Inconsistency` records —
this is intentionally lighter than the full "motor" contract `architecture.md` §7 defines for
Módulos 3-5 (no `methodology_version`/`confidence`/`assumptions` output fields), since M2-3's bar
is only "aponta a regra violada", a narrower claim than an anomaly-detection engine's. The raw
uploaded file is always written to `files`/`LocalFileStorage` (ADR-0006, already built in Fase 3)
**before** any parsing is attempted, so a bill that fails to parse entirely still satisfies M2-1's
literal acceptance text ("arquivo original preservado em `files`, nunca descartado após parse").

**Tech Stack:** Same as Fase 3 (Python 3.12, FastAPI, SQLAlchemy 2.0 async/asyncpg, Alembic,
PostgreSQL 16, Redis 7, Next.js 15, pytest + pytest-asyncio + httpx + fakeredis, Vitest +
`@testing-library/react` + jsdom on the frontend). No new runtime dependency is added — `rq==1.16.2`
remains present in `backend/requirements.txt` but unused, per Assumption #2/ADR-0007; Pandas is
still not used (the bill CSV, like the reading CSV, is simple enough for the stdlib `csv` module).

## Assumptions

Every judgment call below is a deliberate, reversible default — flag any of these to the client/
architect if it turns out wrong; none of them are load-bearing for later phases to work around.

1. **Repo state (verified live, not assumed):** `git log -1` shows `HEAD` at `78f6593` ("docs:
   extend tenancy isolation checklist with Fase 3 table coverage"), `git status --short` is empty
   (clean tree), and `cd backend && alembic heads` prints `0028 (head)` — matching what Fase 3's
   final task left behind. This plan's first migration is `0029`. Backend/frontend test suites are
   assumed green per Fase 3's own Task 85 having already verified that; this plan does not re-run
   the full suite until its own Task 56 (final phase-advance verification).
2. **Sync-vs-async bill parsing: stays synchronous-in-request, no RQ wiring this phase.**
   `architecture.md` §2-3 lists "parsing de PDF" as a reason for Redis+RQ workers, and
   `user-journeys.md` Jornada 2 step 2 describes "enfileira parsing assíncrono; tela mostra estado
   de carregamento com progresso." This plan does **not** wire a real RQ worker, job-enqueue route,
   or polling UI. Reasons: (a) V1's parser (Assumption #3) operates on a small CSV-shaped file —
   exactly the same cost profile M1-3's reading import already handles synchronously with no
   complaint; (b) real async job infra needs a worker process, a job-status contract, and test
   harnessing (`rq`'s `SimpleWorker` or an in-process fake) that doesn't exist anywhere in this
   repo yet and would be a substantial, under-tested addition on its own; (c) the entire reason
   parsing would need to be async — slow, real PDF/OCR extraction — doesn't exist in this phase
   either (Assumption #3), so building the async plumbing now would likely be thrown away and
   rewritten once real PDF parsing lands anyway. The upload route (Task 23-27) returns the
   finished `ingestion_batch` status synchronously in the `201` response body; the browser's
   natural "awaiting fetch" state is tela 9's loading indicator. `GET /ingestion-batches/{batch_id}`
   (already built in Fase 3) remains available unchanged for a future polling-based flow. This
   decision is written up as **ADR-0007** (Task 54) because, like ADR-0006's storage sequencing, it
   visibly diverges from `architecture.md`'s worker-based narrative and needs an explicit,
   revisitable record — not because it changes a relation, `organization_id` obligation, or a
   money/quantity type (`data-model.md` §1's bar for needing re-approval).
3. **Parser fidelity: deterministic declarative CSV template, not real PDF/OCR.** This sandbox has
   no PDF-parsing library installed and no real concessionária invoice samples, exactly the
   situation M1-3 (Fase 3) solved by doing CSV-based manual reading ingestion instead of real IoT.
   V1 ships exactly **one** registered template (`default_v1`) in a small template registry
   (`BILL_TEMPLATES: dict[str, ...]`) — designed to be extensible to multiple concessionária-specific
   templates later (`architecture.md` §11's "parser por template cadastrável por concessionária")
   without a schema change, but only one template exists today. The template's expected CSV header
   is one row per bill line item, with the bill's header-level fields
   (`reference_month,issue_date,due_date,total_amount,total_consumption,unit,
   declared_tariff_modality`) repeated identically on every row (denormalized, matching M1-3's
   flat-CSV style); the parser reads header-level fields **only from the first data row** (a
   deterministic "first row wins" rule, documented once here, not re-validated per task) and
   collects every row into a line item. **Confidence rules** (deterministic, three cases, computed
   by `parse_energy_bill_csv`, never requiring a DB round-trip for header fields):
   (a) a header field whose column is present in the CSV and parses successfully in its expected
   format → confidence `1.0`; (b) `total_amount` specifically, when its cell is empty but the
   upload has at least one valid line item → falls back to `sum(line_amount for all valid line
   items)`, confidence `0.6` (a legitimate aggregation of submitted data, not an invented number —
   consistent with the "regra de determinismo"); (c) a required header field with no cell value and
   no fallback (anything other than `total_amount`, or `total_amount` with zero valid line items to
   sum) → the **whole upload fails** (`BillParseError`, no partial/guessed bill is ever created) —
   this is a deliberate divergence from `csv_parser.py`'s per-row-only error model, justified
   because one bill-upload CSV represents exactly **one** bill: a missing `issue_date` column isn't
   a bad row to skip, it's an unparseable bill. `due_date` is optional by design (nullable in
   `energy_bills`) and is never added to the `field_confidence` dict at all — its absence never
   lowers confidence or forces review. A fourth table, `tariff_id`'s confidence, is **not** computed
   by the pure parser (it needs a DB lookup) — it's added by the route layer after resolving the
   currently-effective `tariffs` row for the bill's `utility_account_id`/`issue_date` (confidence
   `1.0` if exactly one effective tariff is found, `0.0` if zero or more than one match — ambiguous
   or unregistered tariff state always forces review). Real PDF/OCR parsing is an explicit, additive,
   deferred upgrade (new template registry entries, no schema change) for a future phase; it does
   not block any of M2-1 through M2-4's acceptance criteria, all of which are stated in terms of
   "a fatura" and "arquivo original", not "a PDF" specifically, and M2-1's literal text ("arquivo
   original preservado em `files`") is satisfied regardless of parser sophistication — the raw bytes
   are always stored first, parse outcome second.
4. **Confidence-threshold mechanism:** `Settings.bill_review_confidence_threshold: float = 0.8`
   (`backend/app/config.py`), overridable via `VOLTAI_BILL_REVIEW_CONFIDENCE_THRESHOLD`, following
   the exact `file_storage_dir`/`VOLTAI_FILE_STORAGE_DIR` pattern Fase 3 already established. At
   upload time: if `min(field_confidence.values()) < threshold`, the bill's `status` starts at
   `under_review` instead of `imported` — this is the literal "fila de revisão para baixa
   confiança" gate. At confirm time (`POST /energy-bills/{id}/confirm`, M2-2): the same threshold is
   re-checked against the bill's **current** `field_confidence` (which a manual `PATCH` correction
   updates — see Assumption #7) and confirmation is rejected with `409` if any field is still below
   it, regardless of the bill's current `status` value — this is strictly stronger than, and
   therefore satisfies, M2-2's literal acceptance text ("nenhuma fatura entra em `audited` sem
   confirmação humana quando `confidence < limiar` configurado"): no bill reaches `audited` without
   an explicit `confirm` call at all, low-confidence or not, matching Jornada 2 step 4's "Auditor
   confirma ou corrige valores → fatura passa a `audited`" (confirmation is **always** the human
   action that flips the status, never automatic).
5. **`energy_bills`/`bill_line_items`/`tariffs` exact columns** (concrete SQL types, per
   `data-model.md` §1's numeric(14,2)-money / numeric(14,3)+unit-quantity convention):
   - `tariffs`: `id uuid pk`, `organization_id uuid not null fk organizations`,
     `utility_account_id uuid not null fk utility_accounts`, `modality text not null default
     'convencional'` (check `IN ('convencional','branca','verde','azul')`), `effective_from date
     not null`, `effective_to date null`, `rates jsonb not null default '{}'`, `source text null`,
     `created_at`/`updated_at`. Check: `effective_to IS NULL OR effective_to >= effective_from`.
   - `energy_bills`: `id uuid pk`, `organization_id uuid not null fk organizations`,
     `utility_account_id uuid not null fk utility_accounts`, `ingestion_batch_id uuid not null fk
     ingestion_batches`, `reference_month date not null`, `issue_date date not null`, `due_date
     date null`, `total_amount numeric(14,2) not null` (check `>= 0`), `total_consumption
     numeric(14,3) not null` (check `>= 0`), `unit text not null default 'kWh'`,
     `declared_tariff_modality text null` (check `IN ('convencional','branca','verde','azul')` when
     present — **additive column beyond `data-model.md`'s literal list**, representing what the
     bill document itself states it was billed under, distinct from `tariff_id`'s auto-resolved
     *registered* tariff; this split is exactly what makes M2-3's "tarifa aplicada diverge da
     tabela cadastrada" check possible and deterministic), `tariff_id uuid null fk tariffs`
     (nullable "até auditoria" per `data-model.md`, but in practice auto-resolved at parse time —
     see Assumption #3's fourth confidence case — and still correctable via `PATCH`), `status text
     not null default 'imported'` (check `IN ('imported','under_review','audited','disputed',
     'paid')`), `source_file_id uuid not null fk files` (**not nullable** — M2-1's acceptance
     criterion requires the original file always exist for a bill), `field_confidence jsonb not
     null default '{}'` (**additive column**, holds the per-field confidence map driving M2-2's
     review gate), `confirmed_by_user_id uuid null fk users`, `confirmed_at timestamptz null`
     (**additive columns**, the concrete "quem revisou" M2-4 needs), `created_at`/`updated_at`.
     Check: `due_date IS NULL OR due_date >= issue_date`.
   - `bill_line_items`: `id uuid pk`, `organization_id uuid not null fk organizations`,
     `energy_bill_id uuid not null fk energy_bills`, `description text not null`, `category text
     not null default 'other'` (check `IN ('energy','demand','tax','fee','penalty','other')`),
     `quantity numeric(14,3) not null`, `unit text null` (**additive column** — `data-model.md`
     doesn't list it, but §1's "nunca uma unidade implícita" convention requires it for any
     quantity; a check constraint `category NOT IN ('energy','demand') OR unit IS NOT NULL` enforces
     it exactly where a physical quantity is being billed, while leaving flat `tax`/`fee`/`other`
     lines free to omit it), `unit_price numeric(14,4) not null`, `amount numeric(14,2) not null`,
     `created_at`/`updated_at`. All three additive columns/constraints above are new literals in
     `CHECK`s or brand-new columns, never a change to an existing relation, `organization_id`
     obligation, or money/quantity type — so, per `data-model.md` §1's own rule, they don't require
     re-approval of the document itself, only this documentation (mirrors Fase 3 Assumption #9's
     `files.purpose` precedent exactly).
6. **Permission codes (new):** `bills.write`, `bills.read`, `bills.audit` — these three are the
   **literal example** `data-model.md`'s own `permissions` entity description gives
   ("`bills.audit`" is named explicitly), so this plan uses that exact naming rather than inventing
   a new scheme. `tariffs.write`/`tariffs.read` cover the `tariffs` cadastral entity (no screen
   number of its own in the backlog, same situation Fase 3's `utility_accounts` was in — folded
   into the bill-review/audit screens' detail views, not given a standalone tela).
7. **Role grants (new permissions → existing system roles):** `org_admin` gets all five
   (`bills.write`, `bills.read`, `bills.audit`, `tariffs.write`, `tariffs.read`) — admins can do
   anything, per Fase 2/3 precedent. `auditor` gets `bills.write`, `bills.read`, `bills.audit`, and
   `tariffs.read` — the Auditor persona (`user-journeys.md`'s "Analista de Faturas (Auditor)") is
   *the* role whose entire job is uploading, correcting, and confirming bills, so it gets the full
   bill lifecycle including the one permission (`bills.audit`) that is this phase's core RBAC
   differentiator; auditors read tariffs to check them but don't register new ones (that's an
   administrative/finance setup task, not an auditing task). `facility_manager` gets `bills.write`,
   `bills.read` (can upload/correct bills for their site, consistent with Fase 3's precedent of
   `facility_manager` holding every `.write` permission for its own module's day-to-day operation)
   but **not** `bills.audit` — final confirmation into `audited` is reserved for the Auditor role,
   by design; plus `tariffs.read` only. `executive_viewer` gets `bills.read` and `tariffs.read` only
   (view-only, consistent with its existing Fase 3 grants). No role is granted `bills.audit` without
   also holding `bills.write`/`bills.read` (confirming is meaningless without being able to see or
   correct what's being confirmed).
8. **One bill per upload.** The upload route (`POST /energy-bills/import`) parses exactly one
   `energy_bills` row (plus its line items) out of one uploaded file, the same "one request, one
   coherent unit of data" shape M1-3 used (M1-3's CSV could contain many readings across many
   meters in one batch because a reading-import batch isn't itself a single domain entity the way
   a bill is — a bill upload is inherently "one document, one bill"). A future multi-bill-per-file
   upload (e.g. a concessionária portal export of a whole year) is an additive extension of the
   parser/route, not a schema change.
9. **M2-3 comparison scope is narrowly the two named example rules, not general anomaly
   detection.** `user-journeys.md`'s "ex.: ..., ..., etc." leaves the rule list open-ended, but
   broader statistical deviation detection (e.g. "this month's consumption is unusually higher than
   history") is explicitly M3 (AI Anomaly Detection) territory per this plan's scope boundaries, not
   M2. `compare_bill` (Task 37-40) implements exactly:
   - `tariff_mismatch`: `bill.declared_tariff_modality` (what the bill document states) differs from
     the `modality` of the `tariffs` row currently effective for `(utility_account_id, issue_date)`
     (what's registered) — this is the literal `data-model.md`/user-journeys example
     ("tarifa aplicada ≠ tarifa cadastrada vigente na data de emissão").
   - `no_effective_tariff`: zero (or more than one, an equally invalid registration state) `tariffs`
     rows are effective for `(utility_account_id, issue_date)` — reported as its own named rule
     rather than silently skipping the tariff check, since "no tariff registered to audit against"
     is itself an auditable fact.
   - `demand_exceeded_without_penalty`: a `bill_line_items` row with `category = 'demand'` whose
     `quantity` exceeds the bill's site's `authorized_demand_kw` (via
     `utility_accounts.site_id → sites.authorized_demand_kw`), while no `bill_line_items` row with
     `category = 'penalty'` exists on the same bill — the literal second named example ("valor de
     demanda contratada excedido sem multa cobrada quando deveria haver"). Skipped (no inconsistency
     raised either way) when the site has no `authorized_demand_kw` registered at all (nothing to
     compare against — reported as absence of data, not presence of a violation).
   `compare_bill` additionally returns the bill's own prior bills for the same `utility_account_id`
   (ordered by `reference_month` descending, limited to 12) as plain comparison data for tela 11's
   side-by-side view — this is display data, not a fourth inconsistency rule.
10. **Non-audited bills are never exposed by a hidden global filter — only by the caller's explicit
    query.** `GET /energy-bills` takes an optional `status` query parameter; tela 10's "fila de
    revisão" and tela 11's "faturas auditadas" are two different client-side calls with two
    different filters (`?status=imported`/`under_review`-ish client-side filtering vs
    `?status=audited`), not two different backend code paths with different implicit visibility
    rules. Since no downstream module (M3 anomalies, M4 forecast, M6 M&V) exists yet in this
    codebase, "no other module uses a non-audited bill" has nothing to violate today — this plan's
    only obligation is to not build a trap for later phases, satisfied by never filtering by status
    anywhere except where a route's own `status` query parameter is explicitly passed.
11. **`GET /energy-bills/{id}/comparison` is viewable regardless of the bill's current `status`.**
    An auditor plausibly wants to preview tariff/demand inconsistencies **before** confirming (to
    decide whether to correct a field first) — this route is part of Módulo 2 itself (Bill
    Intelligence), not a consumer from another module, so it doesn't implicate Jornada 2's
    "nenhuma fatura é usada por outro módulo... enquanto imported/under_review" rule at all.
12. **M2-4's audit history is scoped to the `energy_bills` row's own history**, not a reconstructed
    view across `bill_line_items` changes too. All manual corrections in this phase target the
    `energy_bills` row itself (`PATCH /energy-bills/{id}`, Task 31) — there is no per-line-item
    correction route in this phase's scope — so every "o que mudou" fact this plan can produce is
    already fully captured by filtering `audit_logs` on `entity_type = 'energy_bills'` AND
    `entity_id = <bill id>`. A future line-item-level correction feature would need its own
    audit-history join; out of scope here.
13. **Route paths:** `/tariffs`, `/tariffs/{tariff_id}`, `/energy-bills/import`, `/energy-bills`,
    `/energy-bills/{bill_id}`, `/energy-bills/{bill_id}/confirm`, `/energy-bills/{bill_id}/comparison`,
    `/energy-bills/{bill_id}/audit-history` — flat, matching Fase 3's `/meters/import-readings`
    naming convention (verb-suffixed action routes, not nested resource routing).
14. **Migration numbering** continues the existing chain from `0029` (tariffs create) through
    `0034` (bill_line_items RLS) — six migrations for three tables, same 2-per-table shape
    (create + RLS) every Fase 3 table used. **ADR numbering** continues from `ADR-0007` (the repo
    already has `ADR-0001` through `ADR-0006`); this phase adds exactly one ADR (Task 55, the
    sync-vs-async parsing decision from Assumption #2) since no other judgment call here rises to
    "contradicts a committed architecture document on its face" the way that one and ADR-0006's
    storage sequencing did — every other judgment call in this list is an additive extension under
    `data-model.md` §1's own no-reapproval-needed rule.
15. **Test fixture naming, two-org isolation pattern, and RLS SQL pattern** all follow Fase 3's
    Assumptions #13/#14/#12 verbatim: `uuid4()`-suffixed unique names in every test, the
    `tenant_scoped_session(org_a)` → `tenant_scoped_session(org_b)` insert-then-cross-read pattern
    for every new table's RLS test (not just the weaker no-context pattern), and the corrected
    `NULLIF(current_setting('app.current_org', true), '')::uuid` RLS predicate from the start.
16. **RLS-wiring regression tests** (the `get_db_for_session`-vs-`get_db` class of bug) are added
    explicitly for one representative write route per table-owning part — `POST /tariffs` (Task 11),
    `POST /energy-bills/import` (Task 27) — using the same spying-dependency-override technique
    Fase 3 used. Every other new route in this plan uses `get_db_for_session` from the start as a
    hard rule stated once here, consistent with Fase 3's Assumption #15.
17. **CI:** no new job is needed. `.github/workflows/ci.yml`'s existing `frontend-test` job
    (`npm ci && npm test`) already runs every Vitest file in the repo including whatever this plan
    adds; the existing backend job's `alembic upgrade head` / `python scripts/seed.py` steps already
    pick up this plan's new migrations and seed rows with zero workflow changes.
18. Numbering in this document restarts at Task 1 (new plan file).

---

# Part A — Permissions + `tariffs` (prerequisite cadastral entity)

### Task 1: Extend permission catalog + role grants for Módulo 2

**Files:**
- Modify: `backend/app/seed.py`
- Test: `backend/tests/integration/test_seed_m2_permissions.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_seed_m2_permissions.py
import pytest
from sqlalchemy import select
from app.db import AsyncSessionLocal
from app.models.permission import Permission
from app.models.role import Role
from app.models.role_permission import RolePermission
from app.seed import seed_permissions_and_system_roles

M2_CODES = {"bills.write", "bills.read", "bills.audit", "tariffs.write", "tariffs.read"}


@pytest.mark.asyncio
async def test_m2_permissions_exist_and_are_granted_to_expected_roles():
    async with AsyncSessionLocal() as session:
        await seed_permissions_and_system_roles(session)
        await session.commit()

        codes = {p.code for p in (await session.execute(select(Permission))).scalars()}
        assert M2_CODES <= codes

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
        auditor_codes = await granted_codes("auditor")
        facility_manager_codes = await granted_codes("facility_manager")
        executive_viewer_codes = await granted_codes("executive_viewer")

        assert M2_CODES <= org_admin_codes
        assert {"bills.write", "bills.read", "bills.audit", "tariffs.read"} <= auditor_codes
        assert "tariffs.write" not in auditor_codes
        assert {"bills.write", "bills.read", "tariffs.read"} <= facility_manager_codes
        assert "bills.audit" not in facility_manager_codes
        assert {"bills.read", "tariffs.read"} <= executive_viewer_codes
        assert "bills.write" not in executive_viewer_codes
        assert "bills.audit" not in executive_viewer_codes
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_seed_m2_permissions.py -q`
Expected: FAIL — `assert M2_CODES <= codes` fails, the new codes don't exist yet.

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
    ("bills.write", "Upload and correct energy bills and their line items"),
    ("bills.read", "View energy bills, their line items and comparison/audit history"),
    ("bills.audit", "Confirm an energy bill into audited status"),
    ("tariffs.write", "Create/update tariffs"),
    ("tariffs.read", "View tariffs"),
]

SYSTEM_ROLES = {
    "org_admin": ["users.manage", "users.view", "memberships.manage",
                  "sites.write", "sites.read", "meters.write", "meters.read",
                  "readings.write", "readings.read",
                  "bills.write", "bills.read", "bills.audit", "tariffs.write", "tariffs.read"],
    "facility_manager": ["users.view", "sites.write", "sites.read",
                          "meters.write", "meters.read",
                          "readings.write", "readings.read",
                          "bills.write", "bills.read", "tariffs.read"],
    "auditor": ["users.view", "sites.read", "meters.read", "readings.read",
                "bills.write", "bills.read", "bills.audit", "tariffs.read"],
    "executive_viewer": ["sites.read", "meters.read", "readings.read",
                          "bills.read", "tariffs.read"],
}
```

**Step 4: Run test to verify it passes**
Run: `pytest tests/integration/test_seed_m2_permissions.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: seed Modulo 2 permissions (bills/tariffs) and grant to system roles"`

---

### Task 2: Confirm no new model needs `AUDITED_EXCLUDE`

**Files:**
- Test: `backend/tests/test_audit_exclude_coverage_m2.py`

Mirrors Fase 3's Task 2: every model this plan adds (`Tariff`, `EnergyBill`, `BillLineItem`) has a
single `id` primary key, so none need the composite-PK exclusion `RolePermission` needed. This
pins that fact so a future refactor that changes a primary key gets caught immediately.

**Step 1: Write the failing test**
```python
# backend/tests/test_audit_exclude_coverage_m2.py
def test_all_m2_models_have_a_single_id_primary_key():
    # Imported lazily: these modules don't exist until Tasks 3/12/15 land.
    from app.models.tariff import Tariff
    from app.models.energy_bill import EnergyBill
    from app.models.bill_line_item import BillLineItem
    from app.audit.interceptor import AUDITED_EXCLUDE

    for model in (Tariff, EnergyBill, BillLineItem):
        pk_cols = list(model.__table__.primary_key.columns)
        assert len(pk_cols) == 1 and pk_cols[0].name == "id", (
            f"{model.__name__} has a non-single-id primary key and must be added to "
            "AUDITED_EXCLUDE (see RolePermission's entry for why)"
        )
        assert model not in AUDITED_EXCLUDE
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/test_audit_exclude_coverage_m2.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.models.tariff'` — none of these
models exist yet. Leave this test red until Task 15 lands, then it goes green with zero further
changes — it is a pure regression guard, not new production code.

**Step 3-5:** No implementation in this task. Re-run after Task 15 to confirm PASS, then commit as
part of Task 15's commit (noted there).

---

### Task 3: `Tariff` model

**Files:**
- Create: `backend/app/models/tariff.py`
- Modify: `backend/app/models/__init__.py`
- Test: `backend/tests/test_models_tariff.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_models_tariff.py
def test_tariffs_table_has_expected_columns_and_constraints():
    from app.models.tariff import Tariff
    cols = {c.name for c in Tariff.__table__.columns}
    assert {"id", "organization_id", "utility_account_id", "modality", "effective_from",
            "effective_to", "rates", "source", "created_at", "updated_at"} <= cols
    assert Tariff.__table__.c.organization_id.nullable is False
    assert Tariff.__table__.c.effective_from.nullable is False
    constraint_names = {c.name for c in Tariff.__table__.constraints}
    assert "ck_tariffs_modality" in constraint_names
    assert "ck_tariffs_effective_range" in constraint_names
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/test_models_tariff.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.models.tariff'`

**Step 3: Write minimal implementation**
```python
# backend/app/models/tariff.py
import uuid
from datetime import date, datetime
from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column
from app.models.base import Base


class Tariff(Base):
    __tablename__ = "tariffs"
    __table_args__ = (
        CheckConstraint("modality IN ('convencional','branca','verde','azul')",
                         name="ck_tariffs_modality"),
        CheckConstraint("effective_to IS NULL OR effective_to >= effective_from",
                         name="ck_tariffs_effective_range"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True,
                                           server_default=func.gen_random_uuid())
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False)
    utility_account_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("utility_accounts.id"), nullable=False)
    modality: Mapped[str] = mapped_column(nullable=False, server_default="convencional")
    effective_from: Mapped[date] = mapped_column(Date, nullable=False)
    effective_to: Mapped[date | None] = mapped_column(Date, nullable=True)
    rates: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default="{}")
    source: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                  server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                  server_default=func.now(),
                                                  onupdate=func.now(), nullable=False)
```
```python
# backend/app/models/__init__.py (append)
from app.models.tariff import Tariff  # noqa: F401
```

**Step 4: Run test to verify it passes**
Run: `pytest tests/test_models_tariff.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add Tariff model"`

---

### Task 4: Migration `0029_create_tariffs`

**Files:**
- Create: `backend/migrations/versions/0029_create_tariffs.py`
- Test: `backend/tests/integration/test_migration_tariffs.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_migration_tariffs.py
import uuid
import pytest
from sqlalchemy import text
from app.db import engine


@pytest.mark.asyncio
async def test_tariffs_table_rejects_effective_to_before_effective_from():
    async with engine.begin() as conn:
        org_id = (await conn.execute(text(
            f"INSERT INTO organizations (name) VALUES ('Tariff Migration Org {uuid.uuid4()}') "
            "RETURNING id"))).scalar()
        site_id = (await conn.execute(text(
            "INSERT INTO sites (organization_id, name, area_m2) VALUES (:o, 'T Site', 100) "
            "RETURNING id"), {"o": org_id})).scalar()
        ua_id = (await conn.execute(text(
            "INSERT INTO utility_accounts (organization_id, site_id, utility_provider_name, "
            "account_number) VALUES (:o, :s, 'Concessionaria X', 'ACC-1') RETURNING id"),
            {"o": org_id, "s": site_id})).scalar()
        with pytest.raises(Exception):
            await conn.execute(text(
                "INSERT INTO tariffs (organization_id, utility_account_id, effective_from, "
                "effective_to) VALUES (:o, :u, '2026-02-01', '2026-01-01')"),
                {"o": org_id, "u": ua_id})


@pytest.mark.asyncio
async def test_tariffs_table_accepts_valid_row():
    async with engine.begin() as conn:
        org_id = (await conn.execute(text(
            f"INSERT INTO organizations (name) VALUES ('Tariff Migration Org 2 {uuid.uuid4()}') "
            "RETURNING id"))).scalar()
        site_id = (await conn.execute(text(
            "INSERT INTO sites (organization_id, name, area_m2) VALUES (:o, 'T Site 2', 100) "
            "RETURNING id"), {"o": org_id})).scalar()
        ua_id = (await conn.execute(text(
            "INSERT INTO utility_accounts (organization_id, site_id, utility_provider_name, "
            "account_number) VALUES (:o, :s, 'Concessionaria Y', 'ACC-2') RETURNING id"),
            {"o": org_id, "s": site_id})).scalar()
        tariff_id = (await conn.execute(text(
            "INSERT INTO tariffs (organization_id, utility_account_id, effective_from) "
            "VALUES (:o, :u, '2026-01-01') RETURNING id"), {"o": org_id, "u": ua_id})).scalar()
        assert tariff_id is not None
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_migration_tariffs.py -q`
Expected: FAIL with `UndefinedTable: relation "tariffs" does not exist`

**Step 3: Write minimal implementation**
```python
# backend/migrations/versions/0029_create_tariffs.py
"""create tariffs"""
from alembic import op
import sqlalchemy as sa

revision = "0029"
down_revision = "0028"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "tariffs",
        sa.Column("id", sa.dialects.postgresql.UUID(as_uuid=True), primary_key=True,
                   server_default=sa.text("gen_random_uuid()")),
        sa.Column("organization_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("utility_account_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("utility_accounts.id"), nullable=False),
        sa.Column("modality", sa.Text, nullable=False, server_default="convencional"),
        sa.Column("effective_from", sa.Date, nullable=False),
        sa.Column("effective_to", sa.Date, nullable=True),
        sa.Column("rates", sa.dialects.postgresql.JSONB, nullable=False, server_default="{}"),
        sa.Column("source", sa.Text, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                   server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False,
                   server_default=sa.text("now()")),
        sa.CheckConstraint("modality IN ('convencional','branca','verde','azul')",
                            name="ck_tariffs_modality"),
        sa.CheckConstraint("effective_to IS NULL OR effective_to >= effective_from",
                            name="ck_tariffs_effective_range"),
    )


def downgrade() -> None:
    op.drop_table("tariffs")
```

**Step 4: Run to verify it passes**
Run: `alembic upgrade head && pytest tests/integration/test_migration_tariffs.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add tariffs migration with effective-date-range CHECK constraint"`

---

### Task 5: Migration `0030_rls_tariffs`

**Files:**
- Create: `backend/migrations/versions/0030_rls_tariffs.py`
- Test: `backend/tests/integration/test_rls_tariffs.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_rls_tariffs.py
import uuid
import pytest
from sqlalchemy import text
from app.db import tenant_scoped_session


@pytest.mark.asyncio
async def test_org_a_cannot_read_org_b_tariff():
    suffix = uuid.uuid4()
    async for session in tenant_scoped_session(None):
        rows = (await session.execute(text(
            "INSERT INTO organizations (name) VALUES "
            f"('Tariff Iso A {suffix}'), ('Tariff Iso B {suffix}') RETURNING id, name"
        ))).all()
        await session.commit()
    by_name = {name: str(oid) for oid, name in rows}
    org_a_id = by_name[f"Tariff Iso A {suffix}"]
    org_b_id = by_name[f"Tariff Iso B {suffix}"]

    async for session in tenant_scoped_session(org_a_id):
        site_id = (await session.execute(text(
            "INSERT INTO sites (organization_id, name, area_m2) VALUES (:o, 'Iso Site', 100) "
            "RETURNING id"), {"o": org_a_id})).scalar()
        ua_id = (await session.execute(text(
            "INSERT INTO utility_accounts (organization_id, site_id, utility_provider_name, "
            "account_number) VALUES (:o, :s, 'Prov', 'A1') RETURNING id"),
            {"o": org_a_id, "s": site_id})).scalar()
        tariff_id = (await session.execute(text(
            "INSERT INTO tariffs (organization_id, utility_account_id, effective_from) "
            "VALUES (:o, :u, '2026-01-01') RETURNING id"),
            {"o": org_a_id, "u": ua_id})).scalar()
        await session.commit()

    async for session in tenant_scoped_session(org_b_id):
        result = await session.execute(text("SELECT id FROM tariffs WHERE id = :t"),
                                        {"t": tariff_id})
        assert result.first() is None
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_rls_tariffs.py -q`
Expected: FAIL — row is visible cross-org without RLS.

**Step 3: Write minimal implementation**
```python
# backend/migrations/versions/0030_rls_tariffs.py
"""enable row-level security on tariffs"""
from alembic import op

revision = "0030"
down_revision = "0029"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE tariffs ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE tariffs FORCE ROW LEVEL SECURITY")
    op.execute("""
        CREATE POLICY tariffs_isolation ON tariffs
        USING (organization_id = NULLIF(current_setting('app.current_org', true), '')::uuid)
    """)


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS tariffs_isolation ON tariffs")
    op.execute("ALTER TABLE tariffs DISABLE ROW LEVEL SECURITY")
```

**Step 4: Run to verify it passes**
Run: `alembic upgrade head && pytest tests/integration/test_rls_tariffs.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: enable RLS isolation policy on tariffs"`

---

### Task 6: `TariffWriteRequest` API-level validation (effective date range)

**Files:**
- Create: `backend/app/api/routes_tariffs.py`
- Test: `backend/tests/test_routes_tariffs_validation.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_routes_tariffs_validation.py
import datetime
import pytest
from pydantic import ValidationError


def test_effective_to_must_not_precede_effective_from():
    from app.api.routes_tariffs import TariffWriteRequest
    import uuid
    with pytest.raises(ValidationError):
        TariffWriteRequest(
            utility_account_id=uuid.uuid4(),
            effective_from=datetime.date(2026, 2, 1),
            effective_to=datetime.date(2026, 1, 1),
        )


def test_effective_to_none_is_allowed():
    from app.api.routes_tariffs import TariffWriteRequest
    import uuid
    req = TariffWriteRequest(
        utility_account_id=uuid.uuid4(), effective_from=datetime.date(2026, 1, 1),
    )
    assert req.effective_to is None
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/test_routes_tariffs_validation.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.api.routes_tariffs'`

**Step 3: Write minimal implementation**
```python
# backend/app/api/routes_tariffs.py
import datetime
import uuid
from fastapi import APIRouter
from pydantic import BaseModel, model_validator

router = APIRouter(tags=["tariffs"])


class TariffWriteRequest(BaseModel):
    utility_account_id: uuid.UUID
    modality: str = "convencional"
    effective_from: datetime.date
    effective_to: datetime.date | None = None
    rates: dict = {}
    source: str | None = None
    organization_id: uuid.UUID | None = None  # accepted but always ignored server-side

    @model_validator(mode="after")
    def effective_to_not_before_effective_from(self) -> "TariffWriteRequest":
        if self.effective_to is not None and self.effective_to < self.effective_from:
            raise ValueError("effective_to must not precede effective_from")
        return self
```

**Step 4: Run test to verify it passes**
Run: `pytest tests/test_routes_tariffs_validation.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add TariffWriteRequest with effective-date-range validation"`

---

### Task 7: `POST /tariffs` and `GET /tariffs` routes

**Files:**
- Modify: `backend/app/api/routes_tariffs.py`
- Modify: `backend/app/main.py`
- Test: `backend/tests/integration/test_tariffs_route.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_tariffs_route.py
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
async def test_post_and_get_tariffs_scoped_to_session_org(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        site = (await client.post("/sites", json={"name": f"Tariff Site {uuid.uuid4()}",
                                                    "area_m2": 100}, cookies={COOKIE_NAME: cookie})).json()
        ua = (await client.post("/utility-accounts", json={
            "site_id": site["id"], "utility_provider_name": "Concessionaria Z",
            "account_number": f"ACC-{uuid.uuid4()}"}, cookies={COOKIE_NAME: cookie})).json()

        resp = await client.post("/tariffs", json={
            "utility_account_id": ua["id"], "modality": "convencional",
            "effective_from": "2026-01-01", "rates": {"te": 0.75, "tusd": 0.35},
        }, cookies={COOKIE_NAME: cookie})
        assert resp.status_code == 201
        body = resp.json()
        assert body["utility_account_id"] == ua["id"]
        assert body["organization_id"] == org_id

        list_resp = await client.get(f"/tariffs?utility_account_id={ua['id']}",
                                      cookies={COOKIE_NAME: cookie})
    assert list_resp.status_code == 200
    assert any(t["id"] == body["id"] for t in list_resp.json())
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_tariffs_route.py -q`
Expected: FAIL with `404 Not Found` (route doesn't exist yet).

**Step 3: Write minimal implementation**
```python
# backend/app/api/routes_tariffs.py (append)
from fastapi import Depends, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.auth.dependencies import require_permission
from app.db import get_db_for_session
from app.models.tariff import Tariff


def _tariff_to_dict(tariff: Tariff) -> dict:
    return {
        "id": str(tariff.id), "organization_id": str(tariff.organization_id),
        "utility_account_id": str(tariff.utility_account_id), "modality": tariff.modality,
        "effective_from": tariff.effective_from.isoformat(),
        "effective_to": tariff.effective_to.isoformat() if tariff.effective_to else None,
        "rates": tariff.rates, "source": tariff.source,
    }


@router.post("/tariffs", status_code=status.HTTP_201_CREATED)
async def create_tariff(
    payload: TariffWriteRequest,
    session: dict = Depends(require_permission("tariffs.write")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    tariff = Tariff(
        organization_id=organization_id, utility_account_id=payload.utility_account_id,
        modality=payload.modality, effective_from=payload.effective_from,
        effective_to=payload.effective_to, rates=payload.rates, source=payload.source,
    )
    db.add(tariff)
    await db.commit()
    return _tariff_to_dict(tariff)


@router.get("/tariffs")
async def list_tariffs(
    utility_account_id: uuid.UUID | None = None,
    session: dict = Depends(require_permission("tariffs.read")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    query = select(Tariff).where(Tariff.organization_id == organization_id)
    if utility_account_id is not None:
        query = query.where(Tariff.utility_account_id == utility_account_id)
    rows = (await db.execute(query)).scalars().all()
    return [_tariff_to_dict(t) for t in rows]
```
```python
# backend/app/main.py
from app.api.routes_tariffs import router as tariffs_router
# ... application.include_router(tariffs_router)
```

**Step 4: Run test to verify it passes**
Run: `pytest tests/integration/test_tariffs_route.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add POST/GET /tariffs routes"`

---

### Task 8: `GET /tariffs/{tariff_id}` route

**Files:**
- Modify: `backend/app/api/routes_tariffs.py`
- Modify: `backend/tests/integration/test_tariffs_route.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_tariffs_route.py (append)
@pytest.mark.asyncio
async def test_get_tariff_by_id(monkeypatch):
    cookie, _ = await _admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        site = (await client.post("/sites", json={"name": f"Tariff Site 2 {uuid.uuid4()}",
                                                    "area_m2": 100}, cookies={COOKIE_NAME: cookie})).json()
        ua = (await client.post("/utility-accounts", json={
            "site_id": site["id"], "utility_provider_name": "Concessionaria Z2",
            "account_number": f"ACC-{uuid.uuid4()}"}, cookies={COOKIE_NAME: cookie})).json()
        created = (await client.post("/tariffs", json={
            "utility_account_id": ua["id"], "effective_from": "2026-01-01"},
            cookies={COOKIE_NAME: cookie})).json()

        resp = await client.get(f"/tariffs/{created['id']}", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 200
    assert resp.json()["id"] == created["id"]


@pytest.mark.asyncio
async def test_get_tariff_unknown_id_returns_404(monkeypatch):
    cookie, _ = await _admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get(f"/tariffs/{uuid.uuid4()}", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 404
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_tariffs_route.py -q`
Expected: FAIL with `404` turning into a generic FastAPI 404 for an undefined route (no handler),
not the application's own `HTTPException(404, "tariff not found")` — distinguishable once the
assertions on the wrong-id test fail to match the expected detail/behavior for the known-id test,
which currently 404s for lack of any route at all.

**Step 3: Write minimal implementation**
```python
# backend/app/api/routes_tariffs.py (append)
from fastapi import HTTPException


@router.get("/tariffs/{tariff_id}")
async def get_tariff(
    tariff_id: uuid.UUID,
    session: dict = Depends(require_permission("tariffs.read")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    tariff = (await db.execute(
        select(Tariff).where(Tariff.id == tariff_id, Tariff.organization_id == organization_id)
    )).scalar_one_or_none()
    if tariff is None:
        raise HTTPException(status_code=404, detail="tariff not found")
    return _tariff_to_dict(tariff)
```

**Step 4: Run test to verify it passes**
Run: `pytest tests/integration/test_tariffs_route.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add GET /tariffs/{tariff_id} route"`

---

### Task 9: `PATCH /tariffs/{tariff_id}` route

**Files:**
- Modify: `backend/app/api/routes_tariffs.py`
- Modify: `backend/tests/integration/test_tariffs_route.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_tariffs_route.py (append)
@pytest.mark.asyncio
async def test_patch_tariff_closes_effective_to(monkeypatch):
    cookie, _ = await _admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        site = (await client.post("/sites", json={"name": f"Tariff Site 3 {uuid.uuid4()}",
                                                    "area_m2": 100}, cookies={COOKIE_NAME: cookie})).json()
        ua = (await client.post("/utility-accounts", json={
            "site_id": site["id"], "utility_provider_name": "Concessionaria Z3",
            "account_number": f"ACC-{uuid.uuid4()}"}, cookies={COOKIE_NAME: cookie})).json()
        created = (await client.post("/tariffs", json={
            "utility_account_id": ua["id"], "effective_from": "2026-01-01"},
            cookies={COOKIE_NAME: cookie})).json()

        resp = await client.patch(f"/tariffs/{created['id']}",
                                   json={"effective_to": "2026-06-30"},
                                   cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 200
    assert resp.json()["effective_to"] == "2026-06-30"
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_tariffs_route.py -q`
Expected: FAIL with `405 Method Not Allowed` (no PATCH handler yet).

**Step 3: Write minimal implementation**
```python
# backend/app/api/routes_tariffs.py (append)
class TariffUpdateRequest(BaseModel):
    modality: str | None = None
    effective_to: datetime.date | None = None
    rates: dict | None = None
    source: str | None = None


@router.patch("/tariffs/{tariff_id}")
async def update_tariff(
    tariff_id: uuid.UUID,
    payload: TariffUpdateRequest,
    session: dict = Depends(require_permission("tariffs.write")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    tariff = (await db.execute(
        select(Tariff).where(Tariff.id == tariff_id, Tariff.organization_id == organization_id)
    )).scalar_one_or_none()
    if tariff is None:
        raise HTTPException(status_code=404, detail="tariff not found")
    for field_name, value in payload.model_dump(exclude_unset=True).items():
        setattr(tariff, field_name, value)
    await db.commit()
    return _tariff_to_dict(tariff)
```

**Step 4: Run test to verify it passes**
Run: `pytest tests/integration/test_tariffs_route.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add PATCH /tariffs/{tariff_id} route"`

---

### Task 10: Cross-org HTTP isolation test — `GET /tariffs/{id}` → 404

**Files:**
- Modify: `backend/tests/integration/test_tariffs_route.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_tariffs_route.py (append)
from app.models.organization import Organization
from app.models.role import Role
from app.models.permission import Permission
from app.models.role_permission import RolePermission


@pytest.mark.asyncio
async def test_get_tariff_from_another_org_returns_404(monkeypatch):
    cookie, _ = await _admin_cookie(monkeypatch)
    suffix = uuid.uuid4()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        site = (await client.post("/sites", json={"name": f"Tariff Site 4 {suffix}",
                                                    "area_m2": 100}, cookies={COOKIE_NAME: cookie})).json()
        ua = (await client.post("/utility-accounts", json={
            "site_id": site["id"], "utility_provider_name": "Concessionaria Z4",
            "account_number": f"ACC-{suffix}"}, cookies={COOKIE_NAME: cookie})).json()
        created = (await client.post("/tariffs", json={
            "utility_account_id": ua["id"], "effective_from": "2026-01-01"},
            cookies={COOKIE_NAME: cookie})).json()

    async with AsyncSessionLocal() as session:
        org_b = Organization(name=f"Tariff Route Iso B {suffix}")
        session.add(org_b)
        await session.flush()
        role_b = Role(organization_id=org_b.id, name="tariff_role_b", is_system_role=False)
        session.add(role_b)
        await session.flush()
        tariffs_read = (await session.execute(
            select(Permission).where(Permission.code == "tariffs.read"))).scalar_one()
        session.add(RolePermission(role_id=role_b.id, permission_id=tariffs_read.id))
        user_b = User(email=f"tariff-iso-b-{suffix}@test.local")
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
        resp_b = await client.get(f"/tariffs/{created['id']}", cookies={COOKIE_NAME: cookie_b})
    assert resp_b.status_code == 404
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_tariffs_route.py::test_get_tariff_from_another_org_returns_404 -q`
Expected: PASS already (Task 5's RLS + Task 8's org-scoped query already satisfy this) — run it now
to confirm green, then keep it permanently as this phase's HTTP-level isolation proof for
`tariffs`.

**Step 3-5:** No new implementation.
Run: `pytest tests/integration/test_tariffs_route.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "test: add HTTP-level cross-org isolation test for GET /tariffs/{id}"`

---

### Task 11: RLS-wiring regression test for `POST /tariffs`

**Files:**
- Create: `backend/tests/integration/test_tariffs_route_enforces_rls.py`

Proves `create_tariff` is wired to `get_db_for_session` (RLS-enforced), not the plain `get_db` —
the exact class of bug Fase 2 regressed on once (fixed in `481df21`). Uses the same
spying-dependency-override technique as `test_memberships_route_enforces_rls.py`.

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_tariffs_route_enforces_rls.py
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
async def test_post_tariffs_uses_get_db_for_session_not_plain_get_db(monkeypatch):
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
        site = (await client.post("/sites", json={"name": f"RLS Wiring Site {uuid.uuid4()}",
                                                    "area_m2": 1}, cookies={COOKIE_NAME: cookie})).json()
        ua = (await client.post("/utility-accounts", json={
            "site_id": site["id"], "utility_provider_name": "P", "account_number": "A1"},
            cookies={COOKIE_NAME: cookie})).json()
        resp = await client.post("/tariffs", json={
            "utility_account_id": ua["id"], "effective_from": "2026-01-01"},
            cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 201
    assert calls["plain"] == 0, "POST /tariffs must never use the plain (non-RLS) get_db"
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_tariffs_route_enforces_rls.py -q`
Expected: PASS already (Task 7's route already depends on `get_db_for_session`) — run it now to
confirm, then keep as the permanent RLS-wiring regression guard for this route.

**Step 3-5:** No new implementation.
Run: `pytest tests/integration/test_tariffs_route_enforces_rls.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "test: add RLS-wiring regression test for POST /tariffs"`

---

# Part B — `energy_bills` and `bill_line_items` tables

### Task 12: `EnergyBill` model

**Files:**
- Create: `backend/app/models/energy_bill.py`
- Modify: `backend/app/models/__init__.py`
- Test: `backend/tests/test_models_energy_bill.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_models_energy_bill.py
def test_energy_bills_table_has_expected_columns_and_constraints():
    from app.models.energy_bill import EnergyBill
    cols = {c.name for c in EnergyBill.__table__.columns}
    assert {"id", "organization_id", "utility_account_id", "ingestion_batch_id",
            "reference_month", "issue_date", "due_date", "total_amount", "total_consumption",
            "unit", "declared_tariff_modality", "tariff_id", "status", "source_file_id",
            "field_confidence", "confirmed_by_user_id", "confirmed_at",
            "created_at", "updated_at"} <= cols
    assert EnergyBill.__table__.c.organization_id.nullable is False
    assert EnergyBill.__table__.c.source_file_id.nullable is False
    constraint_names = {c.name for c in EnergyBill.__table__.constraints}
    assert "ck_energy_bills_total_amount_nonnegative" in constraint_names
    assert "ck_energy_bills_total_consumption_nonnegative" in constraint_names
    assert "ck_energy_bills_status" in constraint_names
    assert "ck_energy_bills_declared_tariff_modality" in constraint_names
    assert "ck_energy_bills_due_date_after_issue" in constraint_names
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/test_models_energy_bill.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.models.energy_bill'`

**Step 3: Write minimal implementation**
```python
# backend/app/models/energy_bill.py
import uuid
from datetime import date, datetime
from decimal import Decimal
from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, Numeric, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column
from app.models.base import Base


class EnergyBill(Base):
    __tablename__ = "energy_bills"
    __table_args__ = (
        CheckConstraint("total_amount >= 0", name="ck_energy_bills_total_amount_nonnegative"),
        CheckConstraint("total_consumption >= 0",
                         name="ck_energy_bills_total_consumption_nonnegative"),
        CheckConstraint(
            "status IN ('imported','under_review','audited','disputed','paid')",
            name="ck_energy_bills_status",
        ),
        CheckConstraint(
            "declared_tariff_modality IS NULL OR "
            "declared_tariff_modality IN ('convencional','branca','verde','azul')",
            name="ck_energy_bills_declared_tariff_modality",
        ),
        CheckConstraint("due_date IS NULL OR due_date >= issue_date",
                         name="ck_energy_bills_due_date_after_issue"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True,
                                           server_default=func.gen_random_uuid())
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False)
    utility_account_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("utility_accounts.id"), nullable=False)
    ingestion_batch_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("ingestion_batches.id"), nullable=False)
    reference_month: Mapped[date] = mapped_column(Date, nullable=False)
    issue_date: Mapped[date] = mapped_column(Date, nullable=False)
    due_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    total_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    total_consumption: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    unit: Mapped[str] = mapped_column(nullable=False, server_default="kWh")
    declared_tariff_modality: Mapped[str | None] = mapped_column(nullable=True)
    tariff_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tariffs.id"), nullable=True)
    status: Mapped[str] = mapped_column(nullable=False, server_default="imported")
    source_file_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("files.id"), nullable=False)
    field_confidence: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default="{}")
    confirmed_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=True)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                  server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                  server_default=func.now(),
                                                  onupdate=func.now(), nullable=False)
```
```python
# backend/app/models/__init__.py (append)
from app.models.energy_bill import EnergyBill  # noqa: F401
```

**Step 4: Run test to verify it passes**
Run: `pytest tests/test_models_energy_bill.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add EnergyBill model"`

---

### Task 13: Migration `0031_create_energy_bills`

**Files:**
- Create: `backend/migrations/versions/0031_create_energy_bills.py`
- Test: `backend/tests/integration/test_migration_energy_bills.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_migration_energy_bills.py
import uuid
import pytest
from sqlalchemy import text
from app.db import engine


async def _seed_prereqs(conn, suffix):
    org_id = (await conn.execute(text(
        f"INSERT INTO organizations (name) VALUES ('Bill Migration Org {suffix}') "
        "RETURNING id"))).scalar()
    site_id = (await conn.execute(text(
        "INSERT INTO sites (organization_id, name, area_m2) VALUES (:o, 'B Site', 100) "
        "RETURNING id"), {"o": org_id})).scalar()
    ua_id = (await conn.execute(text(
        "INSERT INTO utility_accounts (organization_id, site_id, utility_provider_name, "
        "account_number) VALUES (:o, :s, 'Prov', 'A1') RETURNING id"),
        {"o": org_id, "s": site_id})).scalar()
    ds_id = (await conn.execute(text(
        "INSERT INTO data_sources (organization_id, type, name) VALUES (:o, 'spreadsheet', 'up') "
        "RETURNING id"), {"o": org_id})).scalar()
    batch_id = (await conn.execute(text(
        "INSERT INTO ingestion_batches (organization_id, data_source_id, status) "
        "VALUES (:o, :d, 'succeeded') RETURNING id"), {"o": org_id, "d": ds_id})).scalar()
    file_id = (await conn.execute(text(
        "INSERT INTO files (organization_id, bucket_key, original_filename, mime_type, "
        "size_bytes, purpose) VALUES (:o, 'k', 'f.csv', 'text/csv', 10, 'bill_source') "
        "RETURNING id"), {"o": org_id})).scalar()
    return org_id, ua_id, batch_id, file_id


@pytest.mark.asyncio
async def test_energy_bills_table_rejects_negative_total_amount():
    async with engine.begin() as conn:
        org_id, ua_id, batch_id, file_id = await _seed_prereqs(conn, uuid.uuid4())
        with pytest.raises(Exception):
            await conn.execute(text(
                "INSERT INTO energy_bills (organization_id, utility_account_id, "
                "ingestion_batch_id, reference_month, issue_date, total_amount, "
                "total_consumption, source_file_id) VALUES (:o, :u, :b, '2026-01-01', "
                "'2026-01-10', -1, 100, :f)"),
                {"o": org_id, "u": ua_id, "b": batch_id, "f": file_id})


@pytest.mark.asyncio
async def test_energy_bills_table_accepts_valid_row():
    async with engine.begin() as conn:
        org_id, ua_id, batch_id, file_id = await _seed_prereqs(conn, uuid.uuid4())
        bill_id = (await conn.execute(text(
            "INSERT INTO energy_bills (organization_id, utility_account_id, "
            "ingestion_batch_id, reference_month, issue_date, total_amount, "
            "total_consumption, source_file_id) VALUES (:o, :u, :b, '2026-01-01', "
            "'2026-01-10', 1500.00, 1000.000, :f) RETURNING id"),
            {"o": org_id, "u": ua_id, "b": batch_id, "f": file_id})).scalar()
        assert bill_id is not None


@pytest.mark.asyncio
async def test_energy_bills_table_rejects_due_date_before_issue_date():
    async with engine.begin() as conn:
        org_id, ua_id, batch_id, file_id = await _seed_prereqs(conn, uuid.uuid4())
        with pytest.raises(Exception):
            await conn.execute(text(
                "INSERT INTO energy_bills (organization_id, utility_account_id, "
                "ingestion_batch_id, reference_month, issue_date, due_date, total_amount, "
                "total_consumption, source_file_id) VALUES (:o, :u, :b, '2026-01-01', "
                "'2026-01-10', '2026-01-01', 100, 100, :f)"),
                {"o": org_id, "u": ua_id, "b": batch_id, "f": file_id})
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_migration_energy_bills.py -q`
Expected: FAIL with `UndefinedTable: relation "energy_bills" does not exist`

**Step 3: Write minimal implementation**
```python
# backend/migrations/versions/0031_create_energy_bills.py
"""create energy_bills"""
from alembic import op
import sqlalchemy as sa

revision = "0031"
down_revision = "0030"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "energy_bills",
        sa.Column("id", sa.dialects.postgresql.UUID(as_uuid=True), primary_key=True,
                   server_default=sa.text("gen_random_uuid()")),
        sa.Column("organization_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("utility_account_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("utility_accounts.id"), nullable=False),
        sa.Column("ingestion_batch_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("ingestion_batches.id"), nullable=False),
        sa.Column("reference_month", sa.Date, nullable=False),
        sa.Column("issue_date", sa.Date, nullable=False),
        sa.Column("due_date", sa.Date, nullable=True),
        sa.Column("total_amount", sa.Numeric(14, 2), nullable=False),
        sa.Column("total_consumption", sa.Numeric(14, 3), nullable=False),
        sa.Column("unit", sa.Text, nullable=False, server_default="kWh"),
        sa.Column("declared_tariff_modality", sa.Text, nullable=True),
        sa.Column("tariff_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("tariffs.id"), nullable=True),
        sa.Column("status", sa.Text, nullable=False, server_default="imported"),
        sa.Column("source_file_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("files.id"), nullable=False),
        sa.Column("field_confidence", sa.dialects.postgresql.JSONB, nullable=False,
                   server_default="{}"),
        sa.Column("confirmed_by_user_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("users.id"), nullable=True),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                   server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False,
                   server_default=sa.text("now()")),
        sa.CheckConstraint("total_amount >= 0", name="ck_energy_bills_total_amount_nonnegative"),
        sa.CheckConstraint("total_consumption >= 0",
                            name="ck_energy_bills_total_consumption_nonnegative"),
        sa.CheckConstraint("status IN ('imported','under_review','audited','disputed','paid')",
                            name="ck_energy_bills_status"),
        sa.CheckConstraint(
            "declared_tariff_modality IS NULL OR "
            "declared_tariff_modality IN ('convencional','branca','verde','azul')",
            name="ck_energy_bills_declared_tariff_modality",
        ),
        sa.CheckConstraint("due_date IS NULL OR due_date >= issue_date",
                            name="ck_energy_bills_due_date_after_issue"),
    )


def downgrade() -> None:
    op.drop_table("energy_bills")
```

**Step 4: Run to verify it passes**
Run: `alembic upgrade head && pytest tests/integration/test_migration_energy_bills.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add energy_bills migration with money/date/status CHECK constraints"`

---

### Task 14: Migration `0032_rls_energy_bills`

**Files:**
- Create: `backend/migrations/versions/0032_rls_energy_bills.py`
- Test: `backend/tests/integration/test_rls_energy_bills.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_rls_energy_bills.py
import uuid
import pytest
from sqlalchemy import text
from app.db import tenant_scoped_session


@pytest.mark.asyncio
async def test_org_a_cannot_read_org_b_energy_bill():
    suffix = uuid.uuid4()
    async for session in tenant_scoped_session(None):
        rows = (await session.execute(text(
            "INSERT INTO organizations (name) VALUES "
            f"('Bill Iso A {suffix}'), ('Bill Iso B {suffix}') RETURNING id, name"
        ))).all()
        await session.commit()
    by_name = {name: str(oid) for oid, name in rows}
    org_a_id = by_name[f"Bill Iso A {suffix}"]
    org_b_id = by_name[f"Bill Iso B {suffix}"]

    async for session in tenant_scoped_session(org_a_id):
        site_id = (await session.execute(text(
            "INSERT INTO sites (organization_id, name, area_m2) VALUES (:o, 'Iso Site', 100) "
            "RETURNING id"), {"o": org_a_id})).scalar()
        ua_id = (await session.execute(text(
            "INSERT INTO utility_accounts (organization_id, site_id, utility_provider_name, "
            "account_number) VALUES (:o, :s, 'Prov', 'A1') RETURNING id"),
            {"o": org_a_id, "s": site_id})).scalar()
        ds_id = (await session.execute(text(
            "INSERT INTO data_sources (organization_id, type, name) VALUES "
            "(:o, 'spreadsheet', 'up') RETURNING id"), {"o": org_a_id})).scalar()
        batch_id = (await session.execute(text(
            "INSERT INTO ingestion_batches (organization_id, data_source_id, status) "
            "VALUES (:o, :d, 'succeeded') RETURNING id"), {"o": org_a_id, "d": ds_id})).scalar()
        file_id = (await session.execute(text(
            "INSERT INTO files (organization_id, bucket_key, original_filename, mime_type, "
            "size_bytes, purpose) VALUES (:o, 'k', 'f.csv', 'text/csv', 10, 'bill_source') "
            "RETURNING id"), {"o": org_a_id})).scalar()
        bill_id = (await session.execute(text(
            "INSERT INTO energy_bills (organization_id, utility_account_id, "
            "ingestion_batch_id, reference_month, issue_date, total_amount, "
            "total_consumption, source_file_id) VALUES (:o, :u, :b, '2026-01-01', "
            "'2026-01-10', 100, 100, :f) RETURNING id"),
            {"o": org_a_id, "u": ua_id, "b": batch_id, "f": file_id})).scalar()
        await session.commit()

    async for session in tenant_scoped_session(org_b_id):
        result = await session.execute(text("SELECT id FROM energy_bills WHERE id = :b"),
                                        {"b": bill_id})
        assert result.first() is None
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_rls_energy_bills.py -q`
Expected: FAIL — row is visible cross-org without RLS.

**Step 3: Write minimal implementation**
```python
# backend/migrations/versions/0032_rls_energy_bills.py
"""enable row-level security on energy_bills"""
from alembic import op

revision = "0032"
down_revision = "0031"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE energy_bills ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE energy_bills FORCE ROW LEVEL SECURITY")
    op.execute("""
        CREATE POLICY energy_bills_isolation ON energy_bills
        USING (organization_id = NULLIF(current_setting('app.current_org', true), '')::uuid)
    """)


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS energy_bills_isolation ON energy_bills")
    op.execute("ALTER TABLE energy_bills DISABLE ROW LEVEL SECURITY")
```

**Step 4: Run to verify it passes**
Run: `alembic upgrade head && pytest tests/integration/test_rls_energy_bills.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: enable RLS isolation policy on energy_bills"`

---

### Task 15: `BillLineItem` model (+ close out Task 2's regression test)

**Files:**
- Create: `backend/app/models/bill_line_item.py`
- Modify: `backend/app/models/__init__.py`
- Test: `backend/tests/test_models_bill_line_item.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_models_bill_line_item.py
def test_bill_line_items_table_has_expected_columns_and_constraints():
    from app.models.bill_line_item import BillLineItem
    cols = {c.name for c in BillLineItem.__table__.columns}
    assert {"id", "organization_id", "energy_bill_id", "description", "category", "quantity",
            "unit", "unit_price", "amount", "created_at", "updated_at"} <= cols
    assert BillLineItem.__table__.c.organization_id.nullable is False
    constraint_names = {c.name for c in BillLineItem.__table__.constraints}
    assert "ck_bill_line_items_category" in constraint_names
    assert "ck_bill_line_items_unit_required_for_quantities" in constraint_names
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/test_models_bill_line_item.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.models.bill_line_item'`

**Step 3: Write minimal implementation**
```python
# backend/app/models/bill_line_item.py
import uuid
from datetime import datetime
from decimal import Decimal
from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Numeric, Text, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column
from app.models.base import Base


class BillLineItem(Base):
    __tablename__ = "bill_line_items"
    __table_args__ = (
        CheckConstraint(
            "category IN ('energy','demand','tax','fee','penalty','other')",
            name="ck_bill_line_items_category",
        ),
        CheckConstraint(
            "category NOT IN ('energy','demand') OR unit IS NOT NULL",
            name="ck_bill_line_items_unit_required_for_quantities",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True,
                                           server_default=func.gen_random_uuid())
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False)
    energy_bill_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("energy_bills.id"), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str] = mapped_column(nullable=False, server_default="other")
    quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    unit: Mapped[str | None] = mapped_column(nullable=True)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                  server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                  server_default=func.now(),
                                                  onupdate=func.now(), nullable=False)
```
```python
# backend/app/models/__init__.py (append)
from app.models.bill_line_item import BillLineItem  # noqa: F401
```

**Step 4: Run test to verify it passes**
Run: `pytest tests/test_models_bill_line_item.py -q`
Also re-run Task 2's test, now that all three models exist:
Run: `pytest tests/test_audit_exclude_coverage_m2.py -q`
Expected: both PASS

**Step 5: Commit**
`git commit -m "feat: add BillLineItem model (closes out M2 AUDITED_EXCLUDE coverage check)"`

---

### Task 16: Migration `0033_create_bill_line_items`

**Files:**
- Create: `backend/migrations/versions/0033_create_bill_line_items.py`
- Test: `backend/tests/integration/test_migration_bill_line_items.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_migration_bill_line_items.py
import uuid
import pytest
from sqlalchemy import text
from app.db import engine


async def _seed_bill(conn, suffix):
    org_id = (await conn.execute(text(
        f"INSERT INTO organizations (name) VALUES ('LineItem Migration Org {suffix}') "
        "RETURNING id"))).scalar()
    site_id = (await conn.execute(text(
        "INSERT INTO sites (organization_id, name, area_m2) VALUES (:o, 'LI Site', 100) "
        "RETURNING id"), {"o": org_id})).scalar()
    ua_id = (await conn.execute(text(
        "INSERT INTO utility_accounts (organization_id, site_id, utility_provider_name, "
        "account_number) VALUES (:o, :s, 'Prov', 'A1') RETURNING id"),
        {"o": org_id, "s": site_id})).scalar()
    ds_id = (await conn.execute(text(
        "INSERT INTO data_sources (organization_id, type, name) VALUES (:o, 'spreadsheet', 'up') "
        "RETURNING id"), {"o": org_id})).scalar()
    batch_id = (await conn.execute(text(
        "INSERT INTO ingestion_batches (organization_id, data_source_id, status) "
        "VALUES (:o, :d, 'succeeded') RETURNING id"), {"o": org_id, "d": ds_id})).scalar()
    file_id = (await conn.execute(text(
        "INSERT INTO files (organization_id, bucket_key, original_filename, mime_type, "
        "size_bytes, purpose) VALUES (:o, 'k', 'f.csv', 'text/csv', 10, 'bill_source') "
        "RETURNING id"), {"o": org_id})).scalar()
    bill_id = (await conn.execute(text(
        "INSERT INTO energy_bills (organization_id, utility_account_id, ingestion_batch_id, "
        "reference_month, issue_date, total_amount, total_consumption, source_file_id) "
        "VALUES (:o, :u, :b, '2026-01-01', '2026-01-10', 100, 100, :f) RETURNING id"),
        {"o": org_id, "u": ua_id, "b": batch_id, "f": file_id})).scalar()
    return org_id, bill_id


@pytest.mark.asyncio
async def test_bill_line_items_requires_unit_for_energy_category():
    async with engine.begin() as conn:
        org_id, bill_id = await _seed_bill(conn, uuid.uuid4())
        with pytest.raises(Exception):
            await conn.execute(text(
                "INSERT INTO bill_line_items (organization_id, energy_bill_id, description, "
                "category, quantity, unit_price, amount) VALUES "
                "(:o, :b, 'Consumo', 'energy', 100, 1.5, 150)"),
                {"o": org_id, "b": bill_id})


@pytest.mark.asyncio
async def test_bill_line_items_accepts_valid_row_with_unit():
    async with engine.begin() as conn:
        org_id, bill_id = await _seed_bill(conn, uuid.uuid4())
        item_id = (await conn.execute(text(
            "INSERT INTO bill_line_items (organization_id, energy_bill_id, description, "
            "category, quantity, unit, unit_price, amount) VALUES "
            "(:o, :b, 'Consumo', 'energy', 100, 'kWh', 1.5, 150) RETURNING id"),
            {"o": org_id, "b": bill_id})).scalar()
        assert item_id is not None


@pytest.mark.asyncio
async def test_bill_line_items_tax_category_does_not_require_unit():
    async with engine.begin() as conn:
        org_id, bill_id = await _seed_bill(conn, uuid.uuid4())
        item_id = (await conn.execute(text(
            "INSERT INTO bill_line_items (organization_id, energy_bill_id, description, "
            "category, quantity, unit_price, amount) VALUES "
            "(:o, :b, 'ICMS', 'tax', 1, 30, 30) RETURNING id"),
            {"o": org_id, "b": bill_id})).scalar()
        assert item_id is not None
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_migration_bill_line_items.py -q`
Expected: FAIL with `UndefinedTable: relation "bill_line_items" does not exist`

**Step 3: Write minimal implementation**
```python
# backend/migrations/versions/0033_create_bill_line_items.py
"""create bill_line_items"""
from alembic import op
import sqlalchemy as sa

revision = "0033"
down_revision = "0032"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "bill_line_items",
        sa.Column("id", sa.dialects.postgresql.UUID(as_uuid=True), primary_key=True,
                   server_default=sa.text("gen_random_uuid()")),
        sa.Column("organization_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("energy_bill_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("energy_bills.id"), nullable=False),
        sa.Column("description", sa.Text, nullable=False),
        sa.Column("category", sa.Text, nullable=False, server_default="other"),
        sa.Column("quantity", sa.Numeric(14, 3), nullable=False),
        sa.Column("unit", sa.Text, nullable=True),
        sa.Column("unit_price", sa.Numeric(14, 4), nullable=False),
        sa.Column("amount", sa.Numeric(14, 2), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                   server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False,
                   server_default=sa.text("now()")),
        sa.CheckConstraint("category IN ('energy','demand','tax','fee','penalty','other')",
                            name="ck_bill_line_items_category"),
        sa.CheckConstraint("category NOT IN ('energy','demand') OR unit IS NOT NULL",
                            name="ck_bill_line_items_unit_required_for_quantities"),
    )


def downgrade() -> None:
    op.drop_table("bill_line_items")
```

**Step 4: Run to verify it passes**
Run: `alembic upgrade head && pytest tests/integration/test_migration_bill_line_items.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add bill_line_items migration with category/unit CHECK constraints"`

---

### Task 17: Migration `0034_rls_bill_line_items`

**Files:**
- Create: `backend/migrations/versions/0034_rls_bill_line_items.py`
- Test: `backend/tests/integration/test_rls_bill_line_items.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_rls_bill_line_items.py
import uuid
import pytest
from sqlalchemy import text
from app.db import tenant_scoped_session


@pytest.mark.asyncio
async def test_org_a_cannot_read_org_b_bill_line_item():
    suffix = uuid.uuid4()
    async for session in tenant_scoped_session(None):
        rows = (await session.execute(text(
            "INSERT INTO organizations (name) VALUES "
            f"('LineItem Iso A {suffix}'), ('LineItem Iso B {suffix}') RETURNING id, name"
        ))).all()
        await session.commit()
    by_name = {name: str(oid) for oid, name in rows}
    org_a_id = by_name[f"LineItem Iso A {suffix}"]
    org_b_id = by_name[f"LineItem Iso B {suffix}"]

    async for session in tenant_scoped_session(org_a_id):
        site_id = (await session.execute(text(
            "INSERT INTO sites (organization_id, name, area_m2) VALUES (:o, 'Iso Site', 100) "
            "RETURNING id"), {"o": org_a_id})).scalar()
        ua_id = (await session.execute(text(
            "INSERT INTO utility_accounts (organization_id, site_id, utility_provider_name, "
            "account_number) VALUES (:o, :s, 'Prov', 'A1') RETURNING id"),
            {"o": org_a_id, "s": site_id})).scalar()
        ds_id = (await session.execute(text(
            "INSERT INTO data_sources (organization_id, type, name) VALUES "
            "(:o, 'spreadsheet', 'up') RETURNING id"), {"o": org_a_id})).scalar()
        batch_id = (await session.execute(text(
            "INSERT INTO ingestion_batches (organization_id, data_source_id, status) "
            "VALUES (:o, :d, 'succeeded') RETURNING id"), {"o": org_a_id, "d": ds_id})).scalar()
        file_id = (await session.execute(text(
            "INSERT INTO files (organization_id, bucket_key, original_filename, mime_type, "
            "size_bytes, purpose) VALUES (:o, 'k', 'f.csv', 'text/csv', 10, 'bill_source') "
            "RETURNING id"), {"o": org_a_id})).scalar()
        bill_id = (await session.execute(text(
            "INSERT INTO energy_bills (organization_id, utility_account_id, "
            "ingestion_batch_id, reference_month, issue_date, total_amount, "
            "total_consumption, source_file_id) VALUES (:o, :u, :b, '2026-01-01', "
            "'2026-01-10', 100, 100, :f) RETURNING id"),
            {"o": org_a_id, "u": ua_id, "b": batch_id, "f": file_id})).scalar()
        item_id = (await session.execute(text(
            "INSERT INTO bill_line_items (organization_id, energy_bill_id, description, "
            "category, quantity, unit, unit_price, amount) VALUES "
            "(:o, :bill, 'Consumo', 'energy', 100, 'kWh', 1.5, 150) RETURNING id"),
            {"o": org_a_id, "bill": bill_id})).scalar()
        await session.commit()

    async for session in tenant_scoped_session(org_b_id):
        result = await session.execute(text("SELECT id FROM bill_line_items WHERE id = :i"),
                                        {"i": item_id})
        assert result.first() is None
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_rls_bill_line_items.py -q`
Expected: FAIL — row is visible cross-org without RLS.

**Step 3: Write minimal implementation**
```python
# backend/migrations/versions/0034_rls_bill_line_items.py
"""enable row-level security on bill_line_items"""
from alembic import op

revision = "0034"
down_revision = "0033"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE bill_line_items ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE bill_line_items FORCE ROW LEVEL SECURITY")
    op.execute("""
        CREATE POLICY bill_line_items_isolation ON bill_line_items
        USING (organization_id = NULLIF(current_setting('app.current_org', true), '')::uuid)
    """)


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS bill_line_items_isolation ON bill_line_items")
    op.execute("ALTER TABLE bill_line_items DISABLE ROW LEVEL SECURITY")
```

**Step 4: Run to verify it passes**
Run: `alembic upgrade head && pytest tests/integration/test_rls_bill_line_items.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: enable RLS isolation policy on bill_line_items"`

---

# Part C — Bill template parser (deterministic, DB-free, TDD unit tests)

### Task 18: `parse_energy_bill_csv` — valid bill, full confidence

**Files:**
- Create: `backend/app/billing/__init__.py`
- Create: `backend/app/billing/bill_template_parser.py`
- Test: `backend/tests/test_bill_template_parser.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_bill_template_parser.py
import datetime
from decimal import Decimal


def test_parses_valid_bill_with_full_confidence_and_optional_due_date():
    from app.billing.bill_template_parser import parse_energy_bill_csv
    csv_bytes = (
        "reference_month,issue_date,due_date,total_amount,total_consumption,unit,"
        "declared_tariff_modality,line_description,line_category,line_quantity,line_unit,"
        "line_unit_price,line_amount\n"
        "2026-01-01,2026-01-10,2026-01-25,1500.00,1000.000,kWh,convencional,"
        "Consumo ponta,energy,1000.000,kWh,1.5,1500.00\n"
    ).encode("utf-8")

    parsed = parse_energy_bill_csv(csv_bytes)

    assert parsed.reference_month == datetime.date(2026, 1, 1)
    assert parsed.issue_date == datetime.date(2026, 1, 10)
    assert parsed.due_date == datetime.date(2026, 1, 25)
    assert parsed.total_amount == Decimal("1500.00")
    assert parsed.total_consumption == Decimal("1000.000")
    assert parsed.unit == "kWh"
    assert parsed.declared_tariff_modality == "convencional"
    assert len(parsed.line_items) == 1
    assert parsed.line_items[0].category == "energy"
    assert parsed.line_items[0].unit == "kWh"
    assert parsed.line_item_errors == []
    assert parsed.field_confidence == {
        "reference_month": 1.0, "issue_date": 1.0, "total_amount": 1.0,
        "total_consumption": 1.0, "unit": 1.0, "declared_tariff_modality": 1.0,
    }
    # due_date is optional: its presence/absence never appears in field_confidence at all.
    assert "due_date" not in parsed.field_confidence


def test_due_date_is_optional_and_absence_does_not_lower_confidence():
    from app.billing.bill_template_parser import parse_energy_bill_csv
    csv_bytes = (
        "reference_month,issue_date,due_date,total_amount,total_consumption,unit,"
        "declared_tariff_modality,line_description,line_category,line_quantity,line_unit,"
        "line_unit_price,line_amount\n"
        "2026-01-01,2026-01-10,,1500.00,1000.000,kWh,convencional,"
        "Consumo ponta,energy,1000.000,kWh,1.5,1500.00\n"
    ).encode("utf-8")

    parsed = parse_energy_bill_csv(csv_bytes)

    assert parsed.due_date is None
    assert "due_date" not in parsed.field_confidence
    assert parsed.field_confidence["total_amount"] == 1.0
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/test_bill_template_parser.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.billing'`

**Step 3: Write minimal implementation**
```python
# backend/app/billing/__init__.py
```
```python
# backend/app/billing/bill_template_parser.py
import csv
import io
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation

ALLOWED_LINE_CATEGORIES = {"energy", "demand", "tax", "fee", "penalty", "other"}

# `BILL_TEMPLATES` is a registry so a future concessionária-specific layout can be added as a
# new entry (architecture.md §11's "parser por template cadastrável por concessionária") without
# a schema change. V1 ships exactly one template; `parse_energy_bill_csv` only implements it.
BILL_TEMPLATES = {"default_v1"}


class BillParseError(Exception):
    """Raised when the uploaded CSV cannot be parsed into a bill at all (e.g. no data rows, or
    a required header field has no value and no deterministic fallback). The caller (the upload
    route) catches this and marks the ingestion_batch as 'failed' without creating any
    energy_bills row — the uploaded file itself is still preserved in `files` regardless, since
    storage happens before parsing is attempted."""


@dataclass
class LineItemError:
    row_number: int
    reason: str


@dataclass
class ParsedLineItem:
    description: str
    category: str
    quantity: Decimal
    unit: str | None
    unit_price: Decimal
    amount: Decimal


@dataclass
class ParsedBill:
    reference_month: date
    issue_date: date
    due_date: date | None
    total_amount: Decimal
    total_consumption: Decimal
    unit: str
    declared_tariff_modality: str | None
    line_items: list[ParsedLineItem] = field(default_factory=list)
    line_item_errors: list[LineItemError] = field(default_factory=list)
    field_confidence: dict[str, float] = field(default_factory=dict)


def parse_energy_bill_csv(content: bytes, template: str = "default_v1") -> ParsedBill:
    if template not in BILL_TEMPLATES:
        raise BillParseError(f"unknown bill template: {template!r}")

    rows = list(csv.DictReader(io.StringIO(content.decode("utf-8"))))
    if not rows:
        raise BillParseError("uploaded file has no data rows")

    first = rows[0]
    field_confidence: dict[str, float] = {}

    def _required_date(key: str) -> date:
        raw = (first.get(key) or "").strip()
        if not raw:
            raise BillParseError(f"missing required field: {key}")
        try:
            value = date.fromisoformat(raw)
        except ValueError:
            raise BillParseError(f"unparsable {key}: {raw!r}")
        field_confidence[key] = 1.0
        return value

    reference_month = _required_date("reference_month")
    issue_date = _required_date("issue_date")

    due_date_raw = (first.get("due_date") or "").strip()
    due_date = date.fromisoformat(due_date_raw) if due_date_raw else None

    total_consumption_raw = (first.get("total_consumption") or "").strip()
    if not total_consumption_raw:
        raise BillParseError("missing required field: total_consumption")
    try:
        total_consumption = Decimal(total_consumption_raw)
    except InvalidOperation:
        raise BillParseError(f"unparsable total_consumption: {total_consumption_raw!r}")
    field_confidence["total_consumption"] = 1.0

    unit = (first.get("unit") or "").strip()
    if not unit:
        raise BillParseError("missing required field: unit")
    field_confidence["unit"] = 1.0

    declared_tariff_modality = (first.get("declared_tariff_modality") or "").strip() or None
    if declared_tariff_modality is not None:
        field_confidence["declared_tariff_modality"] = 1.0

    line_items: list[ParsedLineItem] = []
    line_item_errors: list[LineItemError] = []
    for row_number, row in enumerate(rows, start=2):  # header is row 1
        category = (row.get("line_category") or "other").strip() or "other"
        if category not in ALLOWED_LINE_CATEGORIES:
            line_item_errors.append(LineItemError(row_number, f"unknown line_category: {category!r}"))
            continue
        try:
            quantity = Decimal(row["line_quantity"])
            unit_price = Decimal(row["line_unit_price"])
            amount = Decimal(row["line_amount"])
        except (InvalidOperation, KeyError, TypeError):
            line_item_errors.append(LineItemError(row_number, "invalid numeric value in line item"))
            continue
        line_items.append(ParsedLineItem(
            description=(row.get("line_description") or "").strip() or "Item",
            category=category, quantity=quantity,
            unit=(row.get("line_unit") or "").strip() or None,
            unit_price=unit_price, amount=amount,
        ))

    total_amount_raw = (first.get("total_amount") or "").strip()
    if total_amount_raw:
        try:
            total_amount = Decimal(total_amount_raw)
        except InvalidOperation:
            raise BillParseError(f"unparsable total_amount: {total_amount_raw!r}")
        field_confidence["total_amount"] = 1.0
    elif line_items:
        total_amount = sum((li.amount for li in line_items), Decimal("0"))
        field_confidence["total_amount"] = 0.6  # best-effort fallback derivation
    else:
        raise BillParseError(
            "missing required field: total_amount (and no valid line items to derive it from)"
        )

    return ParsedBill(
        reference_month=reference_month, issue_date=issue_date, due_date=due_date,
        total_amount=total_amount, total_consumption=total_consumption, unit=unit,
        declared_tariff_modality=declared_tariff_modality, line_items=line_items,
        line_item_errors=line_item_errors, field_confidence=field_confidence,
    )
```

**Step 4: Run test to verify it passes**
Run: `pytest tests/test_bill_template_parser.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add parse_energy_bill_csv for valid bills with full-confidence fields"`

---

### Task 19: `parse_energy_bill_csv` — missing `total_amount` falls back to line-item sum (low confidence)

**Files:**
- Modify: `backend/tests/test_bill_template_parser.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_bill_template_parser.py (append)
def test_missing_total_amount_falls_back_to_sum_of_line_items_with_lower_confidence():
    from app.billing.bill_template_parser import parse_energy_bill_csv
    from decimal import Decimal
    csv_bytes = (
        "reference_month,issue_date,due_date,total_amount,total_consumption,unit,"
        "declared_tariff_modality,line_description,line_category,line_quantity,line_unit,"
        "line_unit_price,line_amount\n"
        "2026-01-01,2026-01-10,,,1000.000,kWh,convencional,"
        "Consumo ponta,energy,800.000,kWh,1.5,1200.00\n"
        "2026-01-01,2026-01-10,,,1000.000,kWh,convencional,"
        "Demanda contratada,demand,50.000,kW,0,300.00\n"
    ).encode("utf-8")

    parsed = parse_energy_bill_csv(csv_bytes)

    assert parsed.total_amount == Decimal("1500.00")
    assert parsed.field_confidence["total_amount"] == 0.6
    assert len(parsed.line_items) == 2
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/test_bill_template_parser.py::test_missing_total_amount_falls_back_to_sum_of_line_items_with_lower_confidence -q`
Expected: PASS already (Task 18's implementation already handles this fallback branch) — run it
now to confirm green, then keep as the permanent regression test for the low-confidence fallback
rule.

**Step 3-5:** No new implementation.
Run: `pytest tests/test_bill_template_parser.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "test: confirm missing total_amount falls back to line-item sum with 0.6 confidence"`

---

### Task 20: `parse_energy_bill_csv` — unknown `line_category` is a captured line-item error, not a crash

**Files:**
- Modify: `backend/tests/test_bill_template_parser.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_bill_template_parser.py (append)
def test_unknown_line_category_is_a_captured_error_other_rows_still_parsed():
    from app.billing.bill_template_parser import parse_energy_bill_csv
    csv_bytes = (
        "reference_month,issue_date,due_date,total_amount,total_consumption,unit,"
        "declared_tariff_modality,line_description,line_category,line_quantity,line_unit,"
        "line_unit_price,line_amount\n"
        "2026-01-01,2026-01-10,,1500.00,1000.000,kWh,convencional,"
        "Item estranho,nonsense,1,un,1,1\n"
        "2026-01-01,2026-01-10,,1500.00,1000.000,kWh,convencional,"
        "Consumo ponta,energy,1000.000,kWh,1.5,1500.00\n"
    ).encode("utf-8")

    parsed = parse_energy_bill_csv(csv_bytes)

    assert len(parsed.line_items) == 1
    assert parsed.line_items[0].category == "energy"
    assert len(parsed.line_item_errors) == 1
    assert parsed.line_item_errors[0].row_number == 2
    assert "nonsense" in parsed.line_item_errors[0].reason
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/test_bill_template_parser.py::test_unknown_line_category_is_a_captured_error_other_rows_still_parsed -q`
Expected: PASS already (Task 18's implementation already captures unknown `line_category` as a
`LineItemError`) — run it now to confirm green, then keep as the permanent regression test for the
"never raises on a bad line item" requirement.

**Step 3-5:** No new implementation.
Run: `pytest tests/test_bill_template_parser.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "test: confirm unknown line_category is captured as a line-item error, not a crash"`

---

### Task 21: `parse_energy_bill_csv` — zero data rows fails the whole batch deterministically

**Files:**
- Modify: `backend/tests/test_bill_template_parser.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_bill_template_parser.py (append)
import pytest


def test_zero_data_rows_raises_bill_parse_error():
    from app.billing.bill_template_parser import parse_energy_bill_csv, BillParseError
    csv_bytes = (
        "reference_month,issue_date,due_date,total_amount,total_consumption,unit,"
        "declared_tariff_modality,line_description,line_category,line_quantity,line_unit,"
        "line_unit_price,line_amount\n"
    ).encode("utf-8")

    with pytest.raises(BillParseError, match="no data rows"):
        parse_energy_bill_csv(csv_bytes)


def test_missing_required_header_field_with_no_fallback_raises_bill_parse_error():
    from app.billing.bill_template_parser import parse_energy_bill_csv, BillParseError
    csv_bytes = (
        "reference_month,issue_date,due_date,total_amount,total_consumption,unit,"
        "declared_tariff_modality,line_description,line_category,line_quantity,line_unit,"
        "line_unit_price,line_amount\n"
        ",2026-01-10,,1500.00,1000.000,kWh,convencional,"
        "Consumo ponta,energy,1000.000,kWh,1.5,1500.00\n"
    ).encode("utf-8")

    with pytest.raises(BillParseError, match="reference_month"):
        parse_energy_bill_csv(csv_bytes)
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/test_bill_template_parser.py::test_zero_data_rows_raises_bill_parse_error tests/test_bill_template_parser.py::test_missing_required_header_field_with_no_fallback_raises_bill_parse_error -q`
Expected: PASS already (Task 18's implementation already raises `BillParseError` for both cases) —
run now to confirm green, then keep as the permanent regression tests for the "no partial/guessed
bill is ever created" rule from Assumption #3.

**Step 3-5:** No new implementation.
Run: `pytest tests/test_bill_template_parser.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "test: confirm zero data rows and missing required header fields fail the whole bill parse deterministically"`

---

# Part D — M2-1: Upload route (tela 9)

### Task 22: `bill_review_confidence_threshold` setting

**Files:**
- Modify: `backend/app/config.py`
- Test: `backend/tests/test_config.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_config.py (append)
def test_settings_have_a_bill_review_confidence_threshold_default_and_override(monkeypatch):
    from app.config import Settings
    assert Settings().bill_review_confidence_threshold == 0.8
    monkeypatch.setenv("VOLTAI_BILL_REVIEW_CONFIDENCE_THRESHOLD", "0.9")
    assert Settings().bill_review_confidence_threshold == 0.9
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/test_config.py -q`
Expected: FAIL with `AttributeError: 'Settings' object has no attribute 'bill_review_confidence_threshold'`

**Step 3: Write minimal implementation**
```python
# backend/app/config.py (add field to Settings)
    bill_review_confidence_threshold: float = 0.8
```

**Step 4: Run test to verify it passes**
Run: `pytest tests/test_config.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add bill_review_confidence_threshold setting"`

---

### Task 23: `POST /energy-bills/import` — route skeleton (file always preserved before parsing)

**Files:**
- Create: `backend/app/api/routes_bills.py`
- Modify: `backend/app/main.py`
- Test: `backend/tests/integration/test_import_bill_route_skeleton.py`

This establishes M2-1's literal acceptance text first, independent of parsing: the raw uploaded
bytes are written to `files` (`purpose='bill_source'`) before `parse_energy_bill_csv` is ever
called — a completely unparseable upload still never loses the original file.

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_import_bill_route_skeleton.py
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
async def test_import_bill_preserves_original_file_even_when_parsing_fails(monkeypatch):
    from app import storage as storage_module
    storage_module._reset_file_storage_for_tests()
    cookie, org_id = await _admin_cookie(monkeypatch)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        site = (await client.post("/sites", json={"name": f"Bill Site {uuid.uuid4()}",
                                                    "area_m2": 100}, cookies={COOKIE_NAME: cookie})).json()
        ua = (await client.post("/utility-accounts", json={
            "site_id": site["id"], "utility_provider_name": "Prov",
            "account_number": f"ACC-{uuid.uuid4()}"}, cookies={COOKIE_NAME: cookie})).json()

        # Header-only CSV: guaranteed to fail parsing (zero data rows), per Task 21.
        csv_content = (
            "reference_month,issue_date,due_date,total_amount,total_consumption,unit,"
            "declared_tariff_modality,line_description,line_category,line_quantity,line_unit,"
            "line_unit_price,line_amount\n"
        ).encode("utf-8")
        resp = await client.post(
            "/energy-bills/import",
            data={"utility_account_id": ua["id"]},
            files={"file": ("bill.csv", csv_content, "text/csv")},
            cookies={COOKIE_NAME: cookie},
        )
    assert resp.status_code == 201
    body = resp.json()
    assert body["status"] == "failed"
    assert body["energy_bill_id"] is None

    async for session in tenant_scoped_session(org_id):
        batch = (await session.execute(
            select(IngestionBatch).where(IngestionBatch.id == uuid.UUID(body["id"]))
        )).scalar_one()
        file_row = (await session.execute(
            select(File).where(File.ingestion_batch_id == batch.id)
        )).scalar_one()
    assert file_row.purpose == "bill_source"
    assert file_row.original_filename == "bill.csv"
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_import_bill_route_skeleton.py -q`
Expected: FAIL with `404 Not Found` (route doesn't exist yet).

**Step 3: Write minimal implementation**
```python
# backend/app/api/routes_bills.py
import uuid
from fastapi import APIRouter, Depends, Form, HTTPException, UploadFile, File as FastAPIFile, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.auth.dependencies import require_permission
from app.billing.bill_template_parser import BillParseError, parse_energy_bill_csv
from app.db import get_db_for_session
from app.models.data_source import DataSource
from app.models.file import File
from app.models.ingestion_batch import IngestionBatch
from app.models.utility_account import UtilityAccount
from app.storage import get_file_storage

router = APIRouter(tags=["bills"])


@router.post("/energy-bills/import", status_code=status.HTTP_201_CREATED)
async def import_energy_bill(
    utility_account_id: uuid.UUID = Form(...),
    file: UploadFile = FastAPIFile(...),
    session: dict = Depends(require_permission("bills.write")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    utility_account = (await db.execute(
        select(UtilityAccount).where(UtilityAccount.id == utility_account_id,
                                      UtilityAccount.organization_id == organization_id)
    )).scalar_one_or_none()
    if utility_account is None:
        raise HTTPException(status_code=404, detail="utility account not found")

    content = await file.read()

    data_source = DataSource(organization_id=organization_id, type="spreadsheet",
                              name=f"bill-upload:{file.filename}")
    db.add(data_source)
    await db.flush()

    batch = IngestionBatch(organization_id=organization_id, data_source_id=data_source.id,
                            status="processing")
    db.add(batch)
    await db.flush()

    # The raw file is written to storage and recorded in `files` BEFORE any parsing is
    # attempted — M2-1's acceptance criterion ("arquivo original preservado em files, nunca
    # descartado após parse") holds even if the parse below fails completely.
    storage = get_file_storage()
    bucket_key = f"{organization_id}/bills/{batch.id}/{file.filename}"
    storage.save(bucket_key, content)
    source_file = File(
        organization_id=organization_id, bucket_key=bucket_key,
        original_filename=file.filename, mime_type=file.content_type or "text/csv",
        size_bytes=len(content), purpose="bill_source", ingestion_batch_id=batch.id,
    )
    db.add(source_file)
    await db.flush()

    try:
        parse_energy_bill_csv(content)
    except BillParseError as exc:
        batch.status = "failed"
        batch.error_summary = str(exc)
        batch.row_count = 0
        batch.error_count = 1
        await db.commit()
        return {"id": str(batch.id), "status": batch.status, "error_summary": batch.error_summary,
                "energy_bill_id": None}

    batch.status = "succeeded"
    await db.commit()
    return {"id": str(batch.id), "status": batch.status, "energy_bill_id": None}
```
```python
# backend/app/main.py
from app.api.routes_bills import router as bills_router
# ... application.include_router(bills_router)
```

**Step 4: Run test to verify it passes**
Run: `pytest tests/integration/test_import_bill_route_skeleton.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add POST /energy-bills/import route skeleton (file preserved before parse)"`

---

### Task 24: `POST /energy-bills/import` — parse, resolve tariff, persist with confidence gating

**Files:**
- Modify: `backend/app/api/routes_bills.py`
- Test: `backend/tests/integration/test_import_bill_route_persists_bill.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_import_bill_route_persists_bill.py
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
from app.models.energy_bill import EnergyBill
from app.models.bill_line_item import BillLineItem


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
async def test_import_bill_persists_bill_and_line_items_with_full_confidence_when_tariff_registered(monkeypatch):
    from app import storage as storage_module
    storage_module._reset_file_storage_for_tests()
    cookie, org_id = await _admin_cookie(monkeypatch)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        site = (await client.post("/sites", json={"name": f"Bill Site 2 {uuid.uuid4()}",
                                                    "area_m2": 100}, cookies={COOKIE_NAME: cookie})).json()
        ua = (await client.post("/utility-accounts", json={
            "site_id": site["id"], "utility_provider_name": "Prov",
            "account_number": f"ACC-{uuid.uuid4()}"}, cookies={COOKIE_NAME: cookie})).json()
        await client.post("/tariffs", json={
            "utility_account_id": ua["id"], "modality": "convencional",
            "effective_from": "2025-01-01"}, cookies={COOKIE_NAME: cookie})

        csv_content = (
            "reference_month,issue_date,due_date,total_amount,total_consumption,unit,"
            "declared_tariff_modality,line_description,line_category,line_quantity,line_unit,"
            "line_unit_price,line_amount\n"
            "2026-01-01,2026-01-10,2026-01-25,1500.00,1000.000,kWh,convencional,"
            "Consumo ponta,energy,1000.000,kWh,1.5,1500.00\n"
        ).encode("utf-8")
        resp = await client.post(
            "/energy-bills/import",
            data={"utility_account_id": ua["id"]},
            files={"file": ("bill.csv", csv_content, "text/csv")},
            cookies={COOKIE_NAME: cookie},
        )
    assert resp.status_code == 201
    body = resp.json()
    assert body["status"] == "imported"
    assert body["energy_bill_id"] is not None

    async for session in tenant_scoped_session(org_id):
        bill = (await session.execute(
            select(EnergyBill).where(EnergyBill.id == uuid.UUID(body["energy_bill_id"]))
        )).scalar_one()
        line_items = (await session.execute(
            select(BillLineItem).where(BillLineItem.energy_bill_id == bill.id)
        )).scalars().all()
    assert bill.tariff_id is not None
    assert bill.status == "imported"
    assert all(c >= 0.8 for c in bill.field_confidence.values())
    assert len(line_items) == 1


@pytest.mark.asyncio
async def test_import_bill_is_under_review_when_no_effective_tariff_is_registered(monkeypatch):
    from app import storage as storage_module
    storage_module._reset_file_storage_for_tests()
    cookie, org_id = await _admin_cookie(monkeypatch)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        site = (await client.post("/sites", json={"name": f"Bill Site 3 {uuid.uuid4()}",
                                                    "area_m2": 100}, cookies={COOKIE_NAME: cookie})).json()
        ua = (await client.post("/utility-accounts", json={
            "site_id": site["id"], "utility_provider_name": "Prov",
            "account_number": f"ACC-{uuid.uuid4()}"}, cookies={COOKIE_NAME: cookie})).json()
        # No tariff registered for this utility_account at all.

        csv_content = (
            "reference_month,issue_date,due_date,total_amount,total_consumption,unit,"
            "declared_tariff_modality,line_description,line_category,line_quantity,line_unit,"
            "line_unit_price,line_amount\n"
            "2026-01-01,2026-01-10,,1500.00,1000.000,kWh,convencional,"
            "Consumo ponta,energy,1000.000,kWh,1.5,1500.00\n"
        ).encode("utf-8")
        resp = await client.post(
            "/energy-bills/import",
            data={"utility_account_id": ua["id"]},
            files={"file": ("bill.csv", csv_content, "text/csv")},
            cookies={COOKIE_NAME: cookie},
        )
    body = resp.json()
    assert body["status"] == "under_review"

    async for session in tenant_scoped_session(org_id):
        bill = (await session.execute(
            select(EnergyBill).where(EnergyBill.id == uuid.UUID(body["energy_bill_id"]))
        )).scalar_one()
    assert bill.tariff_id is None
    assert bill.field_confidence["tariff_id"] == 0.0
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_import_bill_route_persists_bill.py -q`
Expected: FAIL — Task 23's skeleton never creates an `EnergyBill` row, so `energy_bill_id` stays
`None` in every response.

**Step 3: Write minimal implementation**
```python
# backend/app/api/routes_bills.py (modify import_energy_bill)
from app.config import settings
from app.models.bill_line_item import BillLineItem
from app.models.energy_bill import EnergyBill
from app.models.tariff import Tariff


def _bill_to_dict(bill: EnergyBill, line_items: list[BillLineItem]) -> dict:
    return {
        "id": str(bill.id), "organization_id": str(bill.organization_id),
        "utility_account_id": str(bill.utility_account_id),
        "ingestion_batch_id": str(bill.ingestion_batch_id),
        "reference_month": bill.reference_month.isoformat(), "issue_date": bill.issue_date.isoformat(),
        "due_date": bill.due_date.isoformat() if bill.due_date else None,
        "total_amount": str(bill.total_amount), "total_consumption": str(bill.total_consumption),
        "unit": bill.unit, "declared_tariff_modality": bill.declared_tariff_modality,
        "tariff_id": str(bill.tariff_id) if bill.tariff_id else None, "status": bill.status,
        "source_file_id": str(bill.source_file_id), "field_confidence": bill.field_confidence,
        "confirmed_by_user_id": str(bill.confirmed_by_user_id) if bill.confirmed_by_user_id else None,
        "confirmed_at": bill.confirmed_at.isoformat() if bill.confirmed_at else None,
        "line_items": [
            {"id": str(li.id), "description": li.description, "category": li.category,
             "quantity": str(li.quantity), "unit": li.unit, "unit_price": str(li.unit_price),
             "amount": str(li.amount)}
            for li in line_items
        ],
    }


@router.post("/energy-bills/import", status_code=status.HTTP_201_CREATED)
async def import_energy_bill(
    utility_account_id: uuid.UUID = Form(...),
    file: UploadFile = FastAPIFile(...),
    session: dict = Depends(require_permission("bills.write")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    utility_account = (await db.execute(
        select(UtilityAccount).where(UtilityAccount.id == utility_account_id,
                                      UtilityAccount.organization_id == organization_id)
    )).scalar_one_or_none()
    if utility_account is None:
        raise HTTPException(status_code=404, detail="utility account not found")

    content = await file.read()

    data_source = DataSource(organization_id=organization_id, type="spreadsheet",
                              name=f"bill-upload:{file.filename}")
    db.add(data_source)
    await db.flush()

    batch = IngestionBatch(organization_id=organization_id, data_source_id=data_source.id,
                            status="processing")
    db.add(batch)
    await db.flush()

    storage = get_file_storage()
    bucket_key = f"{organization_id}/bills/{batch.id}/{file.filename}"
    storage.save(bucket_key, content)
    source_file = File(
        organization_id=organization_id, bucket_key=bucket_key,
        original_filename=file.filename, mime_type=file.content_type or "text/csv",
        size_bytes=len(content), purpose="bill_source", ingestion_batch_id=batch.id,
    )
    db.add(source_file)
    await db.flush()

    try:
        parsed = parse_energy_bill_csv(content)
    except BillParseError as exc:
        batch.status = "failed"
        batch.error_summary = str(exc)
        batch.row_count = 0
        batch.error_count = 1
        await db.commit()
        return {"id": str(batch.id), "status": batch.status, "error_summary": batch.error_summary,
                "energy_bill_id": None}

    effective_tariffs = (await db.execute(
        select(Tariff).where(
            Tariff.utility_account_id == utility_account_id,
            Tariff.organization_id == organization_id,
            Tariff.effective_from <= parsed.issue_date,
            (Tariff.effective_to.is_(None)) | (Tariff.effective_to >= parsed.issue_date),
        )
    )).scalars().all()
    field_confidence = dict(parsed.field_confidence)
    tariff_id = None
    if len(effective_tariffs) == 1:
        tariff_id = effective_tariffs[0].id
        field_confidence["tariff_id"] = 1.0
    else:
        field_confidence["tariff_id"] = 0.0

    bill_status = (
        "under_review" if min(field_confidence.values()) < settings.bill_review_confidence_threshold
        else "imported"
    )
    bill = EnergyBill(
        organization_id=organization_id, utility_account_id=utility_account_id,
        ingestion_batch_id=batch.id, reference_month=parsed.reference_month,
        issue_date=parsed.issue_date, due_date=parsed.due_date, total_amount=parsed.total_amount,
        total_consumption=parsed.total_consumption, unit=parsed.unit,
        declared_tariff_modality=parsed.declared_tariff_modality, tariff_id=tariff_id,
        source_file_id=source_file.id, field_confidence=field_confidence, status=bill_status,
    )
    db.add(bill)
    await db.flush()

    line_items: list[BillLineItem] = []
    for item in parsed.line_items:
        line_item = BillLineItem(
            organization_id=organization_id, energy_bill_id=bill.id, description=item.description,
            category=item.category, quantity=item.quantity, unit=item.unit,
            unit_price=item.unit_price, amount=item.amount,
        )
        db.add(line_item)
        line_items.append(line_item)

    batch.row_count = len(parsed.line_items)
    batch.error_count = len(parsed.line_item_errors)
    batch.status = "partially_failed" if parsed.line_item_errors else "succeeded"
    if parsed.line_item_errors:
        batch.error_summary = "; ".join(e.reason for e in parsed.line_item_errors[:5])
    await db.commit()

    return {"id": str(batch.id), "status": bill.status, "energy_bill_id": str(bill.id),
            "bill": _bill_to_dict(bill, line_items)}
```

**Step 4: Run test to verify it passes**
Run: `pytest tests/integration/test_import_bill_route_persists_bill.py -q`
Also re-run Task 23's test to confirm no regression:
Run: `pytest tests/integration/test_import_bill_route_skeleton.py -q`
Expected: both PASS

**Step 5: Commit**
`git commit -m "feat: parse and persist energy_bills/bill_line_items with tariff auto-resolution and confidence gating"`

---

### Task 25: `POST /energy-bills/import` rejects unknown `utility_account_id` (404)

**Files:**
- Modify: `backend/tests/integration/test_import_bill_route_skeleton.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_import_bill_route_skeleton.py (append)
@pytest.mark.asyncio
async def test_import_bill_rejects_unknown_utility_account_id(monkeypatch):
    from app import storage as storage_module
    storage_module._reset_file_storage_for_tests()
    cookie, _ = await _admin_cookie(monkeypatch)
    csv_content = b"reference_month,issue_date,due_date,total_amount,total_consumption,unit,declared_tariff_modality,line_description,line_category,line_quantity,line_unit,line_unit_price,line_amount\n"
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(
            "/energy-bills/import",
            data={"utility_account_id": str(uuid.uuid4())},
            files={"file": ("bill.csv", csv_content, "text/csv")},
            cookies={COOKIE_NAME: cookie},
        )
    assert resp.status_code == 404
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_import_bill_route_skeleton.py::test_import_bill_rejects_unknown_utility_account_id -q`
Expected: PASS already (Task 23's `utility_account` lookup already 404s for an unknown id) — run
now to confirm green, then keep as a permanent regression test.

**Step 3-5:** No new implementation.
Run: `pytest tests/integration/test_import_bill_route_skeleton.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "test: confirm POST /energy-bills/import rejects an unknown utility_account_id with 404"`

---

### Task 26: `POST /energy-bills/import` does not resolve another org's `utility_account_id`

**Files:**
- Modify: `backend/tests/integration/test_import_bill_route_skeleton.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_import_bill_route_skeleton.py (append)
from app.models.organization import Organization
from app.models.site import Site as SiteModel
from app.models.utility_account import UtilityAccount as UtilityAccountModel


@pytest.mark.asyncio
async def test_import_bill_does_not_resolve_another_orgs_utility_account(monkeypatch):
    from app import storage as storage_module
    storage_module._reset_file_storage_for_tests()
    cookie, _ = await _admin_cookie(monkeypatch)
    suffix = uuid.uuid4()

    async with AsyncSessionLocal() as session:
        org_b = Organization(name=f"Bill Import Iso B {suffix}")
        session.add(org_b)
        await session.flush()
        site_b = SiteModel(organization_id=org_b.id, name=f"Org B Site {suffix}", area_m2=1)
        session.add(site_b)
        await session.flush()
        ua_b = UtilityAccountModel(organization_id=org_b.id, site_id=site_b.id,
                                    utility_provider_name="Prov B", account_number=f"B-{suffix}")
        session.add(ua_b)
        await session.commit()
        ua_b_id = ua_b.id

    csv_content = b"reference_month,issue_date,due_date,total_amount,total_consumption,unit,declared_tariff_modality,line_description,line_category,line_quantity,line_unit,line_unit_price,line_amount\n"
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(
            "/energy-bills/import",
            data={"utility_account_id": str(ua_b_id)},
            files={"file": ("bill.csv", csv_content, "text/csv")},
            cookies={COOKIE_NAME: cookie},
        )
    assert resp.status_code == 404
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_import_bill_route_skeleton.py::test_import_bill_does_not_resolve_another_orgs_utility_account -q`
Expected: PASS already (Task 23's `UtilityAccount.organization_id == organization_id` filter
already excludes org B's account) — run now to confirm green, then keep as the permanent
cross-org regression guard for the import pipeline.

**Step 3-5:** No new implementation.
Run: `pytest tests/integration/test_import_bill_route_skeleton.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "test: confirm bill import never resolves another org's utility_account_id"`

---

### Task 27: RLS-wiring regression test for `POST /energy-bills/import`

**Files:**
- Create: `backend/tests/integration/test_import_bill_route_enforces_rls.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_import_bill_route_enforces_rls.py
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
async def test_import_bill_uses_get_db_for_session_not_plain_get_db(monkeypatch):
    from app import storage as storage_module
    storage_module._reset_file_storage_for_tests()

    calls = {"plain": 0}
    original_plain = db_module.get_db

    async def spy_plain(*args, **kwargs):
        calls["plain"] += 1
        async for s in original_plain(*args, **kwargs):
            yield s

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
        site = (await client.post("/sites", json={"name": f"RLS Bill Site {uuid.uuid4()}",
                                                    "area_m2": 1}, cookies={COOKIE_NAME: cookie})).json()
        ua = (await client.post("/utility-accounts", json={
            "site_id": site["id"], "utility_provider_name": "P", "account_number": "A1"},
            cookies={COOKIE_NAME: cookie})).json()
        csv_content = b"reference_month,issue_date,due_date,total_amount,total_consumption,unit,declared_tariff_modality,line_description,line_category,line_quantity,line_unit,line_unit_price,line_amount\n2026-01-01,2026-01-10,,100,10,kWh,convencional,Consumo,energy,10,kWh,10,100\n"
        resp = await client.post(
            "/energy-bills/import", data={"utility_account_id": ua["id"]},
            files={"file": ("bill.csv", csv_content, "text/csv")}, cookies={COOKIE_NAME: cookie},
        )
    assert resp.status_code == 201
    assert calls["plain"] == 0, "POST /energy-bills/import must never use the plain (non-RLS) get_db"
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_import_bill_route_enforces_rls.py -q`
Expected: PASS already (the route already depends on `get_db_for_session`) — run now to confirm,
then keep as the permanent RLS-wiring regression guard for this route.

**Step 3-5:** No new implementation.
Run: `pytest tests/integration/test_import_bill_route_enforces_rls.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "test: add RLS-wiring regression test for POST /energy-bills/import"`

---

# Part E — List/detail/correction + M2-2 confirm (tela 10)

### Task 28: `GET /energy-bills` (list, optional `status` filter) route

**Files:**
- Modify: `backend/app/api/routes_bills.py`
- Test: `backend/tests/integration/test_energy_bills_list_route.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_energy_bills_list_route.py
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


async def _import_bill(client, cookie, csv_content):
    site = (await client.post("/sites", json={"name": f"List Site {uuid.uuid4()}", "area_m2": 1},
                               cookies={COOKIE_NAME: cookie})).json()
    ua = (await client.post("/utility-accounts", json={
        "site_id": site["id"], "utility_provider_name": "P", "account_number": str(uuid.uuid4())},
        cookies={COOKIE_NAME: cookie})).json()
    resp = await client.post(
        "/energy-bills/import", data={"utility_account_id": ua["id"]},
        files={"file": ("bill.csv", csv_content, "text/csv")}, cookies={COOKIE_NAME: cookie},
    )
    return resp.json()


@pytest.mark.asyncio
async def test_list_energy_bills_filters_by_status(monkeypatch):
    from app import storage as storage_module
    storage_module._reset_file_storage_for_tests()
    cookie = await _admin_cookie(monkeypatch)

    full_confidence_csv = (
        b"reference_month,issue_date,due_date,total_amount,total_consumption,unit,"
        b"declared_tariff_modality,line_description,line_category,line_quantity,line_unit,"
        b"line_unit_price,line_amount\n"
        b"2026-01-01,2026-01-10,,100,10,kWh,convencional,Consumo,energy,10,kWh,10,100\n"
    )
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        body = await _import_bill(client, cookie, full_confidence_csv)
        assert body["status"] == "under_review"  # no tariff registered -> tariff_id confidence 0.0

        resp_under_review = await client.get("/energy-bills?status=under_review",
                                              cookies={COOKIE_NAME: cookie})
        resp_audited = await client.get("/energy-bills?status=audited", cookies={COOKIE_NAME: cookie})
    assert any(b["id"] == body["energy_bill_id"] for b in resp_under_review.json())
    assert not any(b["id"] == body["energy_bill_id"] for b in resp_audited.json())
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_energy_bills_list_route.py -q`
Expected: FAIL with `404 Not Found` (route doesn't exist yet).

**Step 3: Write minimal implementation**
```python
# backend/app/api/routes_bills.py (append)
@router.get("/energy-bills")
async def list_energy_bills(
    status_filter: str | None = None,
    session: dict = Depends(require_permission("bills.read")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    query = select(EnergyBill).where(EnergyBill.organization_id == organization_id)
    if status_filter is not None:
        query = query.where(EnergyBill.status == status_filter)
    rows = (await db.execute(query)).scalars().all()
    return [_bill_to_dict(b, []) for b in rows]
```
Note: FastAPI maps the query string `?status=under_review` to the `status_filter` parameter only
if the parameter is named `status`; rename the parameter to `status` to match the test's query
string exactly:
```python
@router.get("/energy-bills")
async def list_energy_bills(
    status: str | None = None,
    session: dict = Depends(require_permission("bills.read")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    query = select(EnergyBill).where(EnergyBill.organization_id == organization_id)
    if status is not None:
        query = query.where(EnergyBill.status == status)
    rows = (await db.execute(query)).scalars().all()
    return [_bill_to_dict(b, []) for b in rows]
```

**Step 4: Run test to verify it passes**
Run: `pytest tests/integration/test_energy_bills_list_route.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add GET /energy-bills route with optional status filter"`

---

### Task 29: `GET /energy-bills/{bill_id}` (detail incl. line items) route

**Files:**
- Modify: `backend/app/api/routes_bills.py`
- Test: `backend/tests/integration/test_energy_bills_detail_route.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_energy_bills_detail_route.py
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
async def test_get_energy_bill_detail_includes_line_items(monkeypatch):
    from app import storage as storage_module
    storage_module._reset_file_storage_for_tests()
    cookie = await _admin_cookie(monkeypatch)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        site = (await client.post("/sites", json={"name": f"Detail Site {uuid.uuid4()}",
                                                    "area_m2": 1}, cookies={COOKIE_NAME: cookie})).json()
        ua = (await client.post("/utility-accounts", json={
            "site_id": site["id"], "utility_provider_name": "P", "account_number": str(uuid.uuid4())},
            cookies={COOKIE_NAME: cookie})).json()
        csv_content = (
            b"reference_month,issue_date,due_date,total_amount,total_consumption,unit,"
            b"declared_tariff_modality,line_description,line_category,line_quantity,line_unit,"
            b"line_unit_price,line_amount\n"
            b"2026-01-01,2026-01-10,,100,10,kWh,convencional,Consumo,energy,10,kWh,10,100\n"
        )
        imported = (await client.post(
            "/energy-bills/import", data={"utility_account_id": ua["id"]},
            files={"file": ("bill.csv", csv_content, "text/csv")}, cookies={COOKIE_NAME: cookie},
        )).json()

        resp = await client.get(f"/energy-bills/{imported['energy_bill_id']}",
                                 cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 200
    body = resp.json()
    assert body["id"] == imported["energy_bill_id"]
    assert len(body["line_items"]) == 1
    assert body["line_items"][0]["category"] == "energy"


@pytest.mark.asyncio
async def test_get_energy_bill_detail_unknown_id_returns_404(monkeypatch):
    cookie = await _admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get(f"/energy-bills/{uuid.uuid4()}", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 404
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_energy_bills_detail_route.py -q`
Expected: FAIL — no `GET /energy-bills/{bill_id}` handler exists yet.

**Step 3: Write minimal implementation**
```python
# backend/app/api/routes_bills.py (append)
async def _load_line_items(db: AsyncSession, bill_id: uuid.UUID) -> list[BillLineItem]:
    return (await db.execute(
        select(BillLineItem).where(BillLineItem.energy_bill_id == bill_id)
    )).scalars().all()


@router.get("/energy-bills/{bill_id}")
async def get_energy_bill(
    bill_id: uuid.UUID,
    session: dict = Depends(require_permission("bills.read")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    bill = (await db.execute(
        select(EnergyBill).where(EnergyBill.id == bill_id, EnergyBill.organization_id == organization_id)
    )).scalar_one_or_none()
    if bill is None:
        raise HTTPException(status_code=404, detail="energy bill not found")
    line_items = await _load_line_items(db, bill.id)
    return _bill_to_dict(bill, line_items)
```
Also update `list_energy_bills` (Task 28) to use `_load_line_items` instead of always passing `[]`,
so list rows and detail rows look identical in shape — not required by any test yet, but keeps
`_bill_to_dict`'s contract consistent for the frontend tasks later in this plan:
```python
# backend/app/api/routes_bills.py (replace the body of list_energy_bills's return line)
    rows = (await db.execute(query)).scalars().all()
    return [_bill_to_dict(b, await _load_line_items(db, b.id)) for b in rows]
```

**Step 4: Run test to verify it passes**
Run: `pytest tests/integration/test_energy_bills_detail_route.py -q`
Also re-run Task 28's test to confirm no regression:
Run: `pytest tests/integration/test_energy_bills_list_route.py -q`
Expected: both PASS

**Step 5: Commit**
`git commit -m "feat: add GET /energy-bills/{bill_id} detail route with line items"`

---

### Task 30: Cross-org HTTP isolation test — `GET /energy-bills/{id}` → 404

**Files:**
- Modify: `backend/tests/integration/test_energy_bills_detail_route.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_energy_bills_detail_route.py (append)
from app.models.organization import Organization
from app.models.role import Role
from app.models.permission import Permission
from app.models.role_permission import RolePermission


@pytest.mark.asyncio
async def test_get_energy_bill_from_another_org_returns_404(monkeypatch):
    from app import storage as storage_module
    storage_module._reset_file_storage_for_tests()
    cookie = await _admin_cookie(monkeypatch)
    suffix = uuid.uuid4()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        site = (await client.post("/sites", json={"name": f"Detail Iso Site {suffix}",
                                                    "area_m2": 1}, cookies={COOKIE_NAME: cookie})).json()
        ua = (await client.post("/utility-accounts", json={
            "site_id": site["id"], "utility_provider_name": "P", "account_number": str(suffix)},
            cookies={COOKIE_NAME: cookie})).json()
        csv_content = (
            b"reference_month,issue_date,due_date,total_amount,total_consumption,unit,"
            b"declared_tariff_modality,line_description,line_category,line_quantity,line_unit,"
            b"line_unit_price,line_amount\n"
            b"2026-01-01,2026-01-10,,100,10,kWh,convencional,Consumo,energy,10,kWh,10,100\n"
        )
        imported = (await client.post(
            "/energy-bills/import", data={"utility_account_id": ua["id"]},
            files={"file": ("bill.csv", csv_content, "text/csv")}, cookies={COOKIE_NAME: cookie},
        )).json()

    async with AsyncSessionLocal() as session:
        org_b = Organization(name=f"Detail Route Iso B {suffix}")
        session.add(org_b)
        await session.flush()
        role_b = Role(organization_id=org_b.id, name="bill_role_b", is_system_role=False)
        session.add(role_b)
        await session.flush()
        bills_read = (await session.execute(
            select(Permission).where(Permission.code == "bills.read"))).scalar_one()
        session.add(RolePermission(role_id=role_b.id, permission_id=bills_read.id))
        user_b = User(email=f"bill-iso-b-{suffix}@test.local")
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
        resp_b = await client.get(f"/energy-bills/{imported['energy_bill_id']}",
                                   cookies={COOKIE_NAME: cookie_b})
    assert resp_b.status_code == 404
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_energy_bills_detail_route.py::test_get_energy_bill_from_another_org_returns_404 -q`
Expected: PASS already (Task 14's RLS + Task 29's org-scoped query already satisfy this) — run
now to confirm green, then keep as the permanent HTTP-level isolation proof for `energy_bills`.

**Step 3-5:** No new implementation.
Run: `pytest tests/integration/test_energy_bills_detail_route.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "test: add HTTP-level cross-org isolation test for GET /energy-bills/{id}"`

---

### Task 31: `PATCH /energy-bills/{bill_id}` — manual correction raises touched-field confidence to 1.0

**Files:**
- Modify: `backend/app/api/routes_bills.py`
- Test: `backend/tests/integration/test_energy_bills_patch_route.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_energy_bills_patch_route.py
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
async def test_patch_energy_bill_corrects_total_amount_and_raises_its_confidence(monkeypatch):
    from app import storage as storage_module
    storage_module._reset_file_storage_for_tests()
    cookie = await _admin_cookie(monkeypatch)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        site = (await client.post("/sites", json={"name": f"Patch Site {uuid.uuid4()}",
                                                    "area_m2": 1}, cookies={COOKIE_NAME: cookie})).json()
        ua = (await client.post("/utility-accounts", json={
            "site_id": site["id"], "utility_provider_name": "P", "account_number": str(uuid.uuid4())},
            cookies={COOKIE_NAME: cookie})).json()
        # No total_amount column value -> fallback derivation, confidence 0.6.
        csv_content = (
            b"reference_month,issue_date,due_date,total_amount,total_consumption,unit,"
            b"declared_tariff_modality,line_description,line_category,line_quantity,line_unit,"
            b"line_unit_price,line_amount\n"
            b"2026-01-01,2026-01-10,,,10,kWh,convencional,Consumo,energy,10,kWh,10,100\n"
        )
        imported = (await client.post(
            "/energy-bills/import", data={"utility_account_id": ua["id"]},
            files={"file": ("bill.csv", csv_content, "text/csv")}, cookies={COOKIE_NAME: cookie},
        )).json()
        bill_id = imported["energy_bill_id"]
        assert imported["bill"]["field_confidence"]["total_amount"] == 0.6

        resp = await client.patch(f"/energy-bills/{bill_id}", json={"total_amount": 150.0},
                                   cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 200
    body = resp.json()
    assert body["total_amount"] == "150.00" or float(body["total_amount"]) == 150.0
    assert body["field_confidence"]["total_amount"] == 1.0
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_energy_bills_patch_route.py -q`
Expected: FAIL with `405 Method Not Allowed` (no PATCH handler yet).

**Step 3: Write minimal implementation**
```python
# backend/app/api/routes_bills.py (append)
import datetime
from pydantic import BaseModel


class EnergyBillUpdateRequest(BaseModel):
    reference_month: datetime.date | None = None
    issue_date: datetime.date | None = None
    due_date: datetime.date | None = None
    total_amount: float | None = None
    total_consumption: float | None = None
    unit: str | None = None
    declared_tariff_modality: str | None = None
    tariff_id: uuid.UUID | None = None


@router.patch("/energy-bills/{bill_id}")
async def update_energy_bill(
    bill_id: uuid.UUID,
    payload: EnergyBillUpdateRequest,
    session: dict = Depends(require_permission("bills.write")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    bill = (await db.execute(
        select(EnergyBill).where(EnergyBill.id == bill_id, EnergyBill.organization_id == organization_id)
    )).scalar_one_or_none()
    if bill is None:
        raise HTTPException(status_code=404, detail="energy bill not found")

    updates = payload.model_dump(exclude_unset=True)
    field_confidence = dict(bill.field_confidence or {})
    for field_name, value in updates.items():
        setattr(bill, field_name, value)
        field_confidence[field_name] = 1.0  # a human-provided value is fully trusted
    bill.field_confidence = field_confidence  # full reassignment: JSONB mutation is not tracked in-place

    await db.commit()
    line_items = await _load_line_items(db, bill.id)
    return _bill_to_dict(bill, line_items)
```

**Step 4: Run test to verify it passes**
Run: `pytest tests/integration/test_energy_bills_patch_route.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add PATCH /energy-bills/{bill_id} manual correction route"`

---

### Task 32: `POST /energy-bills/{bill_id}/confirm` — happy path

**Files:**
- Modify: `backend/app/api/routes_bills.py`
- Test: `backend/tests/integration/test_energy_bills_confirm_route.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_energy_bills_confirm_route.py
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
    return sign_session_id(session_id), str(admin.id)


@pytest.mark.asyncio
async def test_confirm_energy_bill_succeeds_when_all_fields_meet_threshold(monkeypatch):
    from app import storage as storage_module
    storage_module._reset_file_storage_for_tests()
    cookie, admin_id = await _admin_cookie(monkeypatch)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        site = (await client.post("/sites", json={"name": f"Confirm Site {uuid.uuid4()}",
                                                    "area_m2": 1}, cookies={COOKIE_NAME: cookie})).json()
        ua = (await client.post("/utility-accounts", json={
            "site_id": site["id"], "utility_provider_name": "P", "account_number": str(uuid.uuid4())},
            cookies={COOKIE_NAME: cookie})).json()
        await client.post("/tariffs", json={
            "utility_account_id": ua["id"], "modality": "convencional",
            "effective_from": "2025-01-01"}, cookies={COOKIE_NAME: cookie})

        csv_content = (
            b"reference_month,issue_date,due_date,total_amount,total_consumption,unit,"
            b"declared_tariff_modality,line_description,line_category,line_quantity,line_unit,"
            b"line_unit_price,line_amount\n"
            b"2026-01-01,2026-01-10,,100,10,kWh,convencional,Consumo,energy,10,kWh,10,100\n"
        )
        imported = (await client.post(
            "/energy-bills/import", data={"utility_account_id": ua["id"]},
            files={"file": ("bill.csv", csv_content, "text/csv")}, cookies={COOKIE_NAME: cookie},
        )).json()
        assert imported["status"] == "imported"
        bill_id = imported["energy_bill_id"]

        resp = await client.post(f"/energy-bills/{bill_id}/confirm", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "audited"
    assert body["confirmed_by_user_id"] == admin_id
    assert body["confirmed_at"] is not None
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_energy_bills_confirm_route.py -q`
Expected: FAIL with `404 Not Found` (no confirm route yet).

**Step 3: Write minimal implementation**
```python
# backend/app/api/routes_bills.py (append)
from datetime import datetime, timezone


@router.post("/energy-bills/{bill_id}/confirm")
async def confirm_energy_bill(
    bill_id: uuid.UUID,
    session: dict = Depends(require_permission("bills.audit")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    bill = (await db.execute(
        select(EnergyBill).where(EnergyBill.id == bill_id, EnergyBill.organization_id == organization_id)
    )).scalar_one_or_none()
    if bill is None:
        raise HTTPException(status_code=404, detail="energy bill not found")
    if bill.status not in ("imported", "under_review"):
        raise HTTPException(status_code=409, detail=f"cannot confirm a bill in status {bill.status!r}")

    low_confidence = sorted(
        f for f, c in (bill.field_confidence or {}).items()
        if c < settings.bill_review_confidence_threshold
    )
    if low_confidence:
        raise HTTPException(
            status_code=409,
            detail=f"low confidence fields pending manual review: {', '.join(low_confidence)}",
        )

    bill.status = "audited"
    bill.confirmed_by_user_id = uuid.UUID(session["user_id"])
    bill.confirmed_at = datetime.now(timezone.utc)
    await db.commit()
    line_items = await _load_line_items(db, bill.id)
    return _bill_to_dict(bill, line_items)
```

**Step 4: Run test to verify it passes**
Run: `pytest tests/integration/test_energy_bills_confirm_route.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add POST /energy-bills/{bill_id}/confirm happy-path route"`

---

### Task 33: `POST /energy-bills/{bill_id}/confirm` rejects low-confidence fields not yet corrected (409)

**Files:**
- Modify: `backend/tests/integration/test_energy_bills_confirm_route.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_energy_bills_confirm_route.py (append)
@pytest.mark.asyncio
async def test_confirm_energy_bill_rejects_low_confidence_fields(monkeypatch):
    from app import storage as storage_module
    storage_module._reset_file_storage_for_tests()
    cookie, _ = await _admin_cookie(monkeypatch)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        site = (await client.post("/sites", json={"name": f"Confirm Site 2 {uuid.uuid4()}",
                                                    "area_m2": 1}, cookies={COOKIE_NAME: cookie})).json()
        ua = (await client.post("/utility-accounts", json={
            "site_id": site["id"], "utility_provider_name": "P", "account_number": str(uuid.uuid4())},
            cookies={COOKIE_NAME: cookie})).json()
        # No tariff registered: tariff_id confidence will be 0.0 -> blocks confirm.
        csv_content = (
            b"reference_month,issue_date,due_date,total_amount,total_consumption,unit,"
            b"declared_tariff_modality,line_description,line_category,line_quantity,line_unit,"
            b"line_unit_price,line_amount\n"
            b"2026-01-01,2026-01-10,,100,10,kWh,convencional,Consumo,energy,10,kWh,10,100\n"
        )
        imported = (await client.post(
            "/energy-bills/import", data={"utility_account_id": ua["id"]},
            files={"file": ("bill.csv", csv_content, "text/csv")}, cookies={COOKIE_NAME: cookie},
        )).json()
        assert imported["status"] == "under_review"
        bill_id = imported["energy_bill_id"]

        resp = await client.post(f"/energy-bills/{bill_id}/confirm", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 409
    assert "tariff_id" in resp.json()["detail"]
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_energy_bills_confirm_route.py::test_confirm_energy_bill_rejects_low_confidence_fields -q`
Expected: PASS already (Task 32's `low_confidence` check already covers this) — run now to
confirm green, then keep as the permanent regression test for M2-2's core acceptance criterion.

**Step 3-5:** No new implementation.
Run: `pytest tests/integration/test_energy_bills_confirm_route.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "test: confirm POST .../confirm rejects a bill with any field below the review threshold"`

---

### Task 34: `POST /energy-bills/{bill_id}/confirm` succeeds after manual correction raises confidence

**Files:**
- Modify: `backend/tests/integration/test_energy_bills_confirm_route.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_energy_bills_confirm_route.py (append)
@pytest.mark.asyncio
async def test_confirm_energy_bill_succeeds_after_manual_tariff_correction(monkeypatch):
    from app import storage as storage_module
    storage_module._reset_file_storage_for_tests()
    cookie, _ = await _admin_cookie(monkeypatch)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        site = (await client.post("/sites", json={"name": f"Confirm Site 3 {uuid.uuid4()}",
                                                    "area_m2": 1}, cookies={COOKIE_NAME: cookie})).json()
        ua = (await client.post("/utility-accounts", json={
            "site_id": site["id"], "utility_provider_name": "P", "account_number": str(uuid.uuid4())},
            cookies={COOKIE_NAME: cookie})).json()
        # No tariff registered yet at import time -> zero effective tariffs match -> tariff_id
        # confidence 0.0 (same starting state as Task 33's test).
        csv_content = (
            b"reference_month,issue_date,due_date,total_amount,total_consumption,unit,"
            b"declared_tariff_modality,line_description,line_category,line_quantity,line_unit,"
            b"line_unit_price,line_amount\n"
            b"2026-01-01,2026-01-10,,100,10,kWh,convencional,Consumo,energy,10,kWh,10,100\n"
        )
        imported = (await client.post(
            "/energy-bills/import", data={"utility_account_id": ua["id"]},
            files={"file": ("bill.csv", csv_content, "text/csv")}, cookies={COOKIE_NAME: cookie},
        )).json()
        assert imported["status"] == "under_review"
        bill_id = imported["energy_bill_id"]

        # Auditor registers the missing tariff after the fact, then manually attaches it to the
        # bill via PATCH -- a human-provided value is fully trusted (Task 31), raising
        # tariff_id's confidence to 1.0 regardless of what auto-resolution found at import time.
        tariff = (await client.post("/tariffs", json={
            "utility_account_id": ua["id"], "modality": "convencional",
            "effective_from": "2025-01-01"}, cookies={COOKIE_NAME: cookie})).json()
        await client.patch(f"/energy-bills/{bill_id}", json={"tariff_id": tariff["id"]},
                            cookies={COOKIE_NAME: cookie})
        resp = await client.post(f"/energy-bills/{bill_id}/confirm", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 200
    assert resp.json()["status"] == "audited"
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_energy_bills_confirm_route.py::test_confirm_energy_bill_succeeds_after_manual_tariff_correction -q`
Expected: PASS already (Task 31's `PATCH` already sets `field_confidence["tariff_id"] = 1.0` when
the field is touched, and Task 32's confirm check re-reads the bill's current `field_confidence`)
— run now to confirm green, then keep as the permanent regression test proving the PATCH→confirm
gate actually unblocks after a real correction, not just in theory.

**Step 3-5:** No new implementation.
Run: `pytest tests/integration/test_energy_bills_confirm_route.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "test: confirm manual PATCH correction unblocks POST .../confirm"`

---

### Task 35: `POST /energy-bills/{bill_id}/confirm` requires `bills.audit`, not just `bills.write` (RBAC)

**Files:**
- Modify: `backend/tests/integration/test_energy_bills_confirm_route.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_energy_bills_confirm_route.py (append)
from app.models.organization import Organization
from app.models.role import Role
from app.models.permission import Permission
from app.models.role_permission import RolePermission


@pytest.mark.asyncio
async def test_confirm_energy_bill_requires_bills_audit_not_just_bills_write(monkeypatch):
    from app import storage as storage_module
    storage_module._reset_file_storage_for_tests()
    cookie, _ = await _admin_cookie(monkeypatch)
    suffix = uuid.uuid4()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        site = (await client.post("/sites", json={"name": f"RBAC Confirm Site {suffix}",
                                                    "area_m2": 1}, cookies={COOKIE_NAME: cookie})).json()
        ua = (await client.post("/utility-accounts", json={
            "site_id": site["id"], "utility_provider_name": "P", "account_number": str(suffix)},
            cookies={COOKIE_NAME: cookie})).json()
        await client.post("/tariffs", json={
            "utility_account_id": ua["id"], "modality": "convencional",
            "effective_from": "2025-01-01"}, cookies={COOKIE_NAME: cookie})
        csv_content = (
            b"reference_month,issue_date,due_date,total_amount,total_consumption,unit,"
            b"declared_tariff_modality,line_description,line_category,line_quantity,line_unit,"
            b"line_unit_price,line_amount\n"
            b"2026-01-01,2026-01-10,,100,10,kWh,convencional,Consumo,energy,10,kWh,10,100\n"
        )
        imported = (await client.post(
            "/energy-bills/import", data={"utility_account_id": ua["id"]},
            files={"file": ("bill.csv", csv_content, "text/csv")}, cookies={COOKIE_NAME: cookie},
        )).json()
        bill_id = imported["energy_bill_id"]

    async with AsyncSessionLocal() as session:
        org = (await session.execute(select(Membership))).scalars().first()
        role_write_only = Role(organization_id=org.organization_id,
                                name=f"write_only_{suffix}", is_system_role=False)
        session.add(role_write_only)
        await session.flush()
        bills_write = (await session.execute(
            select(Permission).where(Permission.code == "bills.write"))).scalar_one()
        session.add(RolePermission(role_id=role_write_only.id, permission_id=bills_write.id))
        user_write_only = User(email=f"write-only-{suffix}@test.local")
        session.add(user_write_only)
        await session.flush()
        session.add(Membership(organization_id=org.organization_id, user_id=user_write_only.id,
                                role_id=role_write_only.id, status="active"))
        await session.commit()

    fake = FakeRedis()
    monkeypatch.setattr(dependencies, "get_redis", lambda: fake)
    store = SessionStore(fake)
    session_id_write_only = await store.create(
        {"user_id": str(user_write_only.id), "organization_id": str(org.organization_id)})
    cookie_write_only = sign_session_id(session_id_write_only)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(f"/energy-bills/{bill_id}/confirm",
                                  cookies={COOKIE_NAME: cookie_write_only})
    assert resp.status_code == 403
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_energy_bills_confirm_route.py::test_confirm_energy_bill_requires_bills_audit_not_just_bills_write -q`
Expected: PASS already (Task 32's route already depends on `require_permission("bills.audit")`,
distinct from `bills.write`) — run now to confirm green, then keep as the permanent RBAC
regression proof for this phase's core differentiator permission.

**Step 3-5:** No new implementation.
Run: `pytest tests/integration/test_energy_bills_confirm_route.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "test: confirm bills.audit (not bills.write alone) is required to confirm a bill"`

---

# Part F — M2-3: Comparison / inconsistency detection (tela 11, part 1)

### Task 36: `compare_bill` — tariff mismatch detection (pure unit test, no DB)

**Files:**
- Create: `backend/app/billing/comparison.py`
- Test: `backend/tests/test_bill_comparison.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_bill_comparison.py
from dataclasses import dataclass
from datetime import date
from decimal import Decimal


@dataclass
class _FakeBill:
    issue_date: date
    declared_tariff_modality: str | None
    reference_month: date = date(2026, 1, 1)
    id: str = "bill-1"
    total_amount: Decimal = Decimal("100.00")
    total_consumption: Decimal = Decimal("10.000")


@dataclass
class _FakeTariff:
    modality: str


@dataclass
class _FakeLineItem:
    category: str
    quantity: Decimal


def test_tariff_mismatch_is_reported_when_declared_modality_differs_from_effective_tariff():
    from app.billing.comparison import compare_bill
    bill = _FakeBill(issue_date=date(2026, 1, 10), declared_tariff_modality="branca")
    effective_tariff = _FakeTariff(modality="convencional")

    result = compare_bill(bill, line_items=[], effective_tariff=effective_tariff,
                           authorized_demand_kw=None, previous_bills=[])

    rules = {inc.rule for inc in result.inconsistencies}
    assert "tariff_mismatch" in rules
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/test_bill_comparison.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.billing.comparison'`

**Step 3: Write minimal implementation**
```python
# backend/app/billing/comparison.py
from dataclasses import dataclass, field


@dataclass
class Inconsistency:
    rule: str
    message: str


@dataclass
class PreviousBillSummary:
    id: str
    reference_month: str
    total_amount: str
    total_consumption: str


@dataclass
class ComparisonResult:
    inconsistencies: list[Inconsistency] = field(default_factory=list)
    previous_bills: list[PreviousBillSummary] = field(default_factory=list)


def compare_bill(bill, line_items, effective_tariff, authorized_demand_kw, previous_bills) -> ComparisonResult:
    inconsistencies: list[Inconsistency] = []

    if effective_tariff is None:
        inconsistencies.append(Inconsistency(
            rule="no_effective_tariff",
            message=(
                f"Nenhuma tarifa vigente cadastrada para a conta na data de emissão "
                f"({bill.issue_date.isoformat()})."
            ),
        ))
    elif (bill.declared_tariff_modality is not None
          and bill.declared_tariff_modality != effective_tariff.modality):
        inconsistencies.append(Inconsistency(
            rule="tariff_mismatch",
            message=(
                f"Tarifa aplicada na fatura ({bill.declared_tariff_modality!r}) diverge da "
                f"tarifa cadastrada vigente na data de emissão ({effective_tariff.modality!r})."
            ),
        ))

    previous_summaries = [
        PreviousBillSummary(
            id=str(prev.id), reference_month=prev.reference_month.isoformat(),
            total_amount=str(prev.total_amount), total_consumption=str(prev.total_consumption),
        )
        for prev in previous_bills
    ]
    return ComparisonResult(inconsistencies=inconsistencies, previous_bills=previous_summaries)
```

**Step 4: Run test to verify it passes**
Run: `pytest tests/test_bill_comparison.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add compare_bill with tariff-mismatch detection"`

---

### Task 37: `compare_bill` — no effective tariff registered at all

**Files:**
- Modify: `backend/tests/test_bill_comparison.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_bill_comparison.py (append)
def test_no_effective_tariff_is_reported_as_its_own_rule():
    from app.billing.comparison import compare_bill
    from datetime import date
    bill = _FakeBill(issue_date=date(2026, 1, 10), declared_tariff_modality="convencional")

    result = compare_bill(bill, line_items=[], effective_tariff=None,
                           authorized_demand_kw=None, previous_bills=[])

    rules = {inc.rule for inc in result.inconsistencies}
    assert rules == {"no_effective_tariff"}
    assert "tariff_mismatch" not in rules
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/test_bill_comparison.py::test_no_effective_tariff_is_reported_as_its_own_rule -q`
Expected: PASS already (Task 36's `effective_tariff is None` branch already handles this) — run
now to confirm green, then keep as the permanent regression test for this named rule.

**Step 3-5:** No new implementation.
Run: `pytest tests/test_bill_comparison.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "test: confirm no_effective_tariff is reported as its own distinct rule"`

---

### Task 38: `compare_bill` — demand exceeded without a penalty line item

**Files:**
- Modify: `backend/app/billing/comparison.py`
- Modify: `backend/tests/test_bill_comparison.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_bill_comparison.py (append)
from decimal import Decimal


def test_demand_exceeded_without_penalty_is_reported():
    from app.billing.comparison import compare_bill
    from datetime import date
    bill = _FakeBill(issue_date=date(2026, 1, 10), declared_tariff_modality="convencional")
    effective_tariff = _FakeTariff(modality="convencional")
    line_items = [_FakeLineItem(category="demand", quantity=Decimal("80.000"))]

    result = compare_bill(bill, line_items=line_items, effective_tariff=effective_tariff,
                           authorized_demand_kw=Decimal("50.000"), previous_bills=[])

    rules = {inc.rule for inc in result.inconsistencies}
    assert "demand_exceeded_without_penalty" in rules


def test_demand_within_limit_is_not_reported():
    from app.billing.comparison import compare_bill
    from datetime import date
    bill = _FakeBill(issue_date=date(2026, 1, 10), declared_tariff_modality="convencional")
    effective_tariff = _FakeTariff(modality="convencional")
    line_items = [_FakeLineItem(category="demand", quantity=Decimal("40.000"))]

    result = compare_bill(bill, line_items=line_items, effective_tariff=effective_tariff,
                           authorized_demand_kw=Decimal("50.000"), previous_bills=[])

    assert result.inconsistencies == []


def test_demand_exceeded_with_penalty_line_item_is_not_reported():
    from app.billing.comparison import compare_bill
    from datetime import date
    bill = _FakeBill(issue_date=date(2026, 1, 10), declared_tariff_modality="convencional")
    effective_tariff = _FakeTariff(modality="convencional")
    line_items = [
        _FakeLineItem(category="demand", quantity=Decimal("80.000")),
        _FakeLineItem(category="penalty", quantity=Decimal("1")),
    ]

    result = compare_bill(bill, line_items=line_items, effective_tariff=effective_tariff,
                           authorized_demand_kw=Decimal("50.000"), previous_bills=[])

    assert result.inconsistencies == []


def test_demand_check_is_skipped_when_site_has_no_authorized_demand_registered():
    from app.billing.comparison import compare_bill
    from datetime import date
    bill = _FakeBill(issue_date=date(2026, 1, 10), declared_tariff_modality="convencional")
    effective_tariff = _FakeTariff(modality="convencional")
    line_items = [_FakeLineItem(category="demand", quantity=Decimal("999.000"))]

    result = compare_bill(bill, line_items=line_items, effective_tariff=effective_tariff,
                           authorized_demand_kw=None, previous_bills=[])

    assert result.inconsistencies == []
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/test_bill_comparison.py -q`
Expected: FAIL — Task 36's `compare_bill` doesn't inspect `line_items`/`authorized_demand_kw` yet.

**Step 3: Write minimal implementation**
```python
# backend/app/billing/comparison.py (modify compare_bill's body, add before the `return`)
    if authorized_demand_kw is not None:
        demand_items = [li for li in line_items if li.category == "demand"]
        has_penalty = any(li.category == "penalty" for li in line_items)
        for demand_item in demand_items:
            if demand_item.quantity > authorized_demand_kw and not has_penalty:
                inconsistencies.append(Inconsistency(
                    rule="demand_exceeded_without_penalty",
                    message=(
                        f"Demanda registrada ({demand_item.quantity} kW) excede a demanda "
                        f"contratada ({authorized_demand_kw} kW) sem nenhuma linha de multa "
                        "(penalty) cobrada."
                    ),
                ))
```

**Step 4: Run test to verify it passes**
Run: `pytest tests/test_bill_comparison.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add demand_exceeded_without_penalty detection to compare_bill"`

---

### Task 39: `compare_bill` — previous bills list included for same `utility_account`

**Files:**
- Modify: `backend/tests/test_bill_comparison.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_bill_comparison.py (append)
def test_previous_bills_are_included_as_plain_comparison_data():
    from app.billing.comparison import compare_bill
    from datetime import date
    bill = _FakeBill(issue_date=date(2026, 2, 10), declared_tariff_modality="convencional",
                      reference_month=date(2026, 2, 1))
    effective_tariff = _FakeTariff(modality="convencional")
    previous = _FakeBill(issue_date=date(2026, 1, 10), declared_tariff_modality="convencional",
                          reference_month=date(2026, 1, 1), id="bill-0",
                          total_amount=Decimal("90.00"), total_consumption=Decimal("9.000"))

    result = compare_bill(bill, line_items=[], effective_tariff=effective_tariff,
                           authorized_demand_kw=None, previous_bills=[previous])

    assert len(result.previous_bills) == 1
    assert result.previous_bills[0].id == "bill-0"
    assert result.previous_bills[0].total_amount == "90.00"
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/test_bill_comparison.py::test_previous_bills_are_included_as_plain_comparison_data -q`
Expected: PASS already (Task 36's `previous_summaries` list comprehension already handles this) —
run now to confirm green, then keep as the permanent regression test for tela 11's side-by-side
comparison data.

**Step 3-5:** No new implementation.
Run: `pytest tests/test_bill_comparison.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "test: confirm compare_bill returns previous bills as plain comparison data"`

---

### Task 40: `GET /energy-bills/{bill_id}/comparison` route

**Files:**
- Modify: `backend/app/api/routes_bills.py`
- Test: `backend/tests/integration/test_energy_bills_comparison_route.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_energy_bills_comparison_route.py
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
async def test_comparison_route_flags_tariff_mismatch_and_lists_previous_bill(monkeypatch):
    from app import storage as storage_module
    storage_module._reset_file_storage_for_tests()
    cookie = await _admin_cookie(monkeypatch)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        site = (await client.post("/sites", json={"name": f"Cmp Site {uuid.uuid4()}",
                                                    "area_m2": 1, "authorized_demand_kw": 50},
                                   cookies={COOKIE_NAME: cookie})).json()
        ua = (await client.post("/utility-accounts", json={
            "site_id": site["id"], "utility_provider_name": "P", "account_number": str(uuid.uuid4())},
            cookies={COOKIE_NAME: cookie})).json()
        await client.post("/tariffs", json={
            "utility_account_id": ua["id"], "modality": "convencional",
            "effective_from": "2025-01-01"}, cookies={COOKIE_NAME: cookie})

        first_csv = (
            b"reference_month,issue_date,due_date,total_amount,total_consumption,unit,"
            b"declared_tariff_modality,line_description,line_category,line_quantity,line_unit,"
            b"line_unit_price,line_amount\n"
            b"2026-01-01,2026-01-10,,90,9,kWh,convencional,Consumo,energy,9,kWh,10,90\n"
        )
        await client.post(
            "/energy-bills/import", data={"utility_account_id": ua["id"]},
            files={"file": ("bill1.csv", first_csv, "text/csv")}, cookies={COOKIE_NAME: cookie},
        )

        second_csv = (
            b"reference_month,issue_date,due_date,total_amount,total_consumption,unit,"
            b"declared_tariff_modality,line_description,line_category,line_quantity,line_unit,"
            b"line_unit_price,line_amount\n"
            b"2026-02-01,2026-02-10,,100,10,kWh,branca,Consumo,energy,10,kWh,10,100\n"
        )
        second = (await client.post(
            "/energy-bills/import", data={"utility_account_id": ua["id"]},
            files={"file": ("bill2.csv", second_csv, "text/csv")}, cookies={COOKIE_NAME: cookie},
        )).json()

        resp = await client.get(f"/energy-bills/{second['energy_bill_id']}/comparison",
                                 cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 200
    body = resp.json()
    rules = {inc["rule"] for inc in body["inconsistencies"]}
    assert "tariff_mismatch" in rules
    assert len(body["previous_bills"]) == 1
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_energy_bills_comparison_route.py -q`
Expected: FAIL with `404 Not Found` (route doesn't exist yet).

**Step 3: Write minimal implementation**
```python
# backend/app/api/routes_bills.py (append)
from app.billing.comparison import compare_bill
from app.models.site import Site
from app.models.utility_account import UtilityAccount as UtilityAccountForComparison


@router.get("/energy-bills/{bill_id}/comparison")
async def get_energy_bill_comparison(
    bill_id: uuid.UUID,
    session: dict = Depends(require_permission("bills.read")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    bill = (await db.execute(
        select(EnergyBill).where(EnergyBill.id == bill_id, EnergyBill.organization_id == organization_id)
    )).scalar_one_or_none()
    if bill is None:
        raise HTTPException(status_code=404, detail="energy bill not found")

    line_items = await _load_line_items(db, bill.id)

    effective_tariff = None
    if bill.tariff_id is not None:
        effective_tariff = (await db.execute(
            select(Tariff).where(Tariff.id == bill.tariff_id)
        )).scalar_one_or_none()

    utility_account = (await db.execute(
        select(UtilityAccountForComparison).where(UtilityAccountForComparison.id == bill.utility_account_id)
    )).scalar_one_or_none()
    authorized_demand_kw = None
    if utility_account is not None:
        site = (await db.execute(
            select(Site).where(Site.id == utility_account.site_id)
        )).scalar_one_or_none()
        if site is not None:
            authorized_demand_kw = site.authorized_demand_kw

    previous_bills = (await db.execute(
        select(EnergyBill).where(
            EnergyBill.utility_account_id == bill.utility_account_id,
            EnergyBill.id != bill.id,
            EnergyBill.reference_month < bill.reference_month,
        ).order_by(EnergyBill.reference_month.desc()).limit(12)
    )).scalars().all()

    result = compare_bill(bill, line_items, effective_tariff, authorized_demand_kw, previous_bills)
    return {
        "bill_id": str(bill.id),
        "inconsistencies": [{"rule": i.rule, "message": i.message} for i in result.inconsistencies],
        "previous_bills": [
            {"id": p.id, "reference_month": p.reference_month, "total_amount": p.total_amount,
             "total_consumption": p.total_consumption}
            for p in result.previous_bills
        ],
    }
```

**Step 4: Run test to verify it passes**
Run: `pytest tests/integration/test_energy_bills_comparison_route.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add GET /energy-bills/{bill_id}/comparison route"`

---

### Task 41: Cross-org isolation test — `GET /energy-bills/{id}/comparison` → 404

**Files:**
- Modify: `backend/tests/integration/test_energy_bills_comparison_route.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_energy_bills_comparison_route.py (append)
@pytest.mark.asyncio
async def test_comparison_route_returns_404_for_unknown_bill_id(monkeypatch):
    cookie = await _admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get(f"/energy-bills/{uuid.uuid4()}/comparison",
                                 cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 404
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_energy_bills_comparison_route.py::test_comparison_route_returns_404_for_unknown_bill_id -q`
Expected: PASS already (Task 40's org-scoped bill lookup already 404s for an unknown/other-org
id — the same RLS + explicit `organization_id` filter every other detail route in this plan
uses) — run now to confirm green, then keep as the permanent isolation proof for this route.

**Step 3-5:** No new implementation.
Run: `pytest tests/integration/test_energy_bills_comparison_route.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "test: add isolation test for GET /energy-bills/{id}/comparison"`

---

# Part G — M2-4: Audit history (tela 11, part 2)

### Task 42: Confirm `energy_bills` writes are already captured in `audit_logs` for free

**Files:**
- Test: `backend/tests/integration/test_energy_bills_audit_interceptor.py`

Mirrors Fase 3's Task 2 claim but goes one step further: not just "the model shape is compatible
with the interceptor", but "an actual insert/update on `energy_bills` actually produces
`audit_logs` rows" — M2-4's whole acceptance criterion depends on that being literally true, not
just assumed from the global registration.

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_energy_bills_audit_interceptor.py
import uuid
import pytest
from sqlalchemy import select
from app.db import AsyncSessionLocal
from app.models.audit_log import AuditLog
from app.models.organization import Organization
from app.models.site import Site
from app.models.utility_account import UtilityAccount
from app.models.data_source import DataSource
from app.models.ingestion_batch import IngestionBatch
from app.models.file import File
from app.models.energy_bill import EnergyBill


@pytest.mark.asyncio
async def test_insert_and_update_on_energy_bills_are_captured_in_audit_logs():
    suffix = uuid.uuid4()
    async with AsyncSessionLocal() as session:
        org = Organization(name=f"Audit Bill Org {suffix}")
        session.add(org)
        await session.flush()
        site = Site(organization_id=org.id, name="Site", area_m2=1)
        session.add(site)
        await session.flush()
        ua = UtilityAccount(organization_id=org.id, site_id=site.id,
                             utility_provider_name="P", account_number=str(suffix))
        session.add(ua)
        await session.flush()
        ds = DataSource(organization_id=org.id, type="spreadsheet", name="up")
        session.add(ds)
        await session.flush()
        batch = IngestionBatch(organization_id=org.id, data_source_id=ds.id, status="succeeded")
        session.add(batch)
        await session.flush()
        source_file = File(organization_id=org.id, bucket_key="k", original_filename="f.csv",
                            mime_type="text/csv", size_bytes=1, purpose="bill_source")
        session.add(source_file)
        await session.flush()

        bill = EnergyBill(
            organization_id=org.id, utility_account_id=ua.id, ingestion_batch_id=batch.id,
            reference_month="2026-01-01", issue_date="2026-01-10",
            total_amount="100.00", total_consumption="10.000", source_file_id=source_file.id,
        )
        session.add(bill)
        await session.commit()
        bill_id = bill.id

        bill.status = "audited"
        await session.commit()

    async with AsyncSessionLocal() as session:
        rows = (await session.execute(
            select(AuditLog).where(AuditLog.entity_type == "energy_bills",
                                    AuditLog.entity_id == bill_id)
            .order_by(AuditLog.created_at.asc())
        )).scalars().all()
    assert len(rows) == 2
    assert rows[0].action == "create"
    assert rows[1].action == "update"
    assert rows[1].before.get("status") == "imported"
```

**Step 2: Run test to verify it fails**
Run: `cd backend && pytest tests/integration/test_energy_bills_audit_interceptor.py -q`
Expected: PASS already — the audit interceptor is registered globally on `AppSessionLocal`
(`backend/app/db.py`), and every write through any session factory flows through
`before_flush`/`after_flush` with zero per-model opt-in. Note this test uses the plain
`AsyncSessionLocal` (not `AppSessionLocal`/RLS-scoped) deliberately, the same way Fase 3's model
tests did, to isolate "does the interceptor fire" from "does RLS apply" as two separate claims.
Run now to confirm green, then keep as the permanent proof M2-4 depends on.

**Step 3-5:** No new implementation.
Run: `pytest tests/integration/test_energy_bills_audit_interceptor.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "test: confirm energy_bills writes are captured in audit_logs for free"`

---

### Task 43: `GET /energy-bills/{bill_id}/audit-history` route

**Files:**
- Modify: `backend/app/api/routes_bills.py`
- Test: `backend/tests/integration/test_energy_bills_audit_history_route.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_energy_bills_audit_history_route.py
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
    return sign_session_id(session_id), str(admin.id)


@pytest.mark.asyncio
async def test_audit_history_lists_create_patch_and_confirm_events(monkeypatch):
    from app import storage as storage_module
    storage_module._reset_file_storage_for_tests()
    cookie, admin_id = await _admin_cookie(monkeypatch)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        site = (await client.post("/sites", json={"name": f"Audit Site {uuid.uuid4()}",
                                                    "area_m2": 1}, cookies={COOKIE_NAME: cookie})).json()
        ua = (await client.post("/utility-accounts", json={
            "site_id": site["id"], "utility_provider_name": "P", "account_number": str(uuid.uuid4())},
            cookies={COOKIE_NAME: cookie})).json()
        await client.post("/tariffs", json={
            "utility_account_id": ua["id"], "modality": "convencional",
            "effective_from": "2025-01-01"}, cookies={COOKIE_NAME: cookie})

        csv_content = (
            b"reference_month,issue_date,due_date,total_amount,total_consumption,unit,"
            b"declared_tariff_modality,line_description,line_category,line_quantity,line_unit,"
            b"line_unit_price,line_amount\n"
            b"2026-01-01,2026-01-10,,100,10,kWh,convencional,Consumo,energy,10,kWh,10,100\n"
        )
        imported = (await client.post(
            "/energy-bills/import", data={"utility_account_id": ua["id"]},
            files={"file": ("bill.csv", csv_content, "text/csv")}, cookies={COOKIE_NAME: cookie},
        )).json()
        bill_id = imported["energy_bill_id"]

        await client.patch(f"/energy-bills/{bill_id}", json={"total_amount": 105.0},
                            cookies={COOKIE_NAME: cookie})
        await client.post(f"/energy-bills/{bill_id}/confirm", cookies={COOKIE_NAME: cookie})

        resp = await client.get(f"/energy-bills/{bill_id}/audit-history",
                                 cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 200
    entries = resp.json()
    actions = [e["action"] for e in entries]
    assert actions.count("create") == 1
    assert actions.count("update") == 2  # the PATCH correction + the confirm transition
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_energy_bills_audit_history_route.py -q`
Expected: FAIL with `404 Not Found` (route doesn't exist yet).

**Step 3: Write minimal implementation**
```python
# backend/app/api/routes_bills.py (append)
from app.models.audit_log import AuditLog


@router.get("/energy-bills/{bill_id}/audit-history")
async def get_energy_bill_audit_history(
    bill_id: uuid.UUID,
    session: dict = Depends(require_permission("bills.read")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    bill = (await db.execute(
        select(EnergyBill).where(EnergyBill.id == bill_id, EnergyBill.organization_id == organization_id)
    )).scalar_one_or_none()
    if bill is None:
        raise HTTPException(status_code=404, detail="energy bill not found")

    rows = (await db.execute(
        select(AuditLog).where(AuditLog.entity_type == "energy_bills", AuditLog.entity_id == bill_id)
        .order_by(AuditLog.created_at.asc())
    )).scalars().all()
    return [
        {"id": str(r.id), "action": r.action, "user_id": str(r.user_id) if r.user_id else None,
         "before": r.before, "after": r.after, "created_at": r.created_at.isoformat()}
        for r in rows
    ]
```

**Step 4: Run test to verify it passes**
Run: `pytest tests/integration/test_energy_bills_audit_history_route.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add GET /energy-bills/{bill_id}/audit-history route"`

---

### Task 44: Cross-org isolation test — `GET /energy-bills/{id}/audit-history` → 404

**Files:**
- Modify: `backend/tests/integration/test_energy_bills_audit_history_route.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_energy_bills_audit_history_route.py (append)
@pytest.mark.asyncio
async def test_audit_history_returns_404_for_unknown_bill_id(monkeypatch):
    cookie, _ = await _admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get(f"/energy-bills/{uuid.uuid4()}/audit-history",
                                 cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 404
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_energy_bills_audit_history_route.py::test_audit_history_returns_404_for_unknown_bill_id -q`
Expected: PASS already (Task 43's org-scoped bill lookup 404s before the `audit_logs` query ever
runs; `audit_logs`' own pre-existing RLS SELECT policy from migration `0010` provides a second,
redundant layer of defense) — run now to confirm green, then keep as the permanent isolation proof
for this route.

**Step 3-5:** No new implementation.
Run: `pytest tests/integration/test_energy_bills_audit_history_route.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "test: add isolation test for GET /energy-bills/{id}/audit-history"`

---

# Part H — Frontend (telas 9-11)

### Task 45: `frontend/lib/bills.ts` API functions

**Files:**
- Create: `frontend/lib/bills.ts`
- Test: `frontend/lib/bills.test.ts`

**Step 1: Write the failing test**
```typescript
// frontend/lib/bills.test.ts
import { describe, it, expect, vi, afterEach } from "vitest";
import * as api from "./api";
import { importBill, listBills, getBill, updateBill, confirmBill, getBillComparison,
         getBillAuditHistory } from "./bills";

afterEach(() => vi.restoreAllMocks());

describe("bills API client", () => {
  it("listBills appends a status query param only when provided", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue([]);
    await listBills();
    expect(spy).toHaveBeenCalledWith("/energy-bills");
    await listBills("audited");
    expect(spy).toHaveBeenCalledWith("/energy-bills?status=audited");
  });

  it("getBill fetches a single bill by id", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ id: "b1" });
    await getBill("b1");
    expect(spy).toHaveBeenCalledWith("/energy-bills/b1");
  });

  it("importBill posts multipart form data with utility_account_id and file", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ id: "batch1", status: "imported" });
    const file = new File(["x"], "bill.csv", { type: "text/csv" });
    await importBill("ua1", file);
    expect(spy).toHaveBeenCalledWith("/energy-bills/import", expect.objectContaining({
      method: "POST",
    }));
    const body = spy.mock.calls[0][1]?.body as FormData;
    expect(body.get("utility_account_id")).toBe("ua1");
    expect(body.get("file")).toBe(file);
  });

  it("updateBill PATCHes the given fields", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ id: "b1" });
    await updateBill("b1", { total_amount: "150.00" });
    expect(spy).toHaveBeenCalledWith("/energy-bills/b1", {
      method: "PATCH", json: { total_amount: "150.00" },
    });
  });

  it("confirmBill POSTs to the confirm sub-route", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ id: "b1", status: "audited" });
    await confirmBill("b1");
    expect(spy).toHaveBeenCalledWith("/energy-bills/b1/confirm", { method: "POST" });
  });

  it("getBillComparison and getBillAuditHistory fetch their sub-routes", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({});
    await getBillComparison("b1");
    expect(spy).toHaveBeenCalledWith("/energy-bills/b1/comparison");
    await getBillAuditHistory("b1");
    expect(spy).toHaveBeenCalledWith("/energy-bills/b1/audit-history");
  });
});
```

**Step 2: Run test to verify it fails**
Run: `cd frontend && npm test -- lib/bills.test.ts`
Expected: FAIL with a module-not-found error for `./bills`.

**Step 3: Write minimal implementation**
```typescript
// frontend/lib/bills.ts
import { apiFetch } from "./api";

export interface BillLineItem {
  id: string;
  description: string;
  category: string;
  quantity: string;
  unit: string | null;
  unit_price: string;
  amount: string;
}

export interface EnergyBill {
  id: string;
  organization_id: string;
  utility_account_id: string;
  ingestion_batch_id: string;
  reference_month: string;
  issue_date: string;
  due_date: string | null;
  total_amount: string;
  total_consumption: string;
  unit: string;
  declared_tariff_modality: string | null;
  tariff_id: string | null;
  status: string;
  source_file_id: string;
  field_confidence: Record<string, number>;
  confirmed_by_user_id: string | null;
  confirmed_at: string | null;
  line_items: BillLineItem[];
}

export interface ImportBillResult {
  id: string;
  status: string;
  energy_bill_id: string | null;
  error_summary?: string | null;
  bill?: EnergyBill;
}

export interface BillComparisonInconsistency {
  rule: string;
  message: string;
}

export interface BillComparisonPreviousBill {
  id: string;
  reference_month: string;
  total_amount: string;
  total_consumption: string;
}

export interface BillComparison {
  bill_id: string;
  inconsistencies: BillComparisonInconsistency[];
  previous_bills: BillComparisonPreviousBill[];
}

export interface AuditHistoryEntry {
  id: string;
  action: string;
  user_id: string | null;
  before: unknown;
  after: unknown;
  created_at: string;
}

export function listBills(status?: string): Promise<EnergyBill[]> {
  return apiFetch<EnergyBill[]>(status ? `/energy-bills?status=${status}` : "/energy-bills");
}

export function getBill(billId: string): Promise<EnergyBill> {
  return apiFetch<EnergyBill>(`/energy-bills/${billId}`);
}

export function importBill(utilityAccountId: string, file: File): Promise<ImportBillResult> {
  const formData = new FormData();
  formData.append("utility_account_id", utilityAccountId);
  formData.append("file", file);
  return apiFetch<ImportBillResult>("/energy-bills/import", { method: "POST", body: formData });
}

export function updateBill(billId: string, patch: Record<string, unknown>): Promise<EnergyBill> {
  return apiFetch<EnergyBill>(`/energy-bills/${billId}`, { method: "PATCH", json: patch });
}

export function confirmBill(billId: string): Promise<EnergyBill> {
  return apiFetch<EnergyBill>(`/energy-bills/${billId}/confirm`, { method: "POST" });
}

export function getBillComparison(billId: string): Promise<BillComparison> {
  return apiFetch<BillComparison>(`/energy-bills/${billId}/comparison`);
}

export function getBillAuditHistory(billId: string): Promise<AuditHistoryEntry[]> {
  return apiFetch<AuditHistoryEntry[]>(`/energy-bills/${billId}/audit-history`);
}
```

**Step 4: Run test to verify it passes**
Run: `npm test -- lib/bills.test.ts`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add frontend/lib/bills.ts API client functions"`

---

### Task 46: Tela 9 — `ImportBillForm` component

**Files:**
- Create: `frontend/components/ImportBillForm.tsx`
- Test: `frontend/components/ImportBillForm.test.tsx`

**Step 1: Write the failing test**
```typescript
// frontend/components/ImportBillForm.test.tsx
import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import * as billsApi from "../lib/bills";
import * as metersApi from "../lib/meters";
import { ImportBillForm } from "./ImportBillForm";

afterEach(() => vi.restoreAllMocks());

describe("ImportBillForm", () => {
  it("submits the chosen utility account and file to importBill", async () => {
    vi.spyOn(metersApi, "listUtilityAccounts").mockResolvedValue([
      { id: "ua1", organization_id: "o1", site_id: "s1", utility_provider_name: "Prov",
        account_number: "A1", commodity: "electricity", status: "active" },
    ]);
    const importSpy = vi.spyOn(billsApi, "importBill").mockResolvedValue({
      id: "batch1", status: "imported", energy_bill_id: "bill1",
    });

    render(<ImportBillForm />);
    await screen.findByText("Prov — A1");
    fireEvent.change(screen.getByLabelText("Conta de concessionária"), { target: { value: "ua1" } });

    const file = new File(["x"], "bill.csv", { type: "text/csv" });
    const input = screen.getByLabelText("Arquivo da fatura") as HTMLInputElement;
    fireEvent.change(input, { target: { files: [file] } });
    fireEvent.click(screen.getByRole("button", { name: "Importar fatura" }));

    await waitFor(() => expect(importSpy).toHaveBeenCalledWith("ua1", file));
    expect(await screen.findByText(/status: imported/)).toBeInTheDocument();
  });
});
```

**Step 2: Run test to verify it fails**
Run: `cd frontend && npm test -- components/ImportBillForm.test.tsx`
Expected: FAIL with a module-not-found error for `./ImportBillForm`.

**Step 3: Write minimal implementation**
```tsx
// frontend/components/ImportBillForm.tsx
"use client";
import { useEffect, useState } from "react";
import { importBill, ImportBillResult } from "../lib/bills";
import { listUtilityAccounts, UtilityAccount } from "../lib/meters";

export function ImportBillForm() {
  const [utilityAccounts, setUtilityAccounts] = useState<UtilityAccount[]>([]);
  const [utilityAccountId, setUtilityAccountId] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [result, setResult] = useState<ImportBillResult | null>(null);

  useEffect(() => {
    listUtilityAccounts().then(setUtilityAccounts);
  }, []);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!file || !utilityAccountId) return;
    const batch = await importBill(utilityAccountId, file);
    setResult(batch);
  }

  return (
    <form onSubmit={handleSubmit}>
      <label htmlFor="bill-utility-account">Conta de concessionária</label>
      <select id="bill-utility-account" aria-label="Conta de concessionária" value={utilityAccountId}
              onChange={(e) => setUtilityAccountId(e.target.value)}>
        <option value="">Selecione...</option>
        {utilityAccounts.map((ua) => (
          <option key={ua.id} value={ua.id}>{ua.utility_provider_name} — {ua.account_number}</option>
        ))}
      </select>

      <label htmlFor="bill-file">Arquivo da fatura</label>
      <input id="bill-file" aria-label="Arquivo da fatura" type="file" accept=".csv"
             onChange={(e) => setFile(e.target.files?.[0] ?? null)} />

      <button type="submit">Importar fatura</button>

      {result && (
        <p>
          {result.status === "failed"
            ? "Importação falhou: nenhuma fatura pôde ser extraída do arquivo."
            : `Importação concluída (status: ${result.status}).`}
        </p>
      )}
    </form>
  );
}
```

**Step 4: Run test to verify it passes**
Run: `npm test -- components/ImportBillForm.test.tsx`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add ImportBillForm component (tela 9)"`

---

### Task 47: Tela 9 — `/bills/import` page

**Files:**
- Create: `frontend/app/bills/import/page.tsx`
- Test: `frontend/app/bills/import/page.test.tsx`

**Step 1: Write the failing test**
```tsx
// frontend/app/bills/import/page.test.tsx
import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen } from "@testing-library/react";
import * as metersApi from "../../../lib/meters";
import ImportBillPage from "./page";

afterEach(() => vi.restoreAllMocks());

describe("ImportBillPage", () => {
  it("renders the heading and the import form", async () => {
    vi.spyOn(metersApi, "listUtilityAccounts").mockResolvedValue([]);
    render(<ImportBillPage />);
    expect(screen.getByText("Importação de faturas")).toBeInTheDocument();
    expect(await screen.findByLabelText("Arquivo da fatura")).toBeInTheDocument();
  });
});
```

**Step 2: Run test to verify it fails**
Run: `cd frontend && npm test -- app/bills/import/page.test.tsx`
Expected: FAIL with a module-not-found error for `./page`.

**Step 3: Write minimal implementation**
```tsx
// frontend/app/bills/import/page.tsx
import { ImportBillForm } from "../../../components/ImportBillForm";

export default function ImportBillPage() {
  return (
    <main>
      <h1>Importação de faturas</h1>
      <ImportBillForm />
    </main>
  );
}
```

**Step 4: Run test to verify it passes**
Run: `npm test -- app/bills/import/page.test.tsx`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add /bills/import page (tela 9)"`

---

### Task 48: Tela 10 — `BillReviewForm` component (confidence indicators, correction, confirm)

**Files:**
- Create: `frontend/components/BillReviewForm.tsx`
- Test: `frontend/components/BillReviewForm.test.tsx`

**Step 1: Write the failing test**
```tsx
// frontend/components/BillReviewForm.test.tsx
import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import * as billsApi from "../lib/bills";
import { BillReviewForm } from "./BillReviewForm";

afterEach(() => vi.restoreAllMocks());

const baseBill = {
  id: "b1", organization_id: "o1", utility_account_id: "ua1", ingestion_batch_id: "batch1",
  reference_month: "2026-01-01", issue_date: "2026-01-10", due_date: null,
  total_amount: "100.00", total_consumption: "10.000", unit: "kWh",
  declared_tariff_modality: "convencional", tariff_id: null, status: "under_review",
  source_file_id: "f1", field_confidence: { total_amount: 0.6, tariff_id: 0.0 },
  confirmed_by_user_id: null, confirmed_at: null, line_items: [],
};

describe("BillReviewForm", () => {
  it("shows the confidence for each field and saves a correction", async () => {
    vi.spyOn(billsApi, "getBill").mockResolvedValue(baseBill);
    const updateSpy = vi.spyOn(billsApi, "updateBill").mockResolvedValue({
      ...baseBill, total_amount: "150.00", field_confidence: { total_amount: 1.0, tariff_id: 0.0 },
    });

    render(<BillReviewForm billId="b1" />);
    expect(await screen.findByText(/confiança: 0.6/)).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("Valor total"), { target: { value: "150.00" } });
    fireEvent.click(screen.getByRole("button", { name: "Salvar correção" }));

    await waitFor(() => expect(updateSpy).toHaveBeenCalledWith("b1", { total_amount: "150.00" }));
    expect(await screen.findByText(/confiança: 1/)).toBeInTheDocument();
  });

  it("shows the server error when confirm is rejected for low-confidence fields", async () => {
    vi.spyOn(billsApi, "getBill").mockResolvedValue(baseBill);
    vi.spyOn(billsApi, "confirmBill").mockRejectedValue(
      new Error("API request to /energy-bills/b1/confirm failed with 409: low confidence fields pending manual review: tariff_id")
    );

    render(<BillReviewForm billId="b1" />);
    await screen.findByText(/confiança: 0.6/);
    fireEvent.click(screen.getByRole("button", { name: "Confirmar fatura" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("tariff_id");
  });
});
```

**Step 2: Run test to verify it fails**
Run: `cd frontend && npm test -- components/BillReviewForm.test.tsx`
Expected: FAIL with a module-not-found error for `./BillReviewForm`.

**Step 3: Write minimal implementation**
```tsx
// frontend/components/BillReviewForm.tsx
"use client";
import { useEffect, useState } from "react";
import { confirmBill, getBill, updateBill, EnergyBill } from "../lib/bills";

export function BillReviewForm({ billId }: { billId: string }) {
  const [bill, setBill] = useState<EnergyBill | null>(null);
  const [totalAmount, setTotalAmount] = useState("");
  const [confirmError, setConfirmError] = useState<string | null>(null);

  useEffect(() => {
    getBill(billId).then((b) => {
      setBill(b);
      setTotalAmount(b.total_amount);
    });
  }, [billId]);

  async function handleSaveCorrection() {
    const updated = await updateBill(billId, { total_amount: totalAmount });
    setBill(updated);
  }

  async function handleConfirm() {
    setConfirmError(null);
    try {
      const updated = await confirmBill(billId);
      setBill(updated);
    } catch (err) {
      setConfirmError((err as Error).message);
    }
  }

  if (!bill) return <p>Carregando...</p>;

  return (
    <div>
      <h2>Revisão da fatura — {bill.reference_month}</h2>
      <dl>
        <dt>Valor total</dt>
        <dd>
          <input aria-label="Valor total" value={totalAmount}
                 onChange={(e) => setTotalAmount(e.target.value)} />
          <span>confiança: {bill.field_confidence.total_amount ?? "—"}</span>
        </dd>
        <dt>Tarifa vigente registrada</dt>
        <dd>
          <span>{bill.tariff_id ?? "nenhuma"}</span>
          <span> confiança: {bill.field_confidence.tariff_id ?? "—"}</span>
        </dd>
        <dt>Consumo total</dt>
        <dd>{bill.total_consumption} {bill.unit}</dd>
        <dt>Status</dt>
        <dd>{bill.status}</dd>
      </dl>
      <button type="button" onClick={handleSaveCorrection}>Salvar correção</button>
      <button type="button" onClick={handleConfirm}>Confirmar fatura</button>
      {confirmError && <p role="alert">{confirmError}</p>}
    </div>
  );
}
```

**Step 4: Run test to verify it passes**
Run: `npm test -- components/BillReviewForm.test.tsx`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add BillReviewForm component with confidence indicators (tela 10)"`

---

### Task 49: Tela 10 — `BillsReviewQueue` component + `/bills/review` page

**Files:**
- Create: `frontend/components/BillsReviewQueue.tsx`
- Create: `frontend/app/bills/review/page.tsx`
- Test: `frontend/components/BillsReviewQueue.test.tsx`

**Step 1: Write the failing test**
```tsx
// frontend/components/BillsReviewQueue.test.tsx
import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen } from "@testing-library/react";
import * as billsApi from "../lib/bills";
import { BillsReviewQueue } from "./BillsReviewQueue";

afterEach(() => vi.restoreAllMocks());

describe("BillsReviewQueue", () => {
  it("lists only bills whose status is not yet audited, with a link to review each one", async () => {
    vi.spyOn(billsApi, "listBills").mockResolvedValue([
      { id: "b1", reference_month: "2026-01-01", status: "under_review" } as any,
      { id: "b2", reference_month: "2026-02-01", status: "imported" } as any,
      { id: "b3", reference_month: "2025-12-01", status: "audited" } as any,
    ]);

    render(<BillsReviewQueue />);

    expect(await screen.findByText("2026-01-01")).toBeInTheDocument();
    expect(screen.getByText("2026-02-01")).toBeInTheDocument();
    expect(screen.queryByText("2025-12-01")).not.toBeInTheDocument();
    expect(screen.getAllByText("Revisar")).toHaveLength(2);
  });
});
```

**Step 2: Run test to verify it fails**
Run: `cd frontend && npm test -- components/BillsReviewQueue.test.tsx`
Expected: FAIL with a module-not-found error for `./BillsReviewQueue`.

**Step 3: Write minimal implementation**
```tsx
// frontend/components/BillsReviewQueue.tsx
"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { listBills, EnergyBill } from "../lib/bills";

export function BillsReviewQueue() {
  const [bills, setBills] = useState<EnergyBill[]>([]);

  useEffect(() => {
    listBills().then((all) => setBills(all.filter((b) => b.status !== "audited")));
  }, []);

  return (
    <table>
      <thead><tr><th>Referência</th><th>Status</th><th>Ação</th></tr></thead>
      <tbody>
        {bills.map((b) => (
          <tr key={b.id}>
            <td>{b.reference_month}</td>
            <td>{b.status}</td>
            <td><Link href={`/bills/review/${b.id}`}>Revisar</Link></td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
```
```tsx
// frontend/app/bills/review/page.tsx
import { BillsReviewQueue } from "../../../components/BillsReviewQueue";

export default function BillsReviewPage() {
  return (
    <main>
      <h1>Fila de revisão de faturas</h1>
      <BillsReviewQueue />
    </main>
  );
}
```

**Step 4: Run test to verify it passes**
Run: `npm test -- components/BillsReviewQueue.test.tsx`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add BillsReviewQueue component and /bills/review page (tela 10)"`

---

### Task 50: Tela 10 — `/bills/review/[id]` page

**Files:**
- Create: `frontend/app/bills/review/[id]/page.tsx`
- Test: `frontend/app/bills/review/[id]/page.test.tsx`

**Step 1: Write the failing test**
```tsx
// frontend/app/bills/review/[id]/page.test.tsx
import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen } from "@testing-library/react";
import * as billsApi from "../../../../lib/bills";
import BillReviewDetailPage from "./page";

afterEach(() => vi.restoreAllMocks());

describe("BillReviewDetailPage", () => {
  it("renders the review form for the given bill id param", async () => {
    vi.spyOn(billsApi, "getBill").mockResolvedValue({
      id: "b1", reference_month: "2026-01-01", status: "under_review",
      field_confidence: { total_amount: 1.0 }, total_amount: "100.00", total_consumption: "10",
      unit: "kWh", tariff_id: null, line_items: [],
    } as any);

    render(<BillReviewDetailPage params={{ id: "b1" }} />);

    expect(await screen.findByText(/Revisão da fatura/)).toBeInTheDocument();
  });
});
```

**Step 2: Run test to verify it fails**
Run: `cd frontend && npm test -- "app/bills/review/\[id\]/page.test.tsx"`
Expected: FAIL with a module-not-found error for `./page`.

**Step 3: Write minimal implementation**
```tsx
// frontend/app/bills/review/[id]/page.tsx
import { BillReviewForm } from "../../../../components/BillReviewForm";

export default function BillReviewDetailPage({ params }: { params: { id: string } }) {
  return (
    <main>
      <BillReviewForm billId={params.id} />
    </main>
  );
}
```

**Step 4: Run test to verify it passes**
Run: `npm test -- "app/bills/review/\[id\]/page.test.tsx"`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add /bills/review/[id] page (tela 10)"`

---

### Task 51: Tela 11 — `BillAuditDetail` component (comparison + audit history)

**Files:**
- Create: `frontend/components/BillAuditDetail.tsx`
- Test: `frontend/components/BillAuditDetail.test.tsx`

**Step 1: Write the failing test**
```tsx
// frontend/components/BillAuditDetail.test.tsx
import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen } from "@testing-library/react";
import * as billsApi from "../lib/bills";
import { BillAuditDetail } from "./BillAuditDetail";

afterEach(() => vi.restoreAllMocks());

const auditedBill = {
  id: "b1", reference_month: "2026-02-01", status: "audited", unit: "kWh",
  total_amount: "100.00", total_consumption: "10", tariff_id: "t1", line_items: [],
} as any;

describe("BillAuditDetail", () => {
  it("shows each inconsistency with the rule it violates and lists previous bills", async () => {
    vi.spyOn(billsApi, "getBill").mockResolvedValue(auditedBill);
    vi.spyOn(billsApi, "getBillComparison").mockResolvedValue({
      bill_id: "b1",
      inconsistencies: [{ rule: "tariff_mismatch", message: "Tarifa aplicada diverge." }],
      previous_bills: [{ id: "b0", reference_month: "2026-01-01", total_amount: "90.00",
                          total_consumption: "9" }],
    });
    vi.spyOn(billsApi, "getBillAuditHistory").mockResolvedValue([
      { id: "a1", action: "create", user_id: "u1", before: null, after: {}, created_at: "2026-02-10T00:00:00Z" },
    ]);

    render(<BillAuditDetail billId="b1" />);

    expect(await screen.findByText(/tariff_mismatch/)).toBeInTheDocument();
    expect(screen.getByText(/Tarifa aplicada diverge\./)).toBeInTheDocument();
    expect(screen.getByText(/2026-01-01/)).toBeInTheDocument();
    expect(screen.getByText(/create/)).toBeInTheDocument();
  });

  it("shows a reassuring message when there are no inconsistencies", async () => {
    vi.spyOn(billsApi, "getBill").mockResolvedValue(auditedBill);
    vi.spyOn(billsApi, "getBillComparison").mockResolvedValue({
      bill_id: "b1", inconsistencies: [], previous_bills: [],
    });
    vi.spyOn(billsApi, "getBillAuditHistory").mockResolvedValue([]);

    render(<BillAuditDetail billId="b1" />);

    expect(await screen.findByText("Nenhuma inconsistência encontrada.")).toBeInTheDocument();
  });
});
```

**Step 2: Run test to verify it fails**
Run: `cd frontend && npm test -- components/BillAuditDetail.test.tsx`
Expected: FAIL with a module-not-found error for `./BillAuditDetail`.

**Step 3: Write minimal implementation**
```tsx
// frontend/components/BillAuditDetail.tsx
"use client";
import { useEffect, useState } from "react";
import { getBill, getBillAuditHistory, getBillComparison, AuditHistoryEntry, BillComparison,
         EnergyBill } from "../lib/bills";

export function BillAuditDetail({ billId }: { billId: string }) {
  const [bill, setBill] = useState<EnergyBill | null>(null);
  const [comparison, setComparison] = useState<BillComparison | null>(null);
  const [history, setHistory] = useState<AuditHistoryEntry[]>([]);

  useEffect(() => {
    getBill(billId).then(setBill);
    getBillComparison(billId).then(setComparison);
    getBillAuditHistory(billId).then(setHistory);
  }, [billId]);

  if (!bill) return <p>Carregando...</p>;

  return (
    <div>
      <h2>Auditoria da fatura — {bill.reference_month}</h2>
      <p>Status: {bill.status}</p>

      <h3>Inconsistências</h3>
      {comparison && comparison.inconsistencies.length === 0 && (
        <p>Nenhuma inconsistência encontrada.</p>
      )}
      <ul>
        {comparison?.inconsistencies.map((inc, idx) => (
          <li key={idx}><strong>{inc.rule}</strong>: {inc.message}</li>
        ))}
      </ul>

      <h3>Faturas anteriores</h3>
      <ul>
        {comparison?.previous_bills.map((p) => (
          <li key={p.id}>{p.reference_month}: {p.total_amount} ({p.total_consumption} {bill.unit})</li>
        ))}
      </ul>

      <h3>Histórico de auditoria</h3>
      <ul>
        {history.map((h) => (
          <li key={h.id}>{h.action} em {h.created_at}</li>
        ))}
      </ul>
    </div>
  );
}
```

**Step 4: Run test to verify it passes**
Run: `npm test -- components/BillAuditDetail.test.tsx`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add BillAuditDetail component (tela 11, comparison + audit history)"`

---

### Task 52: Tela 11 — `/bills/[id]/audit` page

**Files:**
- Create: `frontend/app/bills/[id]/audit/page.tsx`
- Test: `frontend/app/bills/[id]/audit/page.test.tsx`

**Step 1: Write the failing test**
```tsx
// frontend/app/bills/[id]/audit/page.test.tsx
import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen } from "@testing-library/react";
import * as billsApi from "../../../../lib/bills";
import BillAuditPage from "./page";

afterEach(() => vi.restoreAllMocks());

describe("BillAuditPage", () => {
  it("renders the audit detail for the given bill id param", async () => {
    vi.spyOn(billsApi, "getBill").mockResolvedValue({
      id: "b1", reference_month: "2026-02-01", status: "audited", unit: "kWh",
    } as any);
    vi.spyOn(billsApi, "getBillComparison").mockResolvedValue({
      bill_id: "b1", inconsistencies: [], previous_bills: [],
    });
    vi.spyOn(billsApi, "getBillAuditHistory").mockResolvedValue([]);

    render(<BillAuditPage params={{ id: "b1" }} />);

    expect(await screen.findByText(/Auditoria da fatura/)).toBeInTheDocument();
  });
});
```

**Step 2: Run test to verify it fails**
Run: `cd frontend && npm test -- "app/bills/\[id\]/audit/page.test.tsx"`
Expected: FAIL with a module-not-found error for `./page`.

**Step 3: Write minimal implementation**
```tsx
// frontend/app/bills/[id]/audit/page.tsx
import { BillAuditDetail } from "../../../../components/BillAuditDetail";

export default function BillAuditPage({ params }: { params: { id: string } }) {
  return (
    <main>
      <BillAuditDetail billId={params.id} />
    </main>
  );
}
```

**Step 4: Run test to verify it passes**
Run: `npm test -- "app/bills/\[id\]/audit/page.test.tsx"`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add /bills/[id]/audit page (tela 11)"`

---

### Task 53: Tela 11 — `AuditedBillsList` component + `/bills` page

**Files:**
- Create: `frontend/components/AuditedBillsList.tsx`
- Create: `frontend/app/bills/page.tsx`
- Test: `frontend/components/AuditedBillsList.test.tsx`

**Step 1: Write the failing test**
```tsx
// frontend/components/AuditedBillsList.test.tsx
import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen } from "@testing-library/react";
import * as billsApi from "../lib/bills";
import { AuditedBillsList } from "./AuditedBillsList";

afterEach(() => vi.restoreAllMocks());

describe("AuditedBillsList", () => {
  it("requests only audited bills and links each to its audit detail page", async () => {
    const spy = vi.spyOn(billsApi, "listBills").mockResolvedValue([
      { id: "b1", reference_month: "2026-01-01", total_amount: "100.00" } as any,
    ]);

    render(<AuditedBillsList />);

    expect(spy).toHaveBeenCalledWith("audited");
    expect(await screen.findByText("2026-01-01")).toBeInTheDocument();
    expect(screen.getByText("Ver auditoria").closest("a")).toHaveAttribute("href", "/bills/b1/audit");
  });
});
```

**Step 2: Run test to verify it fails**
Run: `cd frontend && npm test -- components/AuditedBillsList.test.tsx`
Expected: FAIL with a module-not-found error for `./AuditedBillsList`.

**Step 3: Write minimal implementation**
```tsx
// frontend/components/AuditedBillsList.tsx
"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { listBills, EnergyBill } from "../lib/bills";

export function AuditedBillsList() {
  const [bills, setBills] = useState<EnergyBill[]>([]);

  useEffect(() => {
    listBills("audited").then(setBills);
  }, []);

  return (
    <table>
      <thead><tr><th>Referência</th><th>Valor total</th><th>Ação</th></tr></thead>
      <tbody>
        {bills.map((b) => (
          <tr key={b.id}>
            <td>{b.reference_month}</td>
            <td>{b.total_amount}</td>
            <td><Link href={`/bills/${b.id}/audit`}>Ver auditoria</Link></td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
```
```tsx
// frontend/app/bills/page.tsx
import { AuditedBillsList } from "../../components/AuditedBillsList";

export default function BillsPage() {
  return (
    <main>
      <h1>Faturas auditadas</h1>
      <AuditedBillsList />
    </main>
  );
}
```

**Step 4: Run test to verify it passes**
Run: `npm test -- components/AuditedBillsList.test.tsx`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add AuditedBillsList component and /bills page (tela 11)"`

---

# Part I — Wrap-up

### Task 54: ADR-0007 — Bill parsing stays synchronous-in-request for V1 (no RQ worker wiring yet)

**Files:**
- Create: `docs/decisions/ADR-0007-sync-bill-parsing.md`

**Step 1-4:** N/A (documentation task, no test).

**Step 5: Write the ADR**
```markdown
# ADR-0007: Bill parsing stays synchronous-in-request for V1 (no RQ worker wiring yet)

**Status:** Accepted
**Context:** `architecture.md` §2-3 lists "parsing de PDF" as a reason Redis+RQ workers exist, and
`user-journeys.md` Jornada 2 step 2 describes bill upload as "enfileira parsing assíncrono; tela
mostra estado de carregamento com progresso." `rq==1.16.2` has been present in
`backend/requirements.txt` since Fase 1 but has never been wired to anything in `backend/app/` —
no worker process, no job-enqueue route, no job-status polling contract exists anywhere in this
codebase as of Fase 4.
**Decision:** Fase 4's bill upload route (`POST /energy-bills/import`) parses the uploaded file
synchronously inside the request, exactly like Fase 3's `POST /meters/import-readings` already
does for meter readings. The response returns the finished `ingestion_batch` status (and the
created `energy_bills` row, if parsing succeeded) directly in the `201` body. No RQ worker, job
queue route, or polling UI is introduced in this phase.
**Why:** V1's parser (per this phase's Assumption #3) is a deterministic CSV-template parser with
the same cost profile as Fase 3's reading-CSV import — there is no actual slow operation (no real
PDF rendering, no OCR, no network call to an external extraction service) that would justify
asynchronous execution yet. Building the RQ plumbing now — a worker process, a job-status
contract, and test harnessing for it, none of which exist anywhere in this repo today — would be a
substantial, under-tested addition whose entire justification (slow PDF/OCR parsing) doesn't exist
in this phase. That plumbing would very likely need to be rewritten once real PDF/OCR parsing
lands anyway, since the actual bottleneck and failure modes of a real extraction pipeline will
shape the job contract more usefully than a synchronous CSV parser's absence of one can.
**Consequences:** Tela 9's "loading state" is simply the browser's natural pending-fetch UI while
awaiting the `POST` response, not a polling loop against a `processing` batch — acceptable for a
CSV-sized upload. `GET /ingestion-batches/{batch_id}` (built in Fase 3, unchanged here) remains
available and requires no changes to support a future polling-based flow once a worker exists.
This does not reopen or contradict `architecture.md`'s decision to use Redis+RQ for genuinely long
tasks — it is a sequencing choice about *when* real asynchronous parsing work begins, mirroring
ADR-0006's "defer MinIO" reasoning for the same kind of premature-infrastructure concern.
**Revisit when:** A real PDF/OCR parser (or any extraction step slow enough to risk request
timeouts) is introduced — at that point, wire an actual RQ worker, a job-status contract, and a
polling (or WebSocket/SSE) UI update for tela 9, informed by that real parser's actual failure
modes and latency, rather than guessing at them now.
```

**Step 6: Commit**
`git commit -m "docs: add ADR-0007 for synchronous-in-request bill parsing in V1"`

---

### Task 55: Extend the tenancy isolation checklist for Fase 4's tables

**Files:**
- Modify: `backend/tests/TENANCY_ISOLATION_CHECKLIST.md`

**Step 1-4:** N/A (documentation task).

**Step 5: Write the update**
```markdown
# backend/tests/TENANCY_ISOLATION_CHECKLIST.md (append)

## Fase 4 (Módulo 2) coverage

Every table added in Fase 4 has its own two-org isolation test, added alongside the migration
that enables its RLS policy (not retrofitted later):
- `tariffs` — `tests/integration/test_rls_tariffs.py` (+ HTTP-level 404 test in
  `test_tariffs_route.py::test_get_tariff_from_another_org_returns_404`)
- `energy_bills` — `tests/integration/test_rls_energy_bills.py` (+ HTTP-level 404 tests in
  `test_energy_bills_detail_route.py`, `test_energy_bills_comparison_route.py`,
  `test_energy_bills_audit_history_route.py`)
- `bill_line_items` — `tests/integration/test_rls_bill_line_items.py` (no standalone HTTP route
  exists for this table in this phase — it is only ever read nested inside
  `GET /energy-bills/{id}`'s already-isolation-tested response, per this plan's Assumption #8
  design choice to not give it its own CRUD routes)

`audit_logs` already had its own org-scoped `SELECT` RLS policy since Fase 2 (migration `0010`);
Fase 4's `GET /energy-bills/{bill_id}/audit-history` route relies on that pre-existing policy as a
second layer of defense behind its own explicit `energy_bills.organization_id` check (Task 44).

Fase 5 and beyond must follow the exact same pattern: one two-org `tenant_scoped_session`
isolation test per new table, added in the same task as that table's RLS-enabling migration, plus
at least one HTTP-level 403/404 test for its primary read/write routes.
```

**Step 6: Commit**
`git commit -m "docs: extend tenancy isolation checklist with Fase 4 table coverage"`

---

### Task 56: Final phase-advance verification pass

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
Expected: all tests pass, including every `test_rls_*`/`*_route_enforces_rls.py`/cross-org-404
test added in this plan (criterion #1: every acceptance criterion backed by an automated test in
CI; criterion #2: no multi-tenant isolation test fails, and all 3 new tables each got one).

**Step 2: Run the full frontend suite**
```bash
cd frontend && npm ci && npm test
```
Expected: all tests pass, including every component test that simulates a button click and
asserts the corresponding API call fired (criterion #3: no screen has a non-functional button —
verified by Tasks 46, 48-53's component tests, since telas 9-11 have no button in this plan that
isn't wired to a real `importBill`/`updateBill`/`confirmBill` call).

**Step 3: Confirm ADR coverage**
Run: `ls docs/decisions/` — expect `ADR-0001` through `ADR-0007` present, with `ADR-0007` (Task 54)
covering this phase's one new technical decision (synchronous-in-request bill parsing); no other
undocumented deviation from `architecture.md`/`data-model.md` was introduced — this plan's
Assumptions #3/#5/#9 document every additive column/constraint and every narrowing-of-scope
judgment call made without needing a full ADR, since none of them change a relation,
`organization_id` obligation, or a money/quantity type per `data-model.md` §1's own
no-reapproval-needed rule.

**Step 4: Confirm migration chain integrity**
Run: `cd backend && VOLTAI_DATABASE_URL=postgresql+asyncpg://voltai:voltai@localhost:5432/voltai alembic history`
Expected: an unbroken chain from `<base>` through `0034` with no branch points, ending with this
plan's last migration (`0034_rls_bill_line_items`, Task 17).

**Step 5: Confirm M2-2's and Jornada 2's core acceptance rule has a direct automated test**
Run: `pytest tests/integration/test_energy_bills_confirm_route.py -q -v`
Expected: `test_confirm_energy_bill_rejects_low_confidence_fields` (Task 33) and
`test_confirm_energy_bill_succeeds_after_manual_tariff_correction` (Task 34) both pass, directly
proving "nenhuma fatura entra em `audited` sem confirmação humana quando `confidence < limiar`
configurado" end-to-end through the real HTTP routes, not just at the unit level.

**Step 6:** No commit (verification-only task). If any check above fails, fix the specific task
that introduced the regression and re-run this task before declaring Fase 4 done.
