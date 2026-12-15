# ADR-0011: Anomaly explanations are template-only in this phase; the LLM fluency layer is unimplemented

**Status:** Accepted
**Context:** `architecture.md` §7 allows an optional, feature-flagged LLM layer that rewrites an
explanation's *phrasing* without ever touching its numbers, and M3-4's acceptance criterion is
"desligar a flag nao altera nenhum numero exibido, so a formatacao da frase." This codebase has no
feature-flag infrastructure anywhere yet — that is M10-4 (Modulo 10, Fase 11).
**Decision:** `explain_anomaly` (Task 16) is the one and only code path that produces
`anomalies.explanation_text`, for every anomaly, always. No `anomaly_llm_explanation_enabled`
setting, no LLM client, no prompt template is added in this phase. M3-4's flag-toggle acceptance
criterion is satisfied vacuously and honestly: there is no flag to toggle, so there is no code path
by which toggling anything could change a displayed number — the invariant holds by the absence of
the feature, not by a guard inside a half-built one.
**Why not add a disabled flag now anyway:** a flag with no implementation behind it is dead code
that invites someone to wire it up incorrectly later without re-reading this ADR, and it would
need to live in `app/config.py` with no corresponding feature to configure — the YAGNI violation
this plan's own instructions explicitly warn against. Documenting the decision here, instead of
encoding a no-op flag, is the more honest and lower-risk choice.
**Consequences:** Every anomaly's explanation is 100% deterministic and auditable from its own
stored fields (`anomaly_type`, `severity`, `period_start`/`period_end`, the deviation inside
`assumptions`, `estimated_impact_amount`) — there is no code path anywhere in this phase that
calls an external LLM for anything anomaly-related.
**Revisit when:** M10-4's feature-flag infrastructure exists. At that point, add a flag (default
OFF) whose only effect is calling an LLM to *rephrase* `explain_anomaly`'s output string — never to
recompute or alter `severity`, `estimated_impact_amount`, `confidence`, or any other stored field
— and add the exact regression test M3-4 asks for ("desligar a flag nao altera nenhum numero").
