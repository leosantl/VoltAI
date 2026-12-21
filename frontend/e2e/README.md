# E2E suite (Playwright)

Runs the 7 critical journeys against the real app (backend + frontend together), never mocked.
See `docs/decisions/ADR-0030-e2e-suite-scope.md` for the full rationale.

## Running locally

Prerequisites: Postgres, Redis and Keycloak running (`docker-compose up -d db redis keycloak`),
migrations + seed applied (`cd backend && alembic upgrade head && python scripts/seed.py`), the
backend running (`cd backend && uvicorn app.main:app --reload`), and the frontend running
(`cd frontend && npm run dev`).

```
cd frontend
npm ci
# This sandbox has Chromium pre-installed at /opt/pw-browsers -- skip the download:
PLAYWRIGHT_BROWSERS_PATH=/opt/pw-browsers npx playwright test
# On a machine without a pre-installed browser, install once first:
#   npx playwright install --with-deps chromium
```

## What each spec covers

- `auth.spec.ts` — journey 1 (login/session boundary). Authenticates via a real Keycloak
  password-grant + `POST /auth/session` (there is no frontend login UI yet — ADR-0030).
- `critical-path.spec.ts` — journeys 2–7 as one connected story: cadastro de unidade/medidor,
  importação e auditoria de fatura, dashboard, criação de integração IoT, recebimento de
  notificação, geração de relatório.

## Known, documented limitations (see `docs/security-review.md` for the full list)

- No real browser login UI exists yet (telas 1/2) — this suite authenticates via API.
- The "notificação" step uses `scripts/run_integration_polling_for_e2e.py`, a CI/E2E-only script
  — the real `scripts/run_integration_polling.py` cannot drive a live integration in this
  environment (ADR-0020).
- The "criação de integração IoT" step never clicks "Ativar" (or "Testar conexão") in the real
  UI: `PATCH/POST /integrations/{id}/activate|test-connection` call a module-level
  `connector_factory` (`app/api/routes_integrations.py`) whose production implementation
  unconditionally raises `NotImplementedError` (ADR-0020 — no real Modbus/MQTT transport exists
  anywhere in this codebase yet). Every backend test of those two routes only exercises them by
  monkeypatching that Python module attribute in-process — not something a Playwright spec
  hitting a real, separate server can do. So the spec only asserts the one outcome achievable
  against the real, unmodified app (creation succeeds, status is `inactive`); the one E2E
  integration row is instead flipped to `active` directly in the database by
  `scripts/run_integration_polling_for_e2e.py` (clearly CI/E2E-only, documented in its own
  module docstring), purely so the notification step's real heartbeat/dedup logic has an
  eligible row to poll. This is a genuine, pre-existing backend limitation (not specific to any
  one sandbox) — it would reproduce identically against any unmodified deployment of this
  backend until a real connector is wired.

## This suite's verification status in the environment it was built in

This suite was built and committed in a sandbox with no working Docker daemon, so no real
Keycloak container could be started here. As a result, the Keycloak-dependent specs
(`global-setup.ts`, `auth.spec.ts`, `critical-path.spec.ts`) were never actually executed
end-to-end in that environment — only in CI (where a real `docker run keycloak` step exists,
see Task 29) can they run for real. What *was* done there instead, for every one of this
suite's `page.getByLabel(...)` / `page.getByRole(...)` / `page.goto(...)` calls: each target
page's real `frontend/app/.../page.tsx` and the component(s) it renders were read directly, and
every selector was cross-checked against that real markup (not against the plan's guess at it).
Several corrections came out of that cross-check (see the git history for
`critical-path.spec.ts` and this file's "Known, documented limitations" section above) — most
notably that `selectOption()` has no `RegExp` overload (fixed to an exact `{ label }` match),
that confirming a freshly-imported bill 409s without a matching `Tariff` row first (a `Tariff` is
now created via the real API before import), and the IoT-activation gap described above.

The one thing that cross-checking source code cannot fully settle without actually running a
browser against the real running app is exact runtime behavior of Playwright's locator-resolution
and `selectOption`/`setInputFiles` interaction timing (e.g. whether `getByRole("row", ...)`'s
computed accessible name truly embeds every cell's text the way assumed, or whether any lazily
client-fetched dropdown option isn't yet populated at the instant `selectOption` is called). That
residual risk was not something a static reading of the `.tsx` source could rule out, and remains
to be confirmed the first time this suite actually runs against a live stack in CI.
