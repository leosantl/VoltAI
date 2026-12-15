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
