# ADR-0016: M5-3's before/after comparison is estimated, computed-on-read, and never "verificado"

**Status:** Accepted
**Context:** M5-3 asks for "registro de intervenção e comparação antes/depois (liga-se à baseline
do M&V)," with its own acceptance criterion: "comparação só é exibida como 'verificada' após
processo do Módulo 6." Módulo 6 (Measurement & Verification, Fase 9) does not exist yet -- no
`savings_measurements` table, no energy baseline model. `data-model.md`'s own `action_plans`
columns (`id, organization_id, recommendation_id, title, owner_user_id, due_date, status,
started_at, completed_at`) have no evidence/notes/consumption field at all, unlike `anomalies`'
`assumptions` jsonb -- and Jornada 4 step 3 places evidence/before-after registration explicitly
at "tela 19" (Fase 9), not tela 18.
**Decision:** `GET /action-plans/{id}` computes, only once `completed_at` is set, the sum of
audited `energy_bills.total_consumption` for the plan's site (via `recommendation_id` ->
`recommendations.site_id`) across the 3 calendar months immediately before `started_at`
("baseline") and the 3 calendar months at/after `completed_at` ("post"), reusing the exact
audited-only discipline `routes_dashboard.py`/Fase 7's `audited_monthly_history` already
established. `app/analytics/intervention_comparison.py::compare_before_after` turns those two sums
into a percentage change. The result's `label` field is the literal string
`"estimado, não confirmado"` -- chosen specifically because, unlike the plan's first-drafted
wording "estimado, não verificado," it never contains "verificad," the stem of the backlog's own
gating word ("verificada," per the acceptance criterion above). A label that merely negates the
gating word (`"não verificado"`) still textually contains it, which would defeat the label's whole
purpose if anything ever greps for "verificado"/"verificada" to find comparisons that have genuinely
been through Módulo 6's M&V process. No new column is added to `action_plans`; nothing is
persisted beyond the plan's own `started_at`/`completed_at`, which already exist.
**Why 3 months, not 1 or 12:** a single month is noisy (one unusually hot/cold month can dominate);
twelve months is unavailable for a plan completed only weeks ago. Three is a documented,
revisable compromise, the same "round, memorable, order-of-magnitude" philosophy ADR-0010 used for
severity thresholds -- not a statistically fitted window.
**Consequences:** a site/window with zero audited bills on either side yields `change_pct = null`
(no opinion, not a guessed number), the same discipline every prior phase's motors use for missing
data. No UI anywhere in this phase shows the word "verificado" or "verificada" next to a number
this comparison produced.
**Revisit when:** Módulo 6/Fase 9 exists. At that point, this comparison either gets superseded by
a real `savings_measurements` row (IPMVP baseline + adjustment factors) for plans that go through
that process, or stays as a lighter-weight "estimate" fallback for plans that never do -- but no
code in a future phase should ever relabel *this* phase's own computed value "verificado" (or
"verificada") without having actually run the M&V process on it.
