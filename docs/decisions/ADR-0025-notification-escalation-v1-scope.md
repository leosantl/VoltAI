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
