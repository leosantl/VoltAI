# ADR-0024: Notification preferences are a read-time filter; email delivery is a labeled dev stand-in

**Status:** Accepted
**Context:** M9-1 asks for "alertas internos + e-mail, preferências por usuário," with its own
acceptance criterion: "usuário pode silenciar severidade `low` mas nunca `critical` por engano
sem confirmação explícita." ADR-0017 (Fase 8) explicitly deferred both email delivery and
preferences to this phase, and explicitly named "no SMTP provider configured" as the reason no
email send existed yet.
**Decision:**
1. `notification_preferences.muted_severities` is consulted **only** by `GET /notifications`'s
   own `WHERE severity NOT IN (...)` clause (Task 37), never by any notification-writing
   job/route. This keeps M9-2's escalation (which ages `status='sent'` rows purely on elapsed
   time) fully independent of any user's display preference — muting `low` can never
   accidentally suppress a `critical` escalation's safety net, because escalation never reads
   this table at all.
2. Muting `'critical'` requires `confirm_critical_mute: true` in the same `PATCH` request
   (`app/analytics/notification_mute.py::validate_mute_request`, Task 16) — allowed once
   confirmed, never silently blocked forever, and never required when *removing* `'critical'`
   from an already-muted set.
3. Email delivery is `LogEmailSender` (Task 17) — a labeled, inspectable, dev-mode stand-in
   (`logging.getLogger("voltai.email_stub")` + an in-process `sent` list), never a silent no-op
   and never presented as a real send. This formally supersedes ADR-0017's "no email send in this
   phase" stance, exactly per ADR-0017's own "Revisit when" clause.
4. Only `integration_down` (the only `severity='critical'` producer in this codebase today,
   `app/jobs/integration_polling.py`) is retrofitted to call the email stand-in, via a new shared
   helper `app/notifications/dispatch.py::notify_critical` (Task 32) — chosen specifically so a
   future critical-notification producer can reuse it without new design work.
5. The email stand-in fires **unconditionally** for every critical notification, independent of
   that user's own muted-severities preference (which, per Decision 1, only ever affects what
   `GET /notifications` *displays*, not whether a side effect at creation time runs). A user who
   has muted `'critical'` (with confirmation) still gets a stand-in email logged for it in V1 —
   an explicit, documented asymmetry, not an oversight.
**Why not suppress the write path on mute:** a muted severity that also silently stops being
written would make the underlying data disappear, not just the user's own view of it — this
codebase's own "never let a UI preference silently change the underlying data" discipline
(already visible in `anomalies`' gap handling, `baselines`' append-only history) applies here too.
**Consequences:** per-user muting of the *email* channel specifically (independent of in-app
muting) does not exist in V1 — a future phase can add it without changing this decision's shape,
since `notify_critical` already has a single, well-named call site.
**Revisit when:** the client selects and contracts a real SMTP/transactional-email provider — at
that point, a new `SmtpEmailSender(EmailSender)` implementation (or a direct-API client such as
SendGrid/SES) is added and swapped in behind the same interface; `dispatch.py`'s callers need no
change.
