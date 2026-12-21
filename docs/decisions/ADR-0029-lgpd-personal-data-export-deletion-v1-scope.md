# ADR-0029: LGPD export/deletion V1 is self-service, anonymization-based, current-org-scoped

**Status:** Accepted
**Context:** `architecture.md` §9 names "processo de exportação/exclusão de dados pessoais sob
pedido do titular" as a requirement; nothing in this codebase implements it yet (verified live:
no `personal-data` route exists anywhere). The data subject (`users` row) has personal data spread
across `users`, `memberships`, `notifications.user_id`, `action_plans.owner_user_id`, and
`audit_logs.user_id` — the last of which is append-only by design (migration `0011`) and is this
codebase's own legal audit trail.
**Decision:**
1. **Export** (`GET /users/me/personal-data-export`) returns the requesting user's own profile,
   their membership in the session's current organization, their notifications, and the action
   plans they own — plus an explicit note that `audit_logs` entries mentioning them are retained
   under LGPD Art. 16's own legal-obligation/audit-trail exception and are neither exported nor
   deletable. **Self-service only** — no `require_permission(...)` beyond being authenticated,
   since a user is always entitled to their own data regardless of their organization's role grants
   (an `executive_viewer` with zero admin permissions can still export/delete their own data).
2. **Deletion** (`POST /users/me/personal-data-deletion`) anonymizes rather than hard-deletes:
   `users.email` → `deleted-user-<id>@voltai.invalid`, `users.full_name` → `NULL`,
   `users.status`/the current-org `memberships.status` → `'inactive'`, and the calling session is
   immediately invalidated (logged out) as part of the same request. The `users.id` row itself is
   never deleted — doing so would cascade-break `audit_logs`'s own immutable FK references, the
   exact conflict `audit_logs`' append-only guarantee (migration `0011`) exists to prevent being
   silently bypassed.
3. **Scope is the session's current organization only** — this codebase has no multi-organization
   switcher anywhere yet (Fase 2's own pre-existing gap, already named in ADR-0023's Assumption
   19); a user belonging to more than one organization repeats the request once per organization.
**Consequences:** `audit_logs` rows attributing an action to an anonymized user still show the
*old* `user_id` (a FK, unaffected by the email/name change) — this is correct and intended: the
audit trail must keep proving who did what, even after that person's PII is scrubbed from their own
profile row. No dedicated frontend screen ships in V1 — the process requirement is satisfied by a
real, working API a support/compliance workflow can call directly; a self-service UI is a
reasonable, non-blocking follow-up.
**Revisit when:** the client needs an admin-initiated deletion on behalf of someone who can no
longer authenticate themselves (e.g. a departed employee) — a new, permission-gated admin route,
never a relaxation of this ADR's anonymization approach.
