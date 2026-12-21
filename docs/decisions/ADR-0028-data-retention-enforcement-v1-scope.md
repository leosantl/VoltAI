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
