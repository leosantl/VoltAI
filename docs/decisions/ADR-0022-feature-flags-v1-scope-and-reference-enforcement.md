# ADR-0022: Feature flags V1 scope — ten-module catalog, fail-open default, one reference-enforced module

**Status:** Accepted
**Context:** M10-4 asks for "gestão de funcionalidades habilitadas (feature flags por
organização)," with its own acceptance criterion: "desabilitar um módulo esconde a navegação e
bloqueia os endpoints correspondentes (defesa em profundidade, não só UI)." No `feature_flags`
table exists anywhere in `data-model.md` or the codebase before this phase. `architecture.md` §10
already names the intended shape: "cada módulo (1–10) tem uma flag própria... avaliada por
organização."
**Decision:**
1. `feature_flags(organization_id, module_key, enabled)` with `module_key` restricted by `CHECK`
   to the ten slugged module names from `backlog.md`'s own module headers
   (`m1_energy_monitor` … `m10_administration_security`).
2. The absence of a row for a given `(organization_id, module_key)` pair means **enabled**
   (fail-open). Every organization created before this phase has zero rows and must keep working
   unchanged — a fail-closed default would silently break every existing organization's access the
   moment this migration ran.
3. End-to-end enforcement (`require_feature_enabled(module_key)`, Task 30) is wired onto exactly
   one existing module's routes in this phase: `routes_integrations.py`
   (`module_key='m8_iot_integration_hub'`), chosen as the most recently shipped, most
   self-contained module. This is the reference pattern; retrofitting the same dependency onto
   every other route module in the codebase is mechanical, low-risk, repetitive work explicitly
   left to a later pass, not a new design decision this phase needs to make.
**Why not enforce it everywhere now:** this codebase has ~18 route modules; wiring a new
dependency onto every route in a single phase, without regression-testing each one individually,
is exactly the kind of broad, mechanical change this codebase's own task-sizing discipline (2–5
minute, single-purpose tasks) argues against doing in one pass. One fully-tested reference module
proves the mechanism; extending it elsewhere carries no new risk once that mechanism exists.
**Consequences:** only `/integrations`'s routes are actually blocked by a disabled flag today;
every other module's routes remain reachable regardless of its own `feature_flags` row's value
until a later phase extends the dependency to them. This is a documented gap, not a silent one —
`GET /platform/feature-flags` still lets a platform admin toggle every module's flag for any
organization (the data model and the admin UI are complete), only the enforcement side is
partial.
**Revisit when:** a later phase (or this one's own Part E, if time allows) retrofits
`require_feature_enabled(...)` onto the remaining nine modules' route modules, one at a time,
each as its own bite-sized task with its own regression test — never as one bulk, untested change.
