# ADR-0026: Reports V1 — two screens, three export libraries, mandatory per-line traceability; benchmarking V1 — exact type match + explicit occupancy profile only

**Status:** Accepted
**Context:** M7-2 asks for "relatórios gerenciais/técnicos/auditoria com export PDF/XLSX/CSV"
across "telas 20–21," with Jornada 5's own acceptance criterion: "todo número do relatório
executivo é rastreável até uma linha em `energy_bills`, `meter_readings` ou
`savings_measurements`." M7-3 asks for benchmarking "apenas unidades com `type` e perfil de
ocupação compatíveis, nunca... sem normalização explícita" — the backlog's own text already names
the exact two conditions this ADR encodes.
**Decision:**
1. Two screens, not three: tela 20 (executive/managerial) and tela 21 (technical + audit,
   selected via a `report_type` query parameter), reusing one `app/reporting/report_builder.py`
   and one set of three exporters for both (Assumption 3).
2. Every `ReportLine` carries `source_table`/`source_ids`; every exporter (CSV/XLSX/PDF) renders
   them as their own column/line, never hidden metadata (Task 22's own tests already assert no
   line is ever constructed with an empty `source_ids`).
3. Export libraries: `openpyxl` (XLSX), `reportlab` (PDF), stdlib `csv` (CSV) — pure-Python,
   no system dependency, the same "no new infra negotiation" precedent ADR-0006 set for file
   storage.
4. Benchmarking (M7-3) compares only sites sharing the exact same `type`, AND only when **both**
   have a non-empty `occupancy_profile` recorded — no numeric normalization across occupancy
   shapes is attempted (`app/analytics/benchmarking.py`, Task 21). A site failing either
   condition is reported in a separate `excluded` list with an explicit reason, never silently
   folded into a group. Within a comparable group, sites are ranked with the highest kWh/m2
   first — surfacing the biggest improvement opportunity at rank 1, not the best performer.
5. M7-3 has no dedicated tela — delivered as a new section on the existing tela 4 (`/portfolio`),
   per Assumption 2's own accounting of `implementation-plan.md`'s 8-tela budget for this phase.
**Why not a fuzzier occupancy match:** `occupancy_profile` is a free-form jsonb column with no
shared shape across site types (`data-model.md` never defines one) — any numeric
cross-type/cross-shape normalization this phase invented would be an unreviewed guess at exactly
the kind of comparison the backlog's own wording warns against ("nunca uma loja com um hospital
sem normalização explícita").
**Consequences:** two sites of the same `type` with genuinely different occupancy densities
(e.g. a 24h flagship store vs. a small weekday-only outlet, both `type='retail'`) are still
compared today, since "has an occupancy_profile recorded" is the only check, not "has a similar
one" — an honest, narrower-than-ideal V1, not a false precision this plan cannot actually back up.
**Revisit when:** the client defines a canonical occupancy-normalization formula (e.g.
kWh per occupant-hour) across site types — at that point, `compare_comparable_sites` gains an
additional, explicit normalization step, still excluding (never guessing for) any site that
cannot be normalized.
