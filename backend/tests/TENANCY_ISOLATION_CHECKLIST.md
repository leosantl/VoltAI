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

## Known issue: shared-demo-org test pollution (not a tenancy leak — tracked separately)

Fase 5 surfaced a pre-existing test-fixture design gap, confirmed empirically and independently
by two reviewers: `test_dashboard_portfolio_route.py::test_portfolio_route_is_empty_for_an_organization_with_no_sites`
and `test_dashboard_executive_route.py::test_executive_route_ranks_sites_by_audited_cost_descending`
fail intermittently when run alongside other integration tests, including their own sibling tests
in the same file. Root cause: these tests (like most integration tests since Fase 2) insert their
fixtures directly into the single shared `"VoltAI Demo Org"` row with no per-test rollback, so an
earlier test's committed `sites`/`energy_bills` rows are still visible to a later test's
"organization has no data yet" assertion within the same pytest session — reproduced even running
just these two files alone, with a freshly-cleaned demo org going in.

This is **not** a tenancy/RLS leak: it is strictly intra-organization test-ordering pollution
inside the one demo org every integration test shares, confirmed by direct code review that both
routes' `is_empty` branches are logically correct and properly scoped to `organization_id`. No
amount of between-run DB cleanup fixes it, because the pollution is generated by the very run
being verified.

Fix (not yet scheduled, scoped explicitly so it isn't confused with a tenancy bug): give each
integration test that currently reuses the shared demo org its own freshly-created, uniquely-named
organization instead — the same pattern `test_dashboard_route_cross_org_isolation.py` and the
`stray_orgs` cleanup convention already use. Until then, treat an "empty org" or exact-count
assertion that fails only in full-suite runs (and passes when its file is run alone with a clean
demo org) as this known issue, not a regression.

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
- `tests/integration/test_savings_verification_end_to_end.py` — proves the HTTP-created route
  (Task 22) and the verification job (Task 15) actually compose end to end, not just that each
  passes its own isolated unit tests: a measurement created via `POST .../savings-measurements`
  is later flipped to `verified` in place by
  `verify_eligible_savings_measurements_for_organization`, and a not-yet-eligible one is left
  untouched. Added after the Parte C review flagged the gap — any future phase that splits a
  write path (HTTP route) and a read/transition path (job) across two independently-tested units
  should add this same end-to-end seam test, not rely on the two unit suites alone to prove they
  compose.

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
  `test_personal_data_export_route.py::test_export_never_includes_another_users_notifications`
  and, for the deletion route, by `test_personal_data_deletion_route.py::
  test_deletion_never_touches_another_users_row` (a second user in the *same* organization is
  untouched) and `test_deletion_only_deactivates_the_current_orgs_membership_not_every_membership`
  (a second membership of the *same* user, in a *different* organization, is also left untouched —
  ADR-0029's own "current organization only" scope boundary).

Fase 13 and beyond must follow the exact same pattern for any new table, and should additionally
note this phase's own "zero new tables, still needs its own isolation proof" instance as evidence
that the checklist applies to every DB-touching code path, not only ones that ship a migration.
