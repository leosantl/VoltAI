# ADR-0030: E2E auth via real Keycloak login, one dedicated org, one serial critical-path spec

**Status:** Accepted
**Context:** The frontend has no login UI (`app/page.tsx` is still the Fase-2 placeholder; no
`/login` route exists — a pre-existing gap, see `docs/security-review.md` §10). The only two
Keycloak-authenticated users this codebase has ever defined are `admin@demo.voltai.local`
(`"VoltAI Demo Org"`) and the platform-admin user — reusing either for E2E would either violate
this project's own "never mutate the shared demo org" convention or run E2E as a platform-staff
user with zero client permissions (ADR-0023's own deliberate restriction). Separately,
`scripts/run_integration_polling.py`'s default connector factory always raises
`NotImplementedError` for an active integration (ADR-0020) — it cannot be used to produce a real
`integration_down` notification in this environment.
**Decision:**
1. The E2E suite authenticates exactly the way `test_login_keycloak_live.py` already proves this
   backend supports: a real Keycloak password-grant token request, then a real
   `POST /auth/session` call, using Playwright's `APIRequestContext` + `storageState()` (the
   officially documented Playwright pattern for API-driven login) — never a fabricated cookie,
   never a backend-only test shortcut. The frontend's own missing login UI means this is an API
   step, not a browser step; this is named explicitly, not silently worked around.
2. A new, dedicated Keycloak user (`e2e@voltai.local`) and a new, dedicated organization
   (`"VoltAI E2E Org"`, seeded by `seed_e2e_org`, one `org_admin` membership) are used — never
   `"VoltAI Demo Org"`. Every spec that creates data suffixes entity names with a run-unique token
   and scopes its own assertions to that entity, mirroring `TENANCY_ISOLATION_CHECKLIST.md`'s own
   documented remedy for shared-org test pollution, applied at the E2E layer.
3. One role (`org_admin`) is used for every flow. E2E's job is smoke confidence across the 7
   critical journeys working together for real, not RBAC permutation — that remains the backend
   integration suite's job (Fase 11's own consolidated sweep).
4. The "notificação" journey step uses a new, clearly-labeled, **CI/E2E-only**,
   **never used in production**, script (`scripts/run_integration_polling_for_e2e.py`) that calls
   the real `poll_integrations_for_organization` with a fake connector returning zero readings —
   exercising 100% real heartbeat/notification logic, faking only the one piece of infrastructure
   (a live Modbus/MQTT client) ADR-0020 never built.
5. The suite is one serial spec (`critical-path.spec.ts`) for 6 of the 7 journeys (they chain
   naturally: site → meter → bill → dashboard → integration → notification → report) plus one
   standalone spec (`auth.spec.ts`) for the 7th (login/session-boundary), which needs no prior
   state.
**Consequences:** E2E CI runs need a real Keycloak container (a new `docker run` step, since
GitHub Actions' `services:` block cannot pass `start-dev --import-realm` to the image). A failure
in `auth.spec.ts`'s unauthenticated-request assertion would also catch a CORS regression (ADR-0027)
indirectly, since both exercise the same cross-origin request path.
**Revisit when:** the frontend ships telas 1/2 (a real login UI) — `auth.spec.ts`'s API-driven
login step is replaced with a real browser login flow at that point, not before.
