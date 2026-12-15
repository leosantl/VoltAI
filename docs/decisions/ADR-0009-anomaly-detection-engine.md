# ADR-0009: Anomaly detection is deterministic statistical rules, run by a sync job function

**Status:** Accepted
**Context:** `architecture.md` §7 lists "regras estatisticas + isolation forest" as the V1 Anomaly
Detection motor, and `backlog.md`'s M3-1 requires every detector to emit `confidence`,
`assumptions`, `data_source_ids`, and to be "testado contra casos sinteticos conhecidos
(precisao/recall minimamente aceitavel documentado)". No RQ worker has ever been wired in this
codebase (ADR-0007), and no tela among the 28 screens asks a user to "run detection now" — telas
13/14 only display already-detected anomalies.
**Decision:** Four detectors (`app/analytics/anomaly_detection.py`), each a pure, DB-free,
trailing-baseline-and-threshold rule over `meter_readings`:
- `detect_spikes` (`spike.v1`): a day's total exceeds the trailing 7-day mean by >=30%.
- `detect_night_consumption` (`night_consumption.v1`): same rule, restricted to night-hour
  readings (site's `operating_hours`, or 00h-04h UTC when absent).
- `detect_drift` (`drift.v1`): the most recent 7-day mean deviates from the prior 7-day mean by
  >=20%, in either direction — a sustained level shift, not a single anomalous day.
- `detect_cross_site_deviation` (`cross_site_deviation.v1`): a site's kWh/m2 deviates from the
  median of same-`type` peers by >=40% (requires >=2 peers; never crosses incompatible `type`s).

Each detector never flags a day/window without enough real history to compute a trailing
baseline — "no opinion" rather than a guessed baseline, the same discipline `period_series.py`
established in Fase 5. Confidence is a simple monotonic heuristic,
`min(0.99, deviation_pct/threshold_pct * 0.5)` — documented as a heuristic, not a calibrated
probability.

`app/jobs/anomaly_detection.py::run_anomaly_detection_for_organization` runs these four
detectors (plus severity/impact/explanation, ADR-0010/0011) against real `meter_readings` through
`tenant_scoped_session`, exactly mirroring ADR-0007's reasoning: no RQ worker exists yet, and the
cost profile of four in-process rule evaluations over one organization's recent readings is
comparable to Fase 3/4's synchronous CSV parsers. `scripts/run_anomaly_detection.py` is a thin
CLI wrapper, exactly mirroring `scripts/seed.py`.
**Why not isolation forest (or any ML) yet:** a model needs a labeled/validated training set this
phase does not have, adds a new runtime dependency (scikit-learn), and would make "why was this
flagged" materially harder to audit than a named threshold rule — a regression from this
codebase's "regra de determinismo" (architecture.md §1), for no proven detection-quality benefit
over the threshold rules above at this stage.
**Precision/recall:** `tests/test_anomaly_detection_precision_recall.py` proves precision =
recall = 1.0 for each detector on its own small, labeled synthetic dataset (a handful of known-
positive days/sites against known-negative ones). This is a deterministic regression safety net
for the exact rule as coded, not a statistically validated real-world accuracy claim — tuning the
thresholds against real customer data is an explicit future product decision, not a regression if
it changes these numbers.
**Consequences:** Every `anomalies` row's `methodology_version` pins the exact rule version that
produced it, so a future `spike.v2` (tighter thresholds, or eventually an ML model) can coexist
with historical `spike.v1` rows without silently reinterpreting them. No HTTP route triggers
detection; it is run as a job function/script, consistent with every other "motor" in this
codebase having no UI-triggered execution yet.
**Revisit when:** (a) enough real customer `meter_readings` history exists to validate or retune
these thresholds against actual false-positive/false-negative rates; (b) isolation forest (or
another model) is justified by a concrete detection-quality gap these rules demonstrably miss;
(c) an RQ worker exists for another reason, at which point this job function is wrapped in a task
instead of invoked by a CLI script, with no change to its own logic.
