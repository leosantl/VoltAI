# ADR-0015: Efficiency scoring (priority_score) formula and ease-of-implementation input

**Status:** Accepted
**Context:** `data-model.md` specifies `recommendations.priority_score numeric(6,3)
(determinístico: impacto × confiança × facilidade)` but lists no column anywhere that captures
"facilidade" (ease of implementation) -- no existing table in this codebase records how easy an
intervention is to carry out. `architecture.md` section 7 names "Efficiency Scoring" a V1 motor:
"ranking determinístico de oportunidades por impacto financeiro estimado × confiança × facilidade
de implementação" -- explicitly no ML, no new dependency, mirroring ADR-0009/ADR-0012's precedent.
**Decision:** `app/analytics/efficiency_scoring.py::compute_priority_score` computes
`impacto × confiança × facilidade × 100`, each factor normalized into `[0, 1]`:
- `impacto = min(1, estimated_savings_amount / 5000.00)` -- a documented, revisable "alto
  impacto" reference of R$ 5.000/mês, in the same spirit as ADR-0010's round, memorable
  thresholds.
- `confiança` is the recommendation's own `confidence` field, already `[0, 1]`.
- `facilidade` is one of three fixed weights (`easy=1.0, medium=0.6, hard=0.3`), fed from
  `ease_of_implementation`, a field accepted **only** on the two recommendation-creation request
  bodies (`POST /anomalies/{id}/recommendations`, `POST /recommendations`) -- never a stored
  column on `recommendations`, because `data-model.md` defines none and this codebase has no data
  to back one yet. Its only persisted trace is the `priority_score` value it helped compute at
  creation time, the same "not persisted beyond its computed effect" precedent Fase 7's scenario-
  simulation parameters set.
**Why this specific formula:** every factor is independently bounded to `[0, 1]` before
multiplying, so `priority_score` is always inside `[0, 100]` -- comfortably inside `numeric(6,3)`'s
`±999.999` range, fully recalculable from the recommendation's own stored fields plus the
`ease_of_implementation` value the creator chose (which is itself visible in the creation request/
audit log, even though it has no dedicated column), and trivially hand-verifiable (see this ADR's
companion unit tests for three worked examples).
**Consequences:** two recommendations with identical `estimated_savings_amount`/`confidence` but
different `ease_of_implementation` choices will rank differently, by design -- an easy R$ 1.000/mês
fix can outrank a hard R$ 2.000/mês one. `priority_score` is never recomputed after creation in
this phase (no `PATCH /recommendations/{id}` route exists); a future "re-score" action would need
to either add a stored `ease_of_implementation` column or re-accept it as an input again.
**Revisit when:** enough real customer recommendations exist to validate `IMPACT_REFERENCE_AMOUNT`
against actual deal sizes, or a real product need emerges to persist and later edit
`ease_of_implementation` directly (at which point it graduates from "request-time input" to a real
column, with its own migration).
