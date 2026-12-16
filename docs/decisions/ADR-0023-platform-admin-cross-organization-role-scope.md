# ADR-0023: M10-3's cross-organization read uses a second, narrowly-scoped BYPASSRLS role

**Status:** Accepted
**Context:** ADR-0004 (Fase 2) already named the exact future need: "a platform-level
'superadmin' role genuinely needs legitimate cross-org reads (M10-3); that should get its own
narrowly-scoped role, not reuse of `voltai`/table ownership." M10-3's own acceptance criterion:
"nenhum papel de organização cliente consegue ver dados de outra organização a partir desta
tela."
**Decision:**
1. A new PostgreSQL role, `voltai_platform`, created with `BYPASSRLS` (migration `0059`), used by
   exactly one new session factory, `platform_scoped_session()` (`app/db.py`), which in turn is
   used by exactly one route module, `routes_platform.py`. Every other route in the codebase
   continues to use `tenant_scoped_session`/`get_db_for_session` (`voltai_app`, `NOBYPASSRLS`),
   completely unchanged.
2. A new system role, `platform_admin` (`organization_id IS NULL`), granted exactly
   `platform.read` and `platform.manage` — no client permission at all. This is checked by the
   exact same `require_permission(...)` dependency every other route already uses; no new
   authorization mechanism is introduced.
3. A dedicated "VoltAI Platform" organization (`organizations.is_platform = true`) holds every
   `platform_admin` membership, so the existing login flow (`POST /auth/session`'s own "resolve
   the user's first active membership" logic) needs zero changes to put a platform-staff user's
   session into the platform organization's context.
**Why not widen every RLS policy instead:** adding an `OR current_user = 'voltai_platform'`
clause to ~20 existing RLS policies would be far more invasive (one migration per table) and
harder to audit at a glance than a single, dedicated role with one well-known attribute
(`BYPASSRLS`) used from exactly one code path.
**Consequences:** a bug in `routes_platform.py` is the only way a cross-organization leak could
ever happen through this mechanism — that module must stay small and reviewed carefully.
`voltai_platform` has the same blanket `SELECT/INSERT/UPDATE/DELETE` grants as `voltai_app`
(mirroring migration `0007`'s own shape); it is the application layer (`platform_admin`'s narrow
permission set, `routes_platform.py`'s own small surface), not a narrower `GRANT`, that bounds
what this role is actually used for.
**Revisit when:** the client needs more than one platform-staff role (e.g. "billing support" vs
"full platform admin") — split `platform.read`/`platform.manage` into a finer-grained catalog at
that point, following `integrations.read`/`integrations.manage`'s own read/manage split
precedent.
