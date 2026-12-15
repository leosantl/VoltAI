# ADR-0012: Forecast engine is deterministic linear-trend + seasonal regression, not SARIMA/scikit-learn, in this phase

**Status:** Accepted
**Context:** `architecture.md` §7 lists "regressão/sazonal — ex.: SARIMA ou regressão com features
de calendário — com intervalo de confiança explícito" as the V1 Forecast Engine description, and
`backlog.md`'s M4-1 requires every forecast to carry an explicit confidence interval, never
omitted from the UI. `backend/requirements.txt` (checked live before this decision) has no numpy,
scikit-learn, or statsmodels — this codebase has never had a statistical-modeling dependency.
**Decision:** `forecast_monthly_series` (`app/analytics/forecast_engine.py`) is an ordinary least
squares linear trend over the month index, plus an additive month-of-year seasonal offset (the
average residual per calendar month), plus a confidence band of ±1.96×RMSE of the in-sample
residuals (~95%, a heuristic assuming roughly homoscedastic, normal-ish residuals — not a formally
validated prediction interval, and documented as such). It never forecasts with fewer than 6
months of history — no opinion without enough data, the same discipline Fase 6's anomaly
detectors established for their own trailing baselines. `aggregate_annual_forecast` sums the
monthly points and propagates their confidence bands as a root-sum-of-squares (an independence
assumption across months, also documented as a simplification, not a guarantee).
**Why not SARIMA/scikit-learn yet:** (1) it needs a new runtime dependency (statsmodels or
scikit-learn) this codebase has never carried; (2) a fitted ARIMA model's coefficients are
materially harder to audit "why this number" than a plain slope + a handful of seasonal offsets —
a regression from this codebase's own "regra de determinismo" (`architecture.md` §1); (3) most
importantly, no organization in this codebase yet has multi-year audited bill history to validate
a statistical model's actual out-of-sample error against — fitting SARIMA on a handful of
synthetic/early-customer months would overfit and produce a false sense of statistical rigor, the
exact same situation ADR-0009 faced for isolation forest in Fase 6.
**Consequences:** every `forecasts` row's `methodology_version` pins `"linear_seasonal.v1"`, so a
future `v2` (possibly SARIMA-based) can coexist with historical `v1` rows without silently
reinterpreting them. The confidence interval is honest about being a residual-based heuristic, not
a formally derived prediction interval — it should not be read as a calibrated probability.
**Revisit when:** enough real, multi-year audited `energy_bills` history exists per organization
to validate a SARIMA/scikit-learn model's out-of-sample error against this simple baseline — at
that point, add the dependency via its own ADR, run it alongside this engine, and only switch
`methodology_version` once it has been shown to actually be more accurate on live customer data,
not just in theory.
