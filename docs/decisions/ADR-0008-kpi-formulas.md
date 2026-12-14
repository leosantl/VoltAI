# ADR-0008: M1-5 energy-performance KPI formulas

**Status:** Accepted
**Context:** `docs/backlog.md`'s M1-5 requires "indicadores de desempenho energetico (ex.: kWh/m2,
kWh/ocupante) e analise de custo por site", with the explicit acceptance criterion "formulas
documentadas em docs/decisions/ e cobertas por teste unitario." `data-model.md`'s `sites` entity
already carries `area_m2 numeric(10,2) not null` and `occupancy_profile jsonb` (nullable) — no
schema change is needed to compute these three indicators.
**Decision:** Three pure, DB-free functions in `backend/app/analytics/kpi.py`:
- `kwh_per_m2(total_consumption_kwh, area_m2) = total_consumption_kwh / area_m2`, rounded to 2
  decimal places. Raises `ValueError` for `area_m2 <= 0` (defensive only — `sites.area_m2` already
  has `CHECK (area_m2 > 0)` at the database level, so this never fires in production).
- `kwh_per_occupant(total_consumption_kwh, occupancy_profile) = total_consumption_kwh /
  occupancy_profile['occupant_count']`, rounded to 2 decimal places. Returns `None` — never `0`,
  never a guessed default — whenever `occupancy_profile` is absent, or has no `occupant_count` key,
  or that key is not a positive integer. `occupant_count_from_profile` is the single place this
  extraction happens, so every caller (the KPI endpoint, and any future one) reads it the same way.
- `cost_per_kwh(total_cost_amount, total_consumption_kwh) = total_cost_amount /
  total_consumption_kwh`, rounded to 4 decimal places (money-per-unit needs finer precision than a
  money total). Returns `None` for zero consumption, never raises and never divides by zero.
`total_consumption_kwh` and `total_cost_amount` are always a `SUM` over `energy_bills` rows with
`status = 'audited'` for the site's period window (see `app/api/routes_dashboard.py`) — never a
meter-reading-derived number, and never a bill in `imported`/`under_review`/`disputed`/`paid`
without first having passed through `audited` (Jornada 2's acceptance rule).
**Why:** Keeping these as pure functions (no DB session, no FastAPI dependency) makes them testable
with plain `Decimal` values in milliseconds, and keeps the *formula* separable from *where the
inputs come from* — mirroring Fase 4's `compare_bill` split between a pure comparison function and
the route that fetches its inputs. Returning `None` instead of `0`/an exception for the
"not computable" cases is the same discipline M1-4's `build_period_series` applies to a missing
month: an absence of data is never silently rendered as a real zero.
**Consequences:** `GET /dashboard/kpis`'s response has `kwh_per_occupant: null` for any site whose
`occupancy_profile` doesn't carry an `occupant_count` — frontend components must render that as
"nao disponivel", not as `0` or as a parse error. A future module that wants additional KPIs
(ex.: kWh/funcionario, R$/m2) adds a new pure function to this same file following the identical
pattern, not a change to how `total_consumption_kwh`/`total_cost_amount` are sourced.
**Revisit when:** `forecasts` (Fase 7) or `savings_measurements` (Fase 9) land and a KPI needs to
blend an audited-bill total with a forecast or a verified-savings number — at that point, the
"inputs always come from `energy_bills`/`meter_readings`" invariant this ADR documents needs an
explicit extension, not a silent blend.
