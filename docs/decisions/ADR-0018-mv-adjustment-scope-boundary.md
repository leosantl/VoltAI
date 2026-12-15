# ADR-0018: M6-2's climate/production/occupancy adjustment is manual, optional, and never silently neutral

**Status:** Accepted
**Context:** `architecture.md` section 11 item 3 flags an open ambiguity: "a seção de Measurement
and Verification pede ajuste por clima -- isso requer uma fonte de dados climáticos externa (não
listada nas integrações). Precisa de decisão: qual fonte, e se faz parte da V1 ou de uma fase
posterior." M6-2's own acceptance criterion is explicit about the failure mode to avoid: "ajuste é
opcional por `action_plan`; quando ausente, sistema rotula o resultado como 'não ajustado' em vez
de assumir ajuste neutro silenciosamente."
**Decision:** V1 ships with **no external climate-data integration of any kind.** Adjustment is a
manual, optional, per-`savings_measurements` input: `adjustment_factors` jsonb, shaped
`{"source": "<free text>", "factors": {"clima_pct": "...", "producao_pct": "...",
"ocupacao_pct": "..."}}`. `app/analytics/adjustment_factors.py::apply_adjustment_factors` treats
`None`/`{}` (no `factors` key, or an empty one) as "não ajustado" -- `adjusted_baseline_
consumption` stays `null`, **never** copied from `baseline_consumption`, which would silently
imply a 0% adjustment nobody actually decided on. When factors ARE provided, a non-blank `source`
is mandatory (M6-2's "fonte documentada em texto livre") and any key outside the three recognized
dimensions is rejected outright, never silently ignored. The documented source lives *inside*
`adjustment_factors` jsonb rather than as a new dedicated column, because `data-model.md`'s own
`savings_measurements` column list has exactly one adjustment-related column -- mirroring Fase 8's
own "no invented columns beyond the letter of the schema" discipline.
**Why not even a stub climate API call:** there is no climate-data provider configured in this
codebase at all (confirmed: a live grep of `backend/app` for `inmet`/`noaa`/`weather` returns zero
hits), so a "stub" call would either silently no-op (dishonest -- it would look implemented) or
require picking a provider/credential now, which is the client's decision to make, not an
engineering decision this plan should make unilaterally. This resolves architecture.md's open
question for V1: no external source, manual input only.
**Consequences:** a `savings_measurements` row's adjustment is only as good as the human-entered
`source`/`factors` behind it -- there is no automated cross-check against a real weather/production
record in V1. Tela 19 (Task 30) always renders the literal label (`"ajustado"`/`"não ajustado"`),
never a bare number with the adjustment state implied by formatting alone. Implementation note:
`apply_adjustment_factors`'s "absent means não ajustado" guard only short-circuits on a
genuinely empty/absent input (`None` or `{}`); any dict that carries a `source` or a `factors` key
at all is routed through full validation (non-blank source, at least one recognized factor) and
raises `ValueError` rather than silently falling back to "não ajustado" for a malformed-but-
non-empty input -- the same "never silently neutral" principle this ADR establishes, applied one
level deeper than the headline None/{} case.
**Revisit when:** the client picks and contracts a climate-data provider, at which point this ADR
should be superseded by a new one that defines how an automatically-fetched factor coexists with
(or replaces) this manual path -- never silently, and never without its own documented source
trail (a provider name and a fetch timestamp are themselves a "source," just an automated one).
