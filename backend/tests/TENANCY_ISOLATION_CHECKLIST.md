# backend/tests/TENANCY_ISOLATION_CHECKLIST.md
Every module that adds a table with `organization_id` MUST add a test to
`backend/tests/test_tenancy_isolation.py` (or a sibling file) proving:
1. An RLS policy exists on the table (`\d+ <table>` shows `Policies:` non-empty).
2. A row created under Org A is NOT visible/queryable under Org B's `tenant_scoped_session`.
3. If the table legitimately has global/system rows (like `roles.organization_id IS NULL`),
   assert those rows ARE visible cross-org and custom rows are NOT — don't just assert "0 rows"
   blindly, or you can hide an overly permissive policy.
This satisfies `docs/implementation-plan.md`'s "Critério de avanço" #2: every new phase adds at
least one multi-tenant isolation test for its own tables.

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
