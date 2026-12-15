# ADR-0014: Peak-demand forecast variant — Energy Monitor wiring and contracted-demand alerts are out of scope this phase

**Status:** Accepted
**Context:** M4-3 asks for a peak-demand estimate "usado por Energy Monitor e por alertas de
ultrapassagem de demanda contratada." Energy Monitor (tela 12) already exists (Fase 5, as
`/dashboard/[siteId]` + `ConsumptionChart`/`SiteKpiPanel`/`EquipmentConsumptionList`). A live grep
of `backend/app` for `notification`/`alert` (run before writing this ADR) returns zero hits: no
notification/alert infrastructure exists anywhere in this codebase yet — Módulo 9/Notification
Center is Fase 11, which has not run. `sites.authorized_demand_kw` (the "demanda contratada") has
existed in the schema since Fase 3.
**Decision:** M4-3 ships a `metric='demand'` forecast variant — `forecast_monthly_series` run over
the monthly peak kW from `meter_readings` where `reading_type='demand'` — exposed via
`GET /forecasts?site_id=...&metric=demand`, monthly horizon only (an annual "peak" would be a max,
not a sum, so `aggregate_annual_forecast`, built for summable metrics, is never applied to this
metric; a future "annual peak" is `max(monthly_points, key=lambda p: p.predicted_value)`, not a
new aggregator). This phase does **not** modify any Energy Monitor file (`ConsumptionChart.tsx`,
`SiteKpiPanel.tsx`, `EquipmentConsumptionList.tsx`, `routes_dashboard.py`) and does **not** build
any alerting mechanism. Unlike Fase 6 Task 35's disabled "criar recomendação" stub (which stubs a
link *from* an existing tela *to* a module that will exist later), there is no tela here asking for
a widget yet, so there is nothing to stub: M4-3's criterion is satisfied by the route and its
confidence-bounded numbers being available for a future phase to wire up, not by a placeholder UI
element in this one.
**Consequences:** any caller of `GET /forecasts?metric=demand` can compare a site's
`confidence_high` against its own `sites.authorized_demand_kw` today, client-side, even though no
screen does this automatically yet.
**Revisit when:** Módulo 9 (Notification Center, Fase 11) exists — add a rule/job comparing each
new demand forecast's `confidence_high` against `sites.authorized_demand_kw` and raising a
notification when exceeded; and/or Energy Monitor's tela 12 gets a dedicated "demanda de pico
prevista" widget consuming this route directly.
