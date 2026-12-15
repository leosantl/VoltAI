# ADR-0019: M6-3's estimated→verified transition, its "sufficient time" rule, and the verification job's execution model

**Status:** Accepted
**Context:** M5-3's own acceptance criterion (Fase 8) names this exact gap: "comparação só é
exibida como 'verificada' após processo do Módulo 6." ADR-0016 (Fase 8) closed its own scope by
promising to revisit: "no código de uma fase futura [não deve] relabel *this* phase's own computed
value 'verificado' without having actually run the M&V process on it." Fase 8's own live label
constant is `ESTIMATED_NOT_VERIFIED_LABEL = "estimado, não confirmado"` (a deliberate deviation
from that plan's first-drafted text, documented in ADR-0016 itself, because "não verificado" still
textually contains "verificad"). M6-3 asks for: "cálculo de economia estimada (imediato,
determinístico a partir da baseline) vs. verificada (após período de comparação pós-intervenção,
com ajustes quando aplicável)."
**Decision:**
1. A `savings_measurements` row is created once, by `POST /action-plans/{id}/savings-measurements`
   (Task 22), the moment a `completed` action plan has at least one audited bill in its fixed
   3-calendar-month post-intervention window (Assumption 8/9) -- `savings_type = "estimated"`,
   `verified_savings = null`. This is the "imediato, determinístico" half: no waiting for the full
   window to mature, just real (if possibly incomplete) post-intervention data.
2. The SAME row is later updated **in place** -- never duplicated into a second row -- by
   `app/jobs/savings_verification.py::verify_eligible_savings_measurements_for_organization`
   (Task 15), which re-sums the row's own already-fixed `[period_start, period_end)` window (now
   presumably fully billed) and sets `actual_consumption`, `verified_savings`, and
   `savings_type = "verified"`. `data-model.md`'s own column list -- one `estimated_savings`
   column and one `verified_savings` column, both on a single row -- is itself the evidence this
   is meant to be one row's lifecycle, not two parallel measurements.
3. "Sufficient time" (M6-3's own wording) is `app/analytics/savings_calculation.py::
   VERIFICATION_ELIGIBILITY_DAYS = 90`, measured from `action_plans.completed_at` to "now" --
   deliberately chosen to match the measurement window's own 3-month length, so that by the time a
   row is checked for eligibility its fixed window has, in the ordinary case, already fully
   elapsed. A documented, revisable round number (ADR-0010/ADR-0016 philosophy), not a
   statistically fitted one.
4. The verification job is a synchronous function invoked by a thin CLI wrapper
   (`scripts/run_savings_verification_check.py`), **never an HTTP route, never an RQ task** --
   mirroring ADR-0007/Fase 6/7/8's execution-model reasoning exactly: no tela asks for "verificar
   agora," and `rq` is still unwired in this codebase (confirmed live, the same check every prior
   phase has made). Idempotent by construction, the same mechanism Fase 8's overdue job already
   established: the job's own query is `savings_type = 'estimated' AND action_plans.completed_at
   <= now - 90 days`; the instant a row's `savings_type` flips to `'verified'` inside a run, it no
   longer matches that same query on a later run -- no separate existence check needed.
5. Tela 19 (Task 30) renders `estimated_savings` and `verified_savings` as two always-separately-
   labeled figures, **never summed into one aggregate number** (M6-3's own acceptance criterion).
   A measurement still `savings_type == "estimated"` is labeled with Fase 8's own live string,
   `"estimado, não confirmado"` (reused verbatim, per this plan's Assumption 1) -- this phase never
   introduces a *second*, different "not yet confirmed" phrase. The literal word "verificado" (or
   "verificada") appears in this codebase, for the first time ever, only once a row has actually
   gone through this job and reads `savings_type == "verified"`.
**Why one evolving row, not two:** a second, append-only "verified measurement" row (mirroring
`baselines`' own append-only design) was considered and rejected -- `data-model.md`'s schema was
already fixed with one `verified_savings` column coexisting with `estimated_savings` on the same
row, and `savings_measurements` has no versioning requirement analogous to M6-1's explicit "baseline
nunca sobrescrita" rule; M6-3 only requires that the two *numbers* never be confused with each
other, which labeling (not a second row) already guarantees.
**Consequences:** a `savings_measurements` row's `period_start`/`period_end` are permanent once set
(Assumption 9) -- if an org wants a *different* measurement window for the same action plan, that
requires a new `action_plans` row (via cancel-and-replan, Fase 8) with its own fresh baseline and
measurement, not a mutation of the existing window. A plan whose post-intervention consumption
never gets audited (bills stuck in `imported`/`under_review` past the 90-day mark) simply never
becomes eligible — it stays `"estimated"` indefinitely, which is the correct, honest outcome (no
fabricated verification).
**Revisit when:** real customer M&V cycles show 90 days/3 months is too short or too long for this
customer base's typical billing cadence, or a genuine need emerges for a *second* measurement
window on the same plan (at which point a dedicated new-row-per-attempt design, closer to
`baselines`' own append-only shape, should be reconsidered instead of further overloading one row).
