# ADR-0013: Scenario simulation model — scenario_id semantics, and why adjustment parameters aren't persisted

**Status:** Accepted
**Context:** M4-2 asks for a named scenario adjustment (backlog's own example: "e se a unidade X
reduzir consumo noturno em 15%?"), producing its own `forecasts` rows grouped by `scenario_id`,
never overwriting the base (`scenario_id IS NULL`). `data-model.md`'s `forecasts` schema
(unchanged by this plan, Assumption 2) has no jsonb/notes column to pack "what was simulated"
into, unlike `anomalies.assumptions`.
**Decision:** This phase ships exactly one adjustment type, `"night_consumption_reduction"`,
parameterized by `reduction_pct` (0-100). `POST /forecasts/simulate` (1) looks up the site's base
audited-bill history, exactly as the base-forecast job does; (2) computes each historical month's
night-hour consumption share from real `meter_readings`, reusing Fase 6's
`night_hours_from_operating_hours`; (3) calls `apply_night_consumption_reduction` to scale the
history down; (4) refits the exact same `forecast_monthly_series` engine over the adjusted
history; (5) persists the resulting points tagged with a freshly generated `scenario_id = uuid4()`
and `methodology_version = "night_consumption_reduction.v1"` — a fixed, algorithm-identifying
string, never parameterized with the actual `reduction_pct` used. That specific `reduction_pct`
is returned exactly once, in that same POST response, alongside the new rows.
**Why the parameter isn't persisted elsewhere:** the two honest options were (a) overload
`methodology_version` with structured data (e.g. embedding the percentage in the string),
defeating its purpose everywhere else in this codebase as a short algorithm-version tag, or (b)
add a new jsonb column to `forecasts` — a schema change beyond what this plan's own approved
`data-model.md` spec lists, which deserves its own explicit sign-off rather than being slipped in
silently inside this plan.
**Consequences:** `GET /forecasts?scenario_id=<uuid>` later returns that scenario's numeric rows
and its algorithm tag, but not the original `reduction_pct` — a user who navigates away from tela
16 without noting it down cannot recover "what exactly was simulated" from the stored data alone.
Tela 16 (`ScenarioSimulator`, Task 26) keeps the value in client-side component state for the
current session's display; it is not durable.
**Revisit when:** a tela needs to re-display "what was this scenario" from a stored `scenario_id`
alone, without the client having kept the original request — at that point, add a nullable jsonb
column to `forecasts` via a new migration (the same additive pattern `anomalies.assumptions`
already established), store `{"adjustment_type": ..., "reduction_pct": ...}` there, and update
this ADR.
