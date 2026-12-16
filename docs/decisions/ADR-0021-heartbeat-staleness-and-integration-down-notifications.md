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
