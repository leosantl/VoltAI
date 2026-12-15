# ADR-0010: Anomaly severity thresholds and financial impact formula

**Status:** Accepted
**Context:** M3-2 requires a deterministic severity classification and a financial impact
estimate that "usa tarifa vigente do site, nao um valor fixo," recalculable and auditable line by
line.
**Decision:** `classify_severity(deviation_pct)` (`app/analytics/anomaly_severity.py`): `low`
(<10%), `medium` (10-24.99%), `high` (25-49.99%), `critical` (>=50%), using `|deviation_pct|` so a
large drop classifies the same as a large increase.
`estimate_financial_impact(deviation_kwh, rates)` (`app/analytics/anomaly_impact.py`):
`|deviation_kwh| x (rates["te"] + rates["tusd"])`, where `rates` is the exact `tariffs.rates`
jsonb row effective for this site's `utility_account` at detection time (never a constant in
code). Returns `None` — never `R$ 0,00` — when no tariff is registered yet, so the UI can show
"impacto nao pode ser estimado" honestly.
`cross_site_deviation` never produces a financial impact in this phase: its `deviation_kwh` is
always `None` because kWh/m2 is an intensity metric, not a kWh amount, and converting it back into
a comparable kWh deviation (e.g. via the subject site's own `area_m2`) is a judgment call left for
a future phase rather than guessed here.
**Why these specific thresholds:** round, memorable, order-of-magnitude boundaries (10/25/50%),
matching the same "simple, documented, revisable" spirit as `kpi.py`'s ADR-0008 formulas — not a
statistically fitted cutoff. Revisable without a migration (it is a pure function, not a stored
threshold), so retuning against real customer feedback is a code change with a new
`methodology_version`, not a schema change.
**Consequences:** Every anomaly's `estimated_impact_amount` can be recomputed from
`assumptions["actual_value"]`/`["expected_value"]` and the historical tariff row alone — no
hidden state. A site with no `tariffs` row yet (or a `utility_account` not yet linked to one)
always shows "nao pode ser estimado," never a silently wrong number.
**Revisit when:** severity thresholds need per-industry tuning (e.g. a hospital's acceptable
night-consumption deviation differs from a store's), or `cross_site_deviation` needs its own
financial-impact formula (e.g. normalized back to kWh via the subject's own `area_m2` and its own
tariff) once a real use case asks for it.
