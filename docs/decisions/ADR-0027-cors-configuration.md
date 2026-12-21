# ADR-0027: CORS is explicitly configured, never wildcard, never implicit

**Status:** Accepted
**Context:** `app/main.py` has never added `CORSMiddleware` (verified live: zero hits for
`CORSMiddleware`/`allow_origins` anywhere in `backend/app`). `frontend/lib/api.ts` calls the API
with `credentials: "include"` on every request, and `docker-compose.yml`'s own topology serves the
frontend on `:3000` and the API on `:8000` as two separate browser origins. A browser refuses a
credentialed cross-origin `fetch` with no `Access-Control-Allow-Origin`/
`Access-Control-Allow-Credentials` response headers before the request body is ever sent — meaning
no real browser session has ever been able to complete a single API call against this stack's own
documented dev topology, discovered while scoping Fase 12's own E2E suite (this phase's own
acceptance criterion: "rodando contra o app real").
**Decision:**
1. `app/main.py` adds Starlette's bundled `CORSMiddleware` (no new dependency) with
   `allow_credentials=True` and an explicit, configurable origin allowlist —
   `Settings.cors_allowed_origins` (comma-separated, env var `VOLTAI_CORS_ALLOWED_ORIGINS`,
   defaulting to `"http://localhost:3000"`, the dev/E2E topology). **Never**
   `allow_origins=["*"]`: browsers reject a wildcard origin combined with credentials outright
   (CORS spec), so that combination would not even work, let alone be a meaningful "fix."
2. Production deploys set `VOLTAI_CORS_ALLOWED_ORIGINS` to the real frontend origin(s)
   (`docs/deployment.md`). A reverse proxy that serves both frontend and backend under one origin
   (no CORS needed at all) remains a valid, even preferable, production topology this ADR does not
   rule out — the middleware is a no-op in that case since the browser never treats the request as
   cross-origin.
**Consequences:** Every existing test that drives the app via an in-process `httpx.AsyncClient`
(every backend integration test) is unaffected — CORS is a browser-enforced policy, never applied
to server-to-server or in-process ASGI calls. Only a real browser (this phase's own new E2E suite)
is affected, and only for the better.
**Revisit when:** a second frontend origin (e.g. a staging domain) needs to be added — extend the
comma-separated list, never switch to a wildcard.
