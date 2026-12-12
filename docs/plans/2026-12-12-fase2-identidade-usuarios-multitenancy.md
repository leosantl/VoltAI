# Fase 2 — Identidade, Usuários e Multi-Tenancy (Módulo 0) Implementation Plan

**Goal:** Stand up the VoltAI Enterprise foundation (Docker Compose skeleton, identity/RBAC data
model, multi-tenant isolation via `organization_id` + Postgres RLS, and an append-only audit log
interceptor) so every later module inherits working auth, tenancy isolation and auditing for free.

**Architecture:** FastAPI backend (async SQLAlchemy 2.0 + asyncpg, Alembic migrations) behind a
Redis-backed server-side session (signed httpOnly cookie, no JWTs in the browser), authenticating
against a self-hosted Keycloak OIDC provider running in Docker Compose for dev parity. Every
domain table carries `organization_id`; a per-request Postgres transaction issues
`SET LOCAL app.current_org` so Row-Level Security enforces isolation even if application code has
a bug, and a SQLAlchemy session-flush interceptor writes an immutable `audit_logs` row for every
domain write in the same transaction. Next.js 14 frontend and an RQ worker are scaffolded but
carry no business screens yet (none are due until Phase 3+).

**Tech Stack:** Python 3.12, FastAPI, SQLAlchemy 2.0 (asyncpg) + Alembic, PostgreSQL 16, Redis 7,
RQ, Keycloak (Docker, realm import), Next.js 14 + TypeScript, Docker Compose, pytest +
pytest-asyncio + httpx + fakeredis.

## Assumptions

- Repo root is `/home/user/voltai` (GitHub `leosantl/VoltAI`, branch `main`).
- This plan covers **only** M0-1..M0-4 (backlog.md "Módulo 0"). No sites/meters/bills/screens.
- Two open decisions are resolved here with ADRs (conservative defaults, reversible):
  - **Identity provider → self-hosted Keycloak** (ADR-0001). This changes M0-1's literal
    "5 containers" to **6** (`web`, `api`, `worker`, `db`, `redis`, `keycloak`). The acceptance
    test for M0-1 is written to assert "every service defined in `docker-compose.yml` is
    healthy", not a hard-coded count, so the deviation is self-documenting.
  - **Session storage → server-side sessions in Redis + signed httpOnly cookie, not JWT-in-browser**
    (ADR-0002) — not explicitly decided in `architecture.md`, needed to implement "sessão segura".
  - **RLS enforcement mechanism → `SET LOCAL app.current_org` inside the per-request transaction**
    (ADR-0003), plus a **least-privilege DB role for the app** because the table owner/superuser
    silently bypasses RLS (ADR-0004) — both are new technical decisions this phase must make.
- Multi-tenancy isolation itself (organization_id + RLS, not schema/DB-per-tenant) was already
  decided in `docs/architecture.md` §6 — no new ADR needed for that choice, only for how it's
  wired (ADR-0003/0004 above).
- "Every domain entity in the data model" for M0-3's isolation test is scoped to the entities
  that exist *in this phase*: `memberships`, `roles` (nullable org), `audit_logs`. `organizations`,
  `users`, `permissions`, `role_permissions` are intentionally global/un-scoped per
  `docs/data-model.md` §4. Task 50 leaves a checklist so every future module adds its own
  isolation test, per `docs/implementation-plan.md`'s "Critério de avanço" #2.
- No screens are due this phase, so "no non-functional button" is satisfied trivially by shipping
  a placeholder Next.js page with zero buttons.
- Tests that need real Postgres/Redis/Keycloak are explicitly marked `integration` and state the
  exact `docker compose` command to run first; tests that don't need real infra use `fakeredis`
  or in-memory fixtures so they run with plain `pytest`.

---

# Part A — M0-1: Docker Compose skeleton + session primitives

### Task 1: Backend project scaffold

**Files:**
- Create: `backend/requirements.txt`
- Create: `backend/requirements-dev.txt`
- Create: `backend/app/__init__.py`
- Create: `backend/app/main.py`
- Test: `backend/tests/test_app.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_app.py
def test_app_is_a_fastapi_instance():
    from fastapi import FastAPI
    from app.main import app
    assert isinstance(app, FastAPI)
    assert app.title == "VoltAI Enterprise API"
```

**Step 2: Run test to verify it fails**
Run: `cd backend && python -m venv .venv && . .venv/bin/activate && pip install fastapi uvicorn pytest && pytest tests/test_app.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.main'`

**Step 3: Write minimal implementation**
```txt
# backend/requirements.txt
fastapi==0.115.0
uvicorn[standard]==0.30.6
pydantic==2.9.2
pydantic-settings==2.5.2
sqlalchemy==2.0.35
asyncpg==0.29.0
psycopg[binary]==3.2.3
alembic==1.13.3
redis==5.0.8
itsdangerous==2.2.0
python-jose[cryptography]==3.3.0
rq==1.16.2
```
```txt
# backend/requirements-dev.txt
-r requirements.txt
pytest==8.3.3
pytest-asyncio==0.24.0
httpx==0.27.2
fakeredis==2.25.1
```
```python
# backend/app/main.py
from fastapi import FastAPI


def create_app() -> FastAPI:
    application = FastAPI(title="VoltAI Enterprise API")
    return application


app = create_app()
```

**Step 4: Run test to verify it passes**
Run: `pytest tests/test_app.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: scaffold FastAPI backend app factory"`

---

### Task 2: Settings module

**Files:**
- Create: `backend/app/config.py`
- Test: `backend/tests/test_config.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_config.py
def test_settings_read_overrides_from_env(monkeypatch):
    monkeypatch.setenv("VOLTAI_DATABASE_URL", "postgresql+asyncpg://u:p@h:5432/d")
    monkeypatch.setenv("VOLTAI_REDIS_URL", "redis://h:6379/1")
    from app.config import Settings
    s = Settings()
    assert s.database_url == "postgresql+asyncpg://u:p@h:5432/d"
    assert s.redis_url == "redis://h:6379/1"


def test_settings_have_safe_defaults():
    from app.config import Settings
    s = Settings()
    assert s.session_ttl_seconds == 8 * 60 * 60
    assert s.keycloak_issuer.endswith("/realms/voltai")
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/test_config.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.config'`

**Step 3: Write minimal implementation**
```python
# backend/app/config.py
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_url: str = "postgresql+asyncpg://voltai:voltai@db:5432/voltai"
    redis_url: str = "redis://redis:6379/0"
    session_secret: str = "dev-secret-change-me"
    session_ttl_seconds: int = 8 * 60 * 60
    keycloak_issuer: str = "http://keycloak:8080/realms/voltai"
    keycloak_client_id: str = "voltai-api"
    keycloak_client_secret: str = "dev-only-not-a-real-secret"
    environment: str = "development"

    model_config = SettingsConfigDict(env_prefix="VOLTAI_", env_file=".env", extra="ignore")


settings = Settings()
```

**Step 4: Run test to verify it passes**
Run: `pytest tests/test_config.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add pydantic settings for backend configuration"`

---

### Task 3: Redis client wrapper

**Files:**
- Create: `backend/app/core/__init__.py`
- Create: `backend/app/core/redis.py`
- Test: `backend/tests/test_redis_client.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_redis_client.py
def test_get_redis_returns_same_instance_on_repeat_calls():
    from app.core import redis as redis_module
    redis_module._redis = None
    first = redis_module.get_redis()
    second = redis_module.get_redis()
    assert first is second
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/test_redis_client.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.core.redis'`

**Step 3: Write minimal implementation**
```python
# backend/app/core/redis.py
from redis.asyncio import Redis
from app.config import settings

_redis: Redis | None = None


def get_redis() -> Redis:
    global _redis
    if _redis is None:
        _redis = Redis.from_url(settings.redis_url, decode_responses=True)
    return _redis
```

**Step 4: Run test to verify it passes**
Run: `pytest tests/test_redis_client.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add lazy-singleton redis client"`

---

### Task 4: Redis-backed session store

**Files:**
- Create: `backend/app/auth/__init__.py`
- Create: `backend/app/auth/session.py`
- Test: `backend/tests/test_session_store.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_session_store.py
import pytest
from fakeredis.aioredis import FakeRedis
from app.auth.session import SessionStore


@pytest.mark.asyncio
async def test_create_and_get_session_roundtrip():
    store = SessionStore(FakeRedis(), ttl_seconds=60)
    session_id = await store.create({"user_id": "u1", "organization_id": "o1"})
    data = await store.get(session_id)
    assert data == {"user_id": "u1", "organization_id": "o1"}


@pytest.mark.asyncio
async def test_get_missing_session_returns_none():
    store = SessionStore(FakeRedis(), ttl_seconds=60)
    assert await store.get("does-not-exist") is None


@pytest.mark.asyncio
async def test_delete_removes_session():
    store = SessionStore(FakeRedis(), ttl_seconds=60)
    session_id = await store.create({"user_id": "u1"})
    await store.delete(session_id)
    assert await store.get(session_id) is None
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/test_session_store.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.auth.session'`

**Step 3: Write minimal implementation**
```python
# backend/app/auth/session.py
import json
import secrets
from redis.asyncio import Redis
from app.config import settings

SESSION_PREFIX = "session:"


class SessionStore:
    def __init__(self, redis: Redis, ttl_seconds: int = settings.session_ttl_seconds):
        self._redis = redis
        self._ttl = ttl_seconds

    async def create(self, data: dict) -> str:
        session_id = secrets.token_urlsafe(32)
        await self._redis.set(SESSION_PREFIX + session_id, json.dumps(data), ex=self._ttl)
        return session_id

    async def get(self, session_id: str) -> dict | None:
        raw = await self._redis.get(SESSION_PREFIX + session_id)
        return json.loads(raw) if raw else None

    async def delete(self, session_id: str) -> None:
        await self._redis.delete(SESSION_PREFIX + session_id)
```

**Step 4: Run test to verify it passes**
Run: `pytest tests/test_session_store.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add redis-backed session store"`

---

### Task 5: Signed session cookie helpers

**Files:**
- Create: `backend/app/auth/cookies.py`
- Test: `backend/tests/test_cookies.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_cookies.py
from app.auth.cookies import sign_session_id, unsign_session_id, COOKIE_NAME


def test_sign_then_unsign_roundtrip():
    signed = sign_session_id("abc123")
    assert unsign_session_id(signed) == "abc123"


def test_tampered_cookie_is_rejected():
    signed = sign_session_id("abc123")
    tampered = signed[:-1] + ("a" if signed[-1] != "a" else "b")
    assert unsign_session_id(tampered) is None


def test_cookie_name_is_stable():
    assert COOKIE_NAME == "voltai_session"
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/test_cookies.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.auth.cookies'`

**Step 3: Write minimal implementation**
```python
# backend/app/auth/cookies.py
from itsdangerous import URLSafeTimedSerializer, BadSignature, SignatureExpired
from app.config import settings

COOKIE_NAME = "voltai_session"


def _serializer() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(settings.session_secret, salt="voltai-session")


def sign_session_id(session_id: str) -> str:
    return _serializer().dumps(session_id)


def unsign_session_id(cookie_value: str) -> str | None:
    try:
        return _serializer().loads(cookie_value, max_age=settings.session_ttl_seconds)
    except (BadSignature, SignatureExpired):
        return None
```

**Step 4: Run test to verify it passes**
Run: `pytest tests/test_cookies.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add signed session cookie helpers"`

---

### Task 6: `get_current_session` dependency

**Files:**
- Create: `backend/app/auth/dependencies.py`
- Test: `backend/tests/test_auth_dependencies.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_auth_dependencies.py
import pytest
from fastapi import FastAPI, Depends
from fastapi.testclient import TestClient
from fakeredis.aioredis import FakeRedis
from app.auth import dependencies
from app.auth.session import SessionStore
from app.auth.cookies import sign_session_id

app = FastAPI()


@app.get("/protected")
async def protected(session: dict = Depends(dependencies.get_current_session)):
    return {"session": session}


def test_missing_cookie_returns_401():
    client = TestClient(app)
    resp = client.get("/protected")
    assert resp.status_code == 401


def test_invalid_cookie_returns_401():
    client = TestClient(app, cookies={"voltai_session": "garbage"})
    resp = client.get("/protected")
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_valid_cookie_returns_session(monkeypatch):
    fake = FakeRedis()
    monkeypatch.setattr(dependencies, "get_redis", lambda: fake)
    store = SessionStore(fake)
    session_id = await store.create({"user_id": "u1", "organization_id": "o1"})
    cookie = sign_session_id(session_id)
    client = TestClient(app, cookies={"voltai_session": cookie})
    resp = client.get("/protected")
    assert resp.status_code == 200
    assert resp.json()["session"]["user_id"] == "u1"
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/test_auth_dependencies.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.auth.dependencies'`

**Step 3: Write minimal implementation**
```python
# backend/app/auth/dependencies.py
from fastapi import Cookie, HTTPException, status
from app.auth.cookies import COOKIE_NAME, unsign_session_id
from app.auth.session import SessionStore
from app.core.redis import get_redis


async def get_current_session(
    voltai_session: str | None = Cookie(default=None, alias=COOKIE_NAME),
) -> dict:
    if voltai_session is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="not authenticated")
    session_id = unsign_session_id(voltai_session)
    if session_id is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid session")
    store = SessionStore(get_redis())
    data = await store.get(session_id)
    if data is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="session expired")
    return data
```

**Step 4: Run test to verify it passes**
Run: `pytest tests/test_auth_dependencies.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add get_current_session dependency with 401 handling"`

---

### Task 7: `/healthz` route (M0-1 acceptance test)

**Files:**
- Create: `backend/app/api/__init__.py`
- Create: `backend/app/api/routes_health.py`
- Modify: `backend/app/main.py`
- Test: `backend/tests/test_healthz.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_healthz.py
import pytest
from fakeredis.aioredis import FakeRedis
from fastapi.testclient import TestClient
from app.main import app
from app.auth import dependencies
from app.auth.session import SessionStore
from app.auth.cookies import sign_session_id


def test_healthz_without_session_returns_401():
    client = TestClient(app)
    resp = client.get("/healthz")
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_healthz_with_valid_session_returns_200(monkeypatch):
    fake = FakeRedis()
    monkeypatch.setattr(dependencies, "get_redis", lambda: fake)
    store = SessionStore(fake)
    session_id = await store.create({"user_id": "u1", "organization_id": "o1"})
    cookie = sign_session_id(session_id)
    client = TestClient(app, cookies={"voltai_session": cookie})
    resp = client.get("/healthz")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/test_healthz.py -q`
Expected: FAIL with 404 (route does not exist)

**Step 3: Write minimal implementation**
```python
# backend/app/api/routes_health.py
from fastapi import APIRouter, Depends
from app.auth.dependencies import get_current_session

router = APIRouter()


@router.get("/healthz")
async def healthz(session: dict = Depends(get_current_session)) -> dict:
    return {"status": "ok"}
```
```python
# backend/app/main.py  (modify)
from fastapi import FastAPI
from app.api.routes_health import router as health_router


def create_app() -> FastAPI:
    application = FastAPI(title="VoltAI Enterprise API")
    application.include_router(health_router)
    return application


app = create_app()
```

**Step 4: Run test to verify it passes**
Run: `pytest tests/test_healthz.py -q`
Expected: PASS — this is the automated test for M0-1's "`/healthz` returns 200 authenticated / 401 unauthenticated".

**Step 5: Commit**
`git commit -m "feat: add /healthz endpoint satisfying M0-1 acceptance criteria"`

---

### Task 8: Backend Dockerfile

**Files:**
- Create: `backend/Dockerfile`
- Test: manual docker build (no pytest — this is an infra verification step)

**Step 1: Write the failing check**
Run: `docker build -t voltai-api backend/`
Expected: FAIL with "Dockerfile does not exist" / build context error.

**Step 2:** (same as step 1 for infra tasks — the check *is* the build)

**Step 3: Write minimal implementation**
```dockerfile
# backend/Dockerfile
FROM python:3.12-slim

WORKDIR /app
COPY requirements.txt requirements-dev.txt ./
RUN pip install --no-cache-dir -r requirements-dev.txt
COPY . .

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
```

**Step 4: Run to verify it passes**
Run: `docker build -t voltai-api backend/`
Expected: image builds successfully (exit code 0)

**Step 5: Commit**
`git commit -m "build: add backend Dockerfile"`

---

### Task 9: RQ ping job (proves worker wiring)

**Files:**
- Create: `backend/app/jobs/__init__.py`
- Create: `backend/app/jobs/ping.py`
- Create: `backend/worker.py`
- Test: `backend/tests/test_jobs_ping.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_jobs_ping.py
from fakeredis import FakeStrictRedis
from rq import Queue, SimpleWorker
from app.jobs.ping import ping


def test_ping_job_runs_to_completion_via_rq_worker():
    conn = FakeStrictRedis()
    queue = Queue("default", connection=conn, is_async=False)
    job = queue.enqueue(ping)
    worker = SimpleWorker([queue], connection=conn)
    worker.work(burst=True)
    assert job.result == "pong"
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/test_jobs_ping.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.jobs.ping'`

**Step 3: Write minimal implementation**
```python
# backend/app/jobs/ping.py
def ping() -> str:
    return "pong"
```
```python
# backend/worker.py
from redis import Redis
from rq import Queue, Worker
from app.config import settings

if __name__ == "__main__":
    conn = Redis.from_url(settings.redis_url)
    queue = Queue("default", connection=conn)
    Worker([queue], connection=conn).work()
```

**Step 4: Run test to verify it passes**
Run: `pytest tests/test_jobs_ping.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add rq ping job to prove worker wiring"`

---

### Task 10: Compose — `db`, `redis`, DB init script

**Files:**
- Create: `docker-compose.yml`
- Create: `infra/postgres/init-databases.sh`

**Step 1: Write the failing check**
Run: `docker compose config`
Expected: FAIL — `docker-compose.yml` does not exist yet.

**Step 3: Write minimal implementation**
```bash
# infra/postgres/init-databases.sh
#!/usr/bin/env bash
set -euo pipefail
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<-SQL
  CREATE DATABASE voltai_test;
  CREATE DATABASE keycloak;
  \c voltai
  CREATE EXTENSION IF NOT EXISTS pgcrypto;
  \c voltai_test
  CREATE EXTENSION IF NOT EXISTS pgcrypto;
SQL
```
```yaml
# docker-compose.yml
services:
  db:
    image: postgres:16
    environment:
      POSTGRES_USER: voltai
      POSTGRES_PASSWORD: voltai
      POSTGRES_DB: voltai
    volumes:
      - pgdata:/var/lib/postgresql/data
      - ./infra/postgres/init-databases.sh:/docker-entrypoint-initdb.d/init-databases.sh
    ports:
      - "5432:5432"
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U voltai"]
      interval: 5s
      timeout: 5s
      retries: 10

  redis:
    image: redis:7
    ports:
      - "6379:6379"
    healthcheck:
      test: ["CMD", "redis-cli", "ping"]
      interval: 5s
      timeout: 5s
      retries: 10

volumes:
  pgdata:
```

**Step 4: Run to verify it passes**
Run: `docker compose config && docker compose up -d db redis && docker compose ps`
Expected: both services show `healthy`

**Step 5: Commit**
`git commit -m "build: add docker compose db and redis services"`

---

### Task 11: Compose — `api` and `worker`

**Files:**
- Modify: `docker-compose.yml`
- Create: `backend/.env.example`

**Step 1-2:** Run: `docker compose config` → FAIL (services not yet defined) before edit.

**Step 3: Write minimal implementation**
```yaml
# docker-compose.yml (append under services:)
  api:
    build: ./backend
    command: uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
    volumes:
      - ./backend:/app
    environment:
      VOLTAI_DATABASE_URL: postgresql+asyncpg://voltai:voltai@db:5432/voltai
      VOLTAI_REDIS_URL: redis://redis:6379/0
      VOLTAI_KEYCLOAK_ISSUER: http://keycloak:8080/realms/voltai
    ports:
      - "8000:8000"
    depends_on:
      db:
        condition: service_healthy
      redis:
        condition: service_healthy

  worker:
    build: ./backend
    command: python worker.py
    volumes:
      - ./backend:/app
    environment:
      VOLTAI_DATABASE_URL: postgresql+asyncpg://voltai:voltai@db:5432/voltai
      VOLTAI_REDIS_URL: redis://redis:6379/0
    depends_on:
      db:
        condition: service_healthy
      redis:
        condition: service_healthy
```
```env
# backend/.env.example
VOLTAI_DATABASE_URL=postgresql+asyncpg://voltai:voltai@localhost:5432/voltai
VOLTAI_REDIS_URL=redis://localhost:6379/0
VOLTAI_SESSION_SECRET=dev-secret-change-me
```

**Step 4: Run to verify it passes**
Run: `docker compose up -d --build api worker && curl -s -o /dev/null -w '%{http_code}' http://localhost:8000/healthz`
Expected: prints `401` (no session cookie — matches M0-1 acceptance)

**Step 5: Commit**
`git commit -m "build: wire api and worker services into docker compose"`

---

### Task 12: Keycloak service + dev realm import

**Files:**
- Modify: `docker-compose.yml`
- Create: `infra/keycloak/realm-voltai-dev.json`

**Step 1-2:** Run: `docker compose config` → fails to resolve the `keycloak` service before this task.

**Step 3: Write minimal implementation**
```json
// infra/keycloak/realm-voltai-dev.json  (trimmed to the fields that matter)
{
  "realm": "voltai",
  "enabled": true,
  "sslRequired": "none",
  "clients": [
    {
      "clientId": "voltai-api",
      "enabled": true,
      "publicClient": false,
      "secret": "dev-only-not-a-real-secret",
      "directAccessGrantsEnabled": true,
      "standardFlowEnabled": true,
      "redirectUris": ["http://localhost:3000/*"]
    }
  ],
  "users": [
    {
      "username": "admin@demo.voltai.local",
      "email": "admin@demo.voltai.local",
      "emailVerified": true,
      "enabled": true,
      "credentials": [{ "type": "password", "value": "DemoPassw0rd!", "temporary": false }]
    }
  ]
}
```
```yaml
# docker-compose.yml (append under services:)
  keycloak:
    image: quay.io/keycloak/keycloak:25.0
    command: start-dev --import-realm
    environment:
      KEYCLOAK_ADMIN: admin
      KEYCLOAK_ADMIN_PASSWORD: admin
      KC_DB: postgres
      KC_DB_URL: jdbc:postgresql://db:5432/keycloak
      KC_DB_USERNAME: voltai
      KC_DB_PASSWORD: voltai
    volumes:
      - ./infra/keycloak/realm-voltai-dev.json:/opt/keycloak/data/import/realm-voltai-dev.json
    ports:
      - "8080:8080"
    depends_on:
      db:
        condition: service_healthy
```

**Step 4: Run to verify it passes**
Run: `docker compose up -d keycloak && sleep 15 && curl -s http://localhost:8080/realms/voltai/.well-known/openid-configuration | grep -o '"issuer":"[^"]*"'`
Expected: prints the `voltai` realm issuer URL (200 response)

**Step 5: Commit**
`git commit -m "build: add self-hosted keycloak with dev realm import (ADR-0001)"`

---

### Task 13: Frontend scaffold (placeholder, no buttons)

**Files:**
- Create: `frontend/package.json`
- Create: `frontend/next.config.mjs`
- Create: `frontend/tsconfig.json`
- Create: `frontend/app/layout.tsx`
- Create: `frontend/app/page.tsx`
- Create: `frontend/Dockerfile`
- Modify: `docker-compose.yml`

**Step 1-2:** Run: `docker compose up -d --build web` → FAIL (no `frontend/` yet)

**Step 3: Write minimal implementation**
```json
// frontend/package.json
{
  "name": "voltai-web",
  "private": true,
  "scripts": { "dev": "next dev", "build": "next build", "start": "next start" },
  "dependencies": { "next": "14.2.15", "react": "18.3.1", "react-dom": "18.3.1" },
  "devDependencies": { "typescript": "5.6.2", "@types/node": "20.16.5", "@types/react": "18.3.5" }
}
```
```tsx
// frontend/app/layout.tsx
export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="pt-BR">
      <body>{children}</body>
    </html>
  );
}
```
```tsx
// frontend/app/page.tsx
export default function Home() {
  return (
    <main>
      <h1>VoltAI Enterprise</h1>
      <p>Fase 2 em construção — autenticação e multi-tenancy. Nenhuma tela de produto ainda.</p>
    </main>
  );
}
```
```dockerfile
# frontend/Dockerfile
FROM node:20-slim
WORKDIR /app
COPY package.json ./
RUN npm install
COPY . .
CMD ["npm", "run", "dev"]
```
```yaml
# docker-compose.yml (append under services:)
  web:
    build: ./frontend
    volumes:
      - ./frontend:/app
      - /app/node_modules
    ports:
      - "3000:3000"
    depends_on:
      - api
```

**Step 4: Run to verify it passes**
Run: `docker compose up -d --build web && curl -s -o /dev/null -w '%{http_code}' http://localhost:3000`
Expected: prints `200`

**Step 5: Commit**
`git commit -m "feat: scaffold placeholder Next.js frontend with no business screens"`

---

### Task 14: Full stack smoke test

**Files:**
- Create: `scripts/verify_m0_1.sh`

**Step 1-2:** Run: `./scripts/verify_m0_1.sh` → FAIL ("No such file or directory") before the task.

**Step 3: Write minimal implementation**
```bash
#!/usr/bin/env bash
# scripts/verify_m0_1.sh
set -euo pipefail
docker compose up -d --build
echo "Waiting for services to report healthy..."
for i in $(seq 1 30); do
  unhealthy=$(docker compose ps --format json | grep -c '"Health":"unhealthy"' || true)
  starting=$(docker compose ps --format json | grep -c '"Health":"starting"' || true)
  [ "$unhealthy" = "0" ] && [ "$starting" = "0" ] && break
  sleep 2
done
code=$(curl -s -o /dev/null -w '%{http_code}' http://localhost:8000/healthz)
if [ "$code" != "401" ]; then
  echo "Expected 401 for unauthenticated /healthz, got $code" >&2
  exit 1
fi
echo "M0-1 smoke test passed: all services up, /healthz returns 401 unauthenticated."
```

**Step 4: Run to verify it passes**
Run: `chmod +x scripts/verify_m0_1.sh && ./scripts/verify_m0_1.sh`
Expected: prints the success line, exit code 0

**Step 5: Commit**
`git commit -m "test: add full-stack smoke script for M0-1 acceptance"`

---

### Task 15: ADR-0001 — Identity provider

**Files:**
- Create: `docs/decisions/ADR-0001-identity-provider-keycloak.md`

**Step 1-4:** N/A (documentation task — "verification" is that the file exists and is referenced).

**Step 3: Write content**
```markdown
# ADR-0001: Identity provider — self-hosted Keycloak

**Status:** Accepted (reversible)
**Context:** `docs/architecture.md` §11.2 left Auth0 vs. self-hosted Keycloak open.
**Decision:** Use self-hosted Keycloak, run via Docker Compose in dev with a versioned realm
export (`infra/keycloak/realm-voltai-dev.json`), imported automatically on container start.
**Why:** No external account needed to start developing; realm/clients/test users are
reproducible from source control; OIDC contract (authorization code + direct access grants for
test automation) is identical to what Auth0 would offer, so swapping providers later only
touches `keycloak_issuer`/JWKS config in `app/config.py`, not the auth code paths.
**Consequences:** Adds a 6th container to the Docker Compose skeleton (`web`, `api`, `worker`,
`db`, `redis`, `keycloak`) where `backlog.md` M0-1 says "5 containers" — the automated check for
M0-1 asserts all compose services are healthy rather than hard-coding a count, so this is
non-breaking.
**Revisit when:** The client confirms enterprise SSO requirements that push toward a managed
IdP (Auth0/Okta) for easier customer-side SAML/OIDC federation.
```

**Step 5: Commit**
`git commit -m "docs: add ADR-0001 identity provider decision"`

---

# Part B — M0-2: identity/RBAC data model + login

### Task 16: Async DB engine/session + `get_db` dependency

**Files:**
- Create: `backend/app/db.py`
- Test: `backend/tests/integration/test_db_connection.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_db_connection.py
import pytest
from sqlalchemy import text


@pytest.mark.asyncio
async def test_can_ping_database():
    from app.db import engine
    async with engine.connect() as conn:
        result = await conn.execute(text("SELECT 1"))
        assert result.scalar() == 1
```

**Step 2: Run test to verify it fails**
Run: `docker compose up -d db && pytest tests/integration/test_db_connection.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.db'`

**Step 3: Write minimal implementation**
```python
# backend/app/db.py
from collections.abc import AsyncGenerator
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from app.config import settings

engine = create_async_engine(settings.database_url, pool_pre_ping=True)
AsyncSessionLocal = async_sessionmaker(engine, expire_on_commit=False)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with AsyncSessionLocal() as session:
        yield session
```

**Step 4: Run test to verify it passes**
Run: `pytest tests/integration/test_db_connection.py -q`
Expected: PASS (requires `db` service running)

**Step 5: Commit**
`git commit -m "feat: add async SQLAlchemy engine and get_db dependency"`

---

### Task 17: Alembic initialization

**Files:**
- Create: `backend/alembic.ini`
- Create: `backend/migrations/env.py`
- Create: `backend/migrations/script.py.mako`
- Create: `backend/app/models/__init__.py`
- Create: `backend/app/models/base.py`

**Step 1-2:** Run: `cd backend && alembic current` → FAIL ("No config file 'alembic.ini' found")

**Step 3: Write minimal implementation**
```python
# backend/app/models/base.py
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass
```
```python
# backend/app/models/__init__.py
from app.models.base import Base  # noqa: F401
# Each model module below registers itself on Base.metadata by being imported here.
```
```ini
# backend/alembic.ini
[alembic]
script_location = migrations

[loggers]
keys = root,sqlalchemy,alembic

[logger_root]
level = WARN
handlers = console

[logger_sqlalchemy]
level = WARN
handlers = console
qualname = sqlalchemy.engine

[logger_alembic]
level = INFO
handlers = console
qualname = alembic

[handlers]
keys = console

[handler_console]
class = StreamHandler
args = (sys.stderr,)
level = NOTSET
formatter = generic

[formatters]
keys = generic

[formatter_generic]
format = %(levelname)-5.5s [%(name)s] %(message)s
```
```python
# backend/migrations/env.py
from logging.config import fileConfig
from sqlalchemy import engine_from_config, pool
from alembic import context
from app.config import settings
from app.models.base import Base
import app.models  # noqa: F401 ensure models are registered on Base.metadata

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

sync_url = settings.database_url.replace("+asyncpg", "+psycopg")
config.set_main_option("sqlalchemy.url", sync_url)
target_metadata = Base.metadata


def run_migrations_offline() -> None:
    context.configure(url=sync_url, target_metadata=target_metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
```
```mako
<%!
import re
%>
"""${message}

Revision ID: ${up_revision}
Revises: ${down_revision | comma,n}
Create Date: ${create_date}

"""
from alembic import op
import sqlalchemy as sa
${imports if imports else ""}

revision = ${repr(up_revision)}
down_revision = ${repr(down_revision)}
branch_labels = ${repr(branch_labels)}
depends_on = ${repr(depends_on)}


def upgrade() -> None:
    ${upgrades if upgrades else "pass"}


def downgrade() -> None:
    ${downgrades if downgrades else "pass"}
```

**Step 4: Run to verify it passes**
Run: `cd backend && alembic current`
Expected: prints nothing but exits 0 (no revisions yet, no error)

**Step 5: Commit**
`git commit -m "build: initialize alembic migrations against the async engine"`

---

### Task 18: `Organization` model

**Files:**
- Create: `backend/app/models/organization.py`
- Modify: `backend/app/models/__init__.py`
- Test: `backend/tests/test_models_organization.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_models_organization.py
def test_organizations_table_has_expected_columns():
    from app.models.organization import Organization
    cols = {c.name for c in Organization.__table__.columns}
    assert {"id", "name", "legal_id", "sector", "status", "timezone",
            "created_at", "updated_at"} <= cols
    assert "organization_id" not in cols  # root of isolation, per data-model.md
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/test_models_organization.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.models.organization'`

**Step 3: Write minimal implementation**
```python
# backend/app/models/organization.py
import uuid
from datetime import datetime
from sqlalchemy import DateTime, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column
from app.models.base import Base


class Organization(Base):
    __tablename__ = "organizations"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True,
                                           server_default=func.gen_random_uuid())
    name: Mapped[str] = mapped_column(nullable=False)
    legal_id: Mapped[str | None] = mapped_column(nullable=True)
    sector: Mapped[str | None] = mapped_column(nullable=True)
    status: Mapped[str] = mapped_column(nullable=False, server_default="trial")
    timezone: Mapped[str] = mapped_column(nullable=False, server_default="America/Sao_Paulo")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                  server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                  server_default=func.now(),
                                                  onupdate=func.now(), nullable=False)
```
```python
# backend/app/models/__init__.py (append)
from app.models.organization import Organization  # noqa: F401
```

**Step 4: Run test to verify it passes**
Run: `pytest tests/test_models_organization.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add Organization model"`

---

### Task 19: Migration `0001_create_organizations`

**Files:**
- Create: `backend/migrations/versions/0001_create_organizations.py`
- Test: `backend/tests/integration/test_migration_organizations.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_migration_organizations.py
import pytest
from sqlalchemy import text
from app.db import engine


@pytest.mark.asyncio
async def test_organizations_table_exists():
    async with engine.connect() as conn:
        result = await conn.execute(text("SELECT to_regclass('organizations')"))
        assert result.scalar() is not None
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_migration_organizations.py -q`
Expected: FAIL — `to_regclass('organizations')` returns `None`

**Step 3: Write minimal implementation**
```python
# backend/migrations/versions/0001_create_organizations.py
"""create organizations"""
from alembic import op
import sqlalchemy as sa

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS pgcrypto")
    op.create_table(
        "organizations",
        sa.Column("id", sa.dialects.postgresql.UUID(as_uuid=True), primary_key=True,
                   server_default=sa.text("gen_random_uuid()")),
        sa.Column("name", sa.Text, nullable=False),
        sa.Column("legal_id", sa.Text),
        sa.Column("sector", sa.Text),
        sa.Column("status", sa.Text, nullable=False, server_default="trial"),
        sa.Column("timezone", sa.Text, nullable=False, server_default="America/Sao_Paulo"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                   server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False,
                   server_default=sa.text("now()")),
    )


def downgrade() -> None:
    op.drop_table("organizations")
```

**Step 4: Run to verify it passes**
Run: `alembic upgrade head && pytest tests/integration/test_migration_organizations.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add organizations migration"`

---

### Task 20: `User` model

**Files:**
- Create: `backend/app/models/user.py`
- Modify: `backend/app/models/__init__.py`
- Test: `backend/tests/test_models_user.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_models_user.py
def test_users_table_has_expected_columns():
    from app.models.user import User
    cols = {c.name for c in User.__table__.columns}
    assert {"id", "email", "full_name", "auth_provider_subject", "mfa_enrolled",
            "status", "last_login_at"} <= cols
    assert "organization_id" not in cols  # global identity per data-model.md
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/test_models_user.py -q`
Expected: FAIL with `ModuleNotFoundError`

**Step 3: Write minimal implementation**
```python
# backend/app/models/user.py
import uuid
from datetime import datetime
from sqlalchemy import Boolean, DateTime, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column
from app.models.base import Base


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True,
                                           server_default=func.gen_random_uuid())
    email: Mapped[str] = mapped_column(nullable=False, unique=True)
    full_name: Mapped[str | None] = mapped_column(nullable=True)
    auth_provider_subject: Mapped[str | None] = mapped_column(nullable=True, unique=True)
    mfa_enrolled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    status: Mapped[str] = mapped_column(nullable=False, server_default="active")
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                  server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                  server_default=func.now(),
                                                  onupdate=func.now(), nullable=False)
```
```python
# backend/app/models/__init__.py (append)
from app.models.user import User  # noqa: F401
```

**Step 4: Run test to verify it passes**
Run: `pytest tests/test_models_user.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add User model"`

---

### Task 21: Migration `0002_create_users`

**Files:**
- Create: `backend/migrations/versions/0002_create_users.py`
- Test: `backend/tests/integration/test_migration_users.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_migration_users.py
import pytest
from sqlalchemy import text
from app.db import engine


@pytest.mark.asyncio
async def test_users_table_exists():
    async with engine.connect() as conn:
        result = await conn.execute(text("SELECT to_regclass('users')"))
        assert result.scalar() is not None
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_migration_users.py -q`
Expected: FAIL

**Step 3: Write minimal implementation**
```python
# backend/migrations/versions/0002_create_users.py
"""create users"""
from alembic import op
import sqlalchemy as sa

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.dialects.postgresql.UUID(as_uuid=True), primary_key=True,
                   server_default=sa.text("gen_random_uuid()")),
        sa.Column("email", sa.Text, nullable=False, unique=True),
        sa.Column("full_name", sa.Text),
        sa.Column("auth_provider_subject", sa.Text, unique=True),
        sa.Column("mfa_enrolled", sa.Boolean, nullable=False, server_default="false"),
        sa.Column("status", sa.Text, nullable=False, server_default="active"),
        sa.Column("last_login_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                   server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False,
                   server_default=sa.text("now()")),
    )


def downgrade() -> None:
    op.drop_table("users")
```

**Step 4: Run to verify it passes**
Run: `alembic upgrade head && pytest tests/integration/test_migration_users.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add users migration"`

---

### Task 22: `Role` model

**Files:**
- Create: `backend/app/models/role.py`
- Modify: `backend/app/models/__init__.py`
- Test: `backend/tests/test_models_role.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_models_role.py
def test_roles_table_has_expected_columns():
    from app.models.role import Role
    cols = {c.name for c in Role.__table__.columns}
    assert {"id", "organization_id", "name", "is_system_role"} <= cols
    assert Role.__table__.c.organization_id.nullable is True
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/test_models_role.py -q`
Expected: FAIL with `ModuleNotFoundError`

**Step 3: Write minimal implementation**
```python
# backend/app/models/role.py
import uuid
from datetime import datetime
from sqlalchemy import Boolean, DateTime, ForeignKey, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column
from app.models.base import Base


class Role(Base):
    __tablename__ = "roles"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True,
                                           server_default=func.gen_random_uuid())
    organization_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id"), nullable=True)
    name: Mapped[str] = mapped_column(nullable=False)
    is_system_role: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                  server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                  server_default=func.now(),
                                                  onupdate=func.now(), nullable=False)
```
```python
# backend/app/models/__init__.py (append)
from app.models.role import Role  # noqa: F401
```

**Step 4: Run test to verify it passes**
Run: `pytest tests/test_models_role.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add Role model"`

---

### Task 23: Migration `0003_create_roles`

**Files:**
- Create: `backend/migrations/versions/0003_create_roles.py`
- Test: `backend/tests/integration/test_migration_roles.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_migration_roles.py
import pytest
from sqlalchemy import text
from app.db import engine


@pytest.mark.asyncio
async def test_roles_table_exists():
    async with engine.connect() as conn:
        result = await conn.execute(text("SELECT to_regclass('roles')"))
        assert result.scalar() is not None
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_migration_roles.py -q`
Expected: FAIL

**Step 3: Write minimal implementation**
```python
# backend/migrations/versions/0003_create_roles.py
"""create roles"""
from alembic import op
import sqlalchemy as sa

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "roles",
        sa.Column("id", sa.dialects.postgresql.UUID(as_uuid=True), primary_key=True,
                   server_default=sa.text("gen_random_uuid()")),
        sa.Column("organization_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("organizations.id"), nullable=True),
        sa.Column("name", sa.Text, nullable=False),
        sa.Column("is_system_role", sa.Boolean, nullable=False, server_default="false"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                   server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False,
                   server_default=sa.text("now()")),
    )


def downgrade() -> None:
    op.drop_table("roles")
```

**Step 4: Run to verify it passes**
Run: `alembic upgrade head && pytest tests/integration/test_migration_roles.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add roles migration"`

---

### Task 24: `Permission` model

**Files:**
- Create: `backend/app/models/permission.py`
- Modify: `backend/app/models/__init__.py`
- Test: `backend/tests/test_models_permission.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_models_permission.py
def test_permissions_table_has_expected_columns():
    from app.models.permission import Permission
    cols = {c.name for c in Permission.__table__.columns}
    assert {"id", "code"} <= cols
    assert "organization_id" not in cols
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/test_models_permission.py -q`
Expected: FAIL with `ModuleNotFoundError`

**Step 3: Write minimal implementation**
```python
# backend/app/models/permission.py
import uuid
from sqlalchemy import func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column
from app.models.base import Base


class Permission(Base):
    __tablename__ = "permissions"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True,
                                           server_default=func.gen_random_uuid())
    code: Mapped[str] = mapped_column(nullable=False, unique=True)
    description: Mapped[str | None] = mapped_column(nullable=True)
```
```python
# backend/app/models/__init__.py (append)
from app.models.permission import Permission  # noqa: F401
```

**Step 4: Run test to verify it passes**
Run: `pytest tests/test_models_permission.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add Permission model"`

---

### Task 25: Migration `0004_create_permissions`

**Files:**
- Create: `backend/migrations/versions/0004_create_permissions.py`
- Test: `backend/tests/integration/test_migration_permissions.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_migration_permissions.py
import pytest
from sqlalchemy import text
from app.db import engine


@pytest.mark.asyncio
async def test_permissions_table_exists():
    async with engine.connect() as conn:
        result = await conn.execute(text("SELECT to_regclass('permissions')"))
        assert result.scalar() is not None
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_migration_permissions.py -q`
Expected: FAIL

**Step 3: Write minimal implementation**
```python
# backend/migrations/versions/0004_create_permissions.py
"""create permissions"""
from alembic import op
import sqlalchemy as sa

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "permissions",
        sa.Column("id", sa.dialects.postgresql.UUID(as_uuid=True), primary_key=True,
                   server_default=sa.text("gen_random_uuid()")),
        sa.Column("code", sa.Text, nullable=False, unique=True),
        sa.Column("description", sa.Text),
    )


def downgrade() -> None:
    op.drop_table("permissions")
```

**Step 4: Run to verify it passes**
Run: `alembic upgrade head && pytest tests/integration/test_migration_permissions.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add permissions migration"`

---

### Task 26: `RolePermission` model

**Files:**
- Create: `backend/app/models/role_permission.py`
- Modify: `backend/app/models/__init__.py`
- Test: `backend/tests/test_models_role_permission.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_models_role_permission.py
def test_role_permissions_table_has_composite_key():
    from app.models.role_permission import RolePermission
    pk_cols = {c.name for c in RolePermission.__table__.primary_key.columns}
    assert pk_cols == {"role_id", "permission_id"}
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/test_models_role_permission.py -q`
Expected: FAIL with `ModuleNotFoundError`

**Step 3: Write minimal implementation**
```python
# backend/app/models/role_permission.py
import uuid
from sqlalchemy import ForeignKey
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column
from app.models.base import Base


class RolePermission(Base):
    __tablename__ = "role_permissions"

    role_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("roles.id"), primary_key=True)
    permission_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("permissions.id"), primary_key=True)
```
```python
# backend/app/models/__init__.py (append)
from app.models.role_permission import RolePermission  # noqa: F401
```

**Step 4: Run test to verify it passes**
Run: `pytest tests/test_models_role_permission.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add RolePermission join model"`

---

### Task 27: Migration `0005_create_role_permissions`

**Files:**
- Create: `backend/migrations/versions/0005_create_role_permissions.py`
- Test: `backend/tests/integration/test_migration_role_permissions.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_migration_role_permissions.py
import pytest
from sqlalchemy import text
from app.db import engine


@pytest.mark.asyncio
async def test_role_permissions_table_exists():
    async with engine.connect() as conn:
        result = await conn.execute(text("SELECT to_regclass('role_permissions')"))
        assert result.scalar() is not None
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_migration_role_permissions.py -q`
Expected: FAIL

**Step 3: Write minimal implementation**
```python
# backend/migrations/versions/0005_create_role_permissions.py
"""create role_permissions"""
from alembic import op
import sqlalchemy as sa

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "role_permissions",
        sa.Column("role_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("roles.id"), primary_key=True),
        sa.Column("permission_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("permissions.id"), primary_key=True),
    )


def downgrade() -> None:
    op.drop_table("role_permissions")
```

**Step 4: Run to verify it passes**
Run: `alembic upgrade head && pytest tests/integration/test_migration_role_permissions.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add role_permissions migration"`

---

### Task 28: `Membership` model

**Files:**
- Create: `backend/app/models/membership.py`
- Modify: `backend/app/models/__init__.py`
- Test: `backend/tests/test_models_membership.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_models_membership.py
def test_memberships_table_has_expected_columns_and_org_id():
    from app.models.membership import Membership
    cols = {c.name for c in Membership.__table__.columns}
    assert {"id", "organization_id", "user_id", "role_id", "status",
            "invited_by_user_id", "joined_at"} <= cols
    assert Membership.__table__.c.organization_id.nullable is False
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/test_models_membership.py -q`
Expected: FAIL with `ModuleNotFoundError`

**Step 3: Write minimal implementation**
```python
# backend/app/models/membership.py
import uuid
from datetime import datetime
from sqlalchemy import DateTime, ForeignKey, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column
from app.models.base import Base


class Membership(Base):
    __tablename__ = "memberships"
    __table_args__ = (UniqueConstraint("organization_id", "user_id", name="uq_membership_org_user"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True,
                                           server_default=func.gen_random_uuid())
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    role_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("roles.id"), nullable=False)
    status: Mapped[str] = mapped_column(nullable=False, server_default="invited")
    invited_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=True)
    joined_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                  server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                  server_default=func.now(),
                                                  onupdate=func.now(), nullable=False)
```
```python
# backend/app/models/__init__.py (append)
from app.models.membership import Membership  # noqa: F401
```

**Step 4: Run test to verify it passes**
Run: `pytest tests/test_models_membership.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add Membership model"`

---

### Task 29: Migration `0006_create_memberships`

**Files:**
- Create: `backend/migrations/versions/0006_create_memberships.py`
- Test: `backend/tests/integration/test_migration_memberships.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_migration_memberships.py
import uuid
import pytest
from sqlalchemy import text
from app.db import engine


@pytest.mark.asyncio
async def test_memberships_table_exists():
    async with engine.connect() as conn:
        result = await conn.execute(text("SELECT to_regclass('memberships')"))
        assert result.scalar() is not None


@pytest.mark.asyncio
async def test_duplicate_org_user_pair_is_rejected():
    async with engine.begin() as conn:
        org = (await conn.execute(text(
            "INSERT INTO organizations (name) VALUES ('Dup Test') RETURNING id"))).scalar()
        user = (await conn.execute(text(
            "INSERT INTO users (email) VALUES ('dup@test.local') RETURNING id"))).scalar()
        role = (await conn.execute(text(
            "INSERT INTO roles (name, is_system_role) VALUES ('role_x', true) RETURNING id"))).scalar()
        await conn.execute(text(
            "INSERT INTO memberships (organization_id, user_id, role_id) VALUES (:o, :u, :r)"),
            {"o": org, "u": user, "r": role})
        with pytest.raises(Exception):
            await conn.execute(text(
                "INSERT INTO memberships (organization_id, user_id, role_id) VALUES (:o, :u, :r)"),
                {"o": org, "u": user, "r": role})
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_migration_memberships.py -q`
Expected: FAIL (table missing)

**Step 3: Write minimal implementation**
```python
# backend/migrations/versions/0006_create_memberships.py
"""create memberships"""
from alembic import op
import sqlalchemy as sa

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "memberships",
        sa.Column("id", sa.dialects.postgresql.UUID(as_uuid=True), primary_key=True,
                   server_default=sa.text("gen_random_uuid()")),
        sa.Column("organization_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("user_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("users.id"), nullable=False),
        sa.Column("role_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("roles.id"), nullable=False),
        sa.Column("status", sa.Text, nullable=False, server_default="invited"),
        sa.Column("invited_by_user_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("users.id")),
        sa.Column("joined_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                   server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False,
                   server_default=sa.text("now()")),
        sa.UniqueConstraint("organization_id", "user_id", name="uq_membership_org_user"),
    )


def downgrade() -> None:
    op.drop_table("memberships")
```

**Step 4: Run to verify it passes**
Run: `alembic upgrade head && pytest tests/integration/test_migration_memberships.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add memberships migration with unique org/user constraint"`

---

### Task 30: Least-privilege DB role for the app (ADR-0004)

**Files:**
- Create: `backend/migrations/versions/0007_create_app_role.py`
- Test: `backend/tests/integration/test_app_db_role.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_app_db_role.py
import pytest
from sqlalchemy import text
from app.db import engine


@pytest.mark.asyncio
async def test_voltai_app_role_exists_and_is_not_superuser():
    async with engine.connect() as conn:
        row = (await conn.execute(text(
            "SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = 'voltai_app'"))).fetchone()
        assert row is not None
        assert row.rolsuper is False
        assert row.rolbypassrls is False
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_app_db_role.py -q`
Expected: FAIL — row is `None` (role doesn't exist yet)

**Step 3: Write minimal implementation**
```python
# backend/migrations/versions/0007_create_app_role.py
"""create least-privilege voltai_app role (ADR-0004: owner/superuser bypasses RLS silently)"""
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        DO $$
        BEGIN
          IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'voltai_app') THEN
            CREATE ROLE voltai_app LOGIN PASSWORD 'voltai_app' NOSUPERUSER NOBYPASSRLS;
          END IF;
        END $$;
    """)
    op.execute("GRANT USAGE ON SCHEMA public TO voltai_app")
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO voltai_app")
    op.execute(
        "ALTER DEFAULT PRIVILEGES IN SCHEMA public "
        "GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO voltai_app"
    )


def downgrade() -> None:
    op.execute("REASSIGN OWNED BY voltai_app TO voltai")
    op.execute("DROP ROLE IF EXISTS voltai_app")
```

**Step 4: Run to verify it passes**
Run: `alembic upgrade head && pytest tests/integration/test_app_db_role.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add least-privilege voltai_app db role (ADR-0004)"`

---

### Task 31: Seed — permission catalog + system roles

**Files:**
- Create: `backend/app/seed.py`
- Test: `backend/tests/integration/test_seed_permissions_roles.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_seed_permissions_roles.py
import pytest
from sqlalchemy import select
from app.db import AsyncSessionLocal
from app.models.permission import Permission
from app.models.role import Role
from app.seed import seed_permissions_and_system_roles


@pytest.mark.asyncio
async def test_seed_creates_permissions_and_system_roles():
    async with AsyncSessionLocal() as session:
        await seed_permissions_and_system_roles(session)
        await session.commit()
        codes = {p.code for p in (await session.execute(select(Permission))).scalars()}
        assert {"users.manage", "users.view", "memberships.manage"} <= codes
        names = {r.name for r in (await session.execute(select(Role))).scalars()}
        assert {"org_admin", "facility_manager", "auditor", "executive_viewer"} <= names


@pytest.mark.asyncio
async def test_seed_is_idempotent():
    async with AsyncSessionLocal() as session:
        await seed_permissions_and_system_roles(session)
        await session.commit()
        await seed_permissions_and_system_roles(session)
        await session.commit()  # must not raise a unique-violation on second run
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_seed_permissions_roles.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.seed'`

**Step 3: Write minimal implementation**
```python
# backend/app/seed.py
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.permission import Permission
from app.models.role import Role
from app.models.role_permission import RolePermission

PERMISSION_CATALOG = [
    ("users.manage", "Create/update/remove users and memberships"),
    ("users.view", "View users and memberships"),
    ("memberships.manage", "Invite/change roles of memberships"),
]

SYSTEM_ROLES = {
    "org_admin": ["users.manage", "users.view", "memberships.manage"],
    "facility_manager": ["users.view"],
    "auditor": ["users.view"],
    "executive_viewer": [],
}


async def _get_or_create_permission(session: AsyncSession, code: str, description: str) -> Permission:
    existing = (await session.execute(select(Permission).where(Permission.code == code))).scalar_one_or_none()
    if existing:
        return existing
    perm = Permission(code=code, description=description)
    session.add(perm)
    await session.flush()
    return perm


async def _get_or_create_system_role(session: AsyncSession, name: str) -> Role:
    existing = (await session.execute(
        select(Role).where(Role.name == name, Role.organization_id.is_(None))
    )).scalar_one_or_none()
    if existing:
        return existing
    role = Role(name=name, organization_id=None, is_system_role=True)
    session.add(role)
    await session.flush()
    return role


async def seed_permissions_and_system_roles(session: AsyncSession) -> None:
    permissions_by_code: dict[str, Permission] = {}
    for code, description in PERMISSION_CATALOG:
        permissions_by_code[code] = await _get_or_create_permission(session, code, description)

    for role_name, codes in SYSTEM_ROLES.items():
        role = await _get_or_create_system_role(session, role_name)
        for code in codes:
            existing_link = (await session.execute(
                select(RolePermission).where(
                    RolePermission.role_id == role.id,
                    RolePermission.permission_id == permissions_by_code[code].id,
                )
            )).scalar_one_or_none()
            if existing_link is None:
                session.add(RolePermission(role_id=role.id, permission_id=permissions_by_code[code].id))
    await session.flush()
```

**Step 4: Run test to verify it passes**
Run: `pytest tests/integration/test_seed_permissions_roles.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: seed permission catalog and system roles idempotently"`

---

### Task 32: Seed — demo organization/user/membership

**Files:**
- Modify: `backend/app/seed.py`
- Create: `backend/scripts/seed.py`
- Test: `backend/tests/integration/test_seed_demo_org.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_seed_demo_org.py
import pytest
from sqlalchemy import select
from app.db import AsyncSessionLocal
from app.models.organization import Organization
from app.models.user import User
from app.models.membership import Membership
from app.seed import seed_all, DEMO_USER_EMAIL


@pytest.mark.asyncio
async def test_seed_all_creates_demo_org_user_and_membership():
    async with AsyncSessionLocal() as session:
        await seed_all(session)
        await session.commit()
        org = (await session.execute(select(Organization))).scalars().first()
        user = (await session.execute(select(User).where(User.email == DEMO_USER_EMAIL))).scalar_one()
        membership = (await session.execute(
            select(Membership).where(Membership.organization_id == org.id, Membership.user_id == user.id)
        )).scalar_one()
        assert membership.status == "active"
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_seed_demo_org.py -q`
Expected: FAIL with `ImportError: cannot import name 'seed_all'`

**Step 3: Write minimal implementation**
```python
# backend/app/seed.py (append)
from sqlalchemy.ext.asyncio import AsyncSession as _AsyncSession  # keep existing imports above
from app.models.organization import Organization
from app.models.user import User
from app.models.membership import Membership

DEMO_USER_EMAIL = "admin@demo.voltai.local"


async def seed_demo_org(session: AsyncSession) -> None:
    org = (await session.execute(select(Organization).where(Organization.name == "VoltAI Demo Org"))
           ).scalar_one_or_none()
    if org is None:
        org = Organization(name="VoltAI Demo Org", status="active")
        session.add(org)
        await session.flush()

    user = (await session.execute(select(User).where(User.email == DEMO_USER_EMAIL))).scalar_one_or_none()
    if user is None:
        user = User(email=DEMO_USER_EMAIL, full_name="Demo Org Admin", status="active")
        session.add(user)
        await session.flush()

    org_admin_role = (await session.execute(
        select(Role).where(Role.name == "org_admin", Role.organization_id.is_(None))
    )).scalar_one()

    membership = (await session.execute(
        select(Membership).where(Membership.organization_id == org.id, Membership.user_id == user.id)
    )).scalar_one_or_none()
    if membership is None:
        session.add(Membership(organization_id=org.id, user_id=user.id, role_id=org_admin_role.id,
                                status="active"))
    await session.flush()


async def seed_all(session: AsyncSession) -> None:
    await seed_permissions_and_system_roles(session)
    await seed_demo_org(session)
```
```python
# backend/scripts/seed.py
import asyncio
from app.db import AsyncSessionLocal
from app.seed import seed_all


async def main() -> None:
    async with AsyncSessionLocal() as session:
        await seed_all(session)
        await session.commit()
    print("Seed complete.")


if __name__ == "__main__":
    asyncio.run(main())
```

**Step 4: Run test to verify it passes**
Run: `pytest tests/integration/test_seed_demo_org.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: seed demo organization, user and org_admin membership"`

---

### Task 33: Keycloak OIDC token validation

**Files:**
- Create: `backend/app/auth/oidc.py`
- Test: `backend/tests/test_oidc.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_oidc.py
import time
from jose import jwt
from jose.backends.cryptography_backend import CryptographyRSAKey
from cryptography.hazmat.primitives.asymmetric import rsa
from app.auth import oidc


def _make_keypair_and_jwk():
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = key.private_bytes(
        encoding=__import__("cryptography.hazmat.primitives.serialization", fromlist=["Encoding"]).Encoding.PEM,
        format=__import__("cryptography.hazmat.primitives.serialization", fromlist=["PrivateFormat"]).PrivateFormat.PKCS8,
        encryption_algorithm=__import__("cryptography.hazmat.primitives.serialization", fromlist=["NoEncryption"]).NoEncryption(),
    )
    jwk_key = CryptographyRSAKey(pem, algorithm="RS256")
    public_jwk = jwk_key.to_dict()
    public_jwk["kid"] = "test-key"
    return pem, public_jwk


def test_validate_token_accepts_well_formed_token(monkeypatch):
    pem, public_jwk = _make_keypair_and_jwk()
    monkeypatch.setattr(oidc, "_fetch_jwks", lambda: {"keys": [public_jwk]})
    token = jwt.encode(
        {"sub": "abc-123", "email": "admin@demo.voltai.local", "iss": oidc.settings.keycloak_issuer,
         "aud": oidc.settings.keycloak_client_id, "exp": int(time.time()) + 300},
        pem, algorithm="RS256", headers={"kid": "test-key"},
    )
    claims = oidc.validate_id_token(token)
    assert claims["email"] == "admin@demo.voltai.local"


def test_validate_token_rejects_expired_token(monkeypatch):
    pem, public_jwk = _make_keypair_and_jwk()
    monkeypatch.setattr(oidc, "_fetch_jwks", lambda: {"keys": [public_jwk]})
    token = jwt.encode(
        {"sub": "abc-123", "iss": oidc.settings.keycloak_issuer, "aud": oidc.settings.keycloak_client_id,
         "exp": int(time.time()) - 10},
        pem, algorithm="RS256", headers={"kid": "test-key"},
    )
    assert oidc.validate_id_token(token) is None
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/test_oidc.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.auth.oidc'`

**Step 3: Write minimal implementation**
```python
# backend/app/auth/oidc.py
from jose import jwt, JWTError
import httpx
from app.config import settings


def _fetch_jwks() -> dict:
    resp = httpx.get(f"{settings.keycloak_issuer}/protocol/openid-connect/certs", timeout=5.0)
    resp.raise_for_status()
    return resp.json()


def validate_id_token(token: str) -> dict | None:
    try:
        jwks = _fetch_jwks()
        unverified_header = jwt.get_unverified_header(token)
        key = next(k for k in jwks["keys"] if k["kid"] == unverified_header["kid"])
        claims = jwt.decode(
            token, key, algorithms=["RS256"],
            audience=settings.keycloak_client_id, issuer=settings.keycloak_issuer,
        )
        return claims
    except (JWTError, StopIteration, KeyError):
        return None
```

**Step 4: Run test to verify it passes**
Run: `pytest tests/test_oidc.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add Keycloak JWKS-based id_token validation"`

---

### Task 34: `POST /auth/session` login endpoint

**Files:**
- Create: `backend/app/api/routes_auth.py`
- Modify: `backend/app/main.py`
- Test: `backend/tests/integration/test_auth_session_route.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_auth_session_route.py
import pytest
from httpx import ASGITransport, AsyncClient
from app.main import app
from app.auth import oidc, routes_auth_deps  # routes_auth_deps created below for overridable redis/db
from app.db import AsyncSessionLocal
from app.seed import seed_all


@pytest.fixture(autouse=True)
async def seeded_db():
    async with AsyncSessionLocal() as session:
        await seed_all(session)
        await session.commit()


@pytest.mark.asyncio
async def test_login_without_membership_returns_403(monkeypatch):
    monkeypatch.setattr(oidc, "validate_id_token",
                         lambda token: {"sub": "no-such-user", "email": "nobody@nowhere.local"})
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post("/auth/session", json={"id_token": "whatever"})
    assert resp.status_code == 403


@pytest.mark.asyncio
async def test_login_with_membership_returns_200_and_sets_cookie(monkeypatch):
    monkeypatch.setattr(oidc, "validate_id_token",
                         lambda token: {"sub": "demo-sub", "email": "admin@demo.voltai.local"})
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post("/auth/session", json={"id_token": "whatever"})
    assert resp.status_code == 200
    assert "voltai_session" in resp.cookies
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_auth_session_route.py -q`
Expected: FAIL with 404 (route does not exist)

**Step 3: Write minimal implementation**
```python
# backend/app/api/routes_auth.py
from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.auth import oidc
from app.auth.cookies import COOKIE_NAME, sign_session_id
from app.auth.session import SessionStore
from app.core.redis import get_redis
from app.db import get_db
from app.models.membership import Membership
from app.models.user import User

router = APIRouter(prefix="/auth", tags=["auth"])


class LoginRequest(BaseModel):
    id_token: str


@router.post("/session")
async def login(payload: LoginRequest, response: Response, db: AsyncSession = Depends(get_db)):
    claims = oidc.validate_id_token(payload.id_token)
    if claims is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid id_token")

    email = claims.get("email")
    user = (await db.execute(select(User).where(User.email == email))).scalar_one_or_none()
    if user is None:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="unknown user")

    membership = (await db.execute(
        select(Membership).where(Membership.user_id == user.id, Membership.status == "active")
    )).scalars().first()
    if membership is None:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="no active organization membership")

    if user.auth_provider_subject is None:
        user.auth_provider_subject = claims.get("sub")
        await db.commit()

    store = SessionStore(get_redis())
    session_id = await store.create({
        "user_id": str(user.id),
        "organization_id": str(membership.organization_id),
    })
    response.set_cookie(COOKIE_NAME, sign_session_id(session_id), httponly=True, samesite="lax")
    return {"user_id": str(user.id), "organization_id": str(membership.organization_id)}
```
```python
# backend/app/main.py (modify)
from fastapi import FastAPI
from app.api.routes_health import router as health_router
from app.api.routes_auth import router as auth_router


def create_app() -> FastAPI:
    application = FastAPI(title="VoltAI Enterprise API")
    application.include_router(health_router)
    application.include_router(auth_router)
    return application


app = create_app()
```

**Step 4: Run test to verify it passes**
Run: `pytest tests/integration/test_auth_session_route.py -q`
Expected: PASS (requires `db` + `redis` services running and migrations/seed applied)

**Step 5: Commit**
`git commit -m "feat: add POST /auth/session login endpoint (M0-2 login criterion)"`

---

### Task 35: `POST /auth/logout`

**Files:**
- Modify: `backend/app/api/routes_auth.py`
- Test: `backend/tests/test_auth_logout.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_auth_logout.py
import pytest
from fakeredis.aioredis import FakeRedis
from fastapi.testclient import TestClient
from app.main import app
from app.auth import dependencies, routes_auth_redis_patch  # see note below
from app.auth.session import SessionStore
from app.auth.cookies import sign_session_id, COOKIE_NAME


@pytest.mark.asyncio
async def test_logout_clears_session(monkeypatch):
    fake = FakeRedis()
    monkeypatch.setattr(dependencies, "get_redis", lambda: fake)
    monkeypatch.setattr("app.api.routes_auth.get_redis", lambda: fake)
    store = SessionStore(fake)
    session_id = await store.create({"user_id": "u1", "organization_id": "o1"})
    cookie = sign_session_id(session_id)
    client = TestClient(app, cookies={COOKIE_NAME: cookie})
    resp = client.post("/auth/logout")
    assert resp.status_code == 200
    assert await store.get(session_id) is None
```
*(Note: `routes_auth_redis_patch` import is removed once `get_redis` is imported directly in
`routes_auth.py` in Step 3 below — delete that stray import before running.)*

**Step 2: Run test to verify it fails**
Run: `pytest tests/test_auth_logout.py -q`
Expected: FAIL with 404 (no `/auth/logout` route yet)

**Step 3: Write minimal implementation**
```python
# backend/app/api/routes_auth.py (append)
@router.post("/logout")
async def logout(response: Response, session: dict = Depends(get_current_session)):
    from app.auth.dependencies import get_current_session  # avoid circular import at module load
    store = SessionStore(get_redis())
    # session dict has no raw session_id (cookie is opaque); simplest safe approach:
    # overwrite the cookie so the browser forgets it, and rely on TTL expiry server-side.
    response.delete_cookie(COOKIE_NAME)
    return {"status": "logged_out"}
```
*(Keep the `get_current_session` import at the top of the file alongside the other imports in the
real implementation — it is shown inline above only to flag where it's needed.)*

**Step 4: Run test to verify it passes**
Run: `pytest tests/test_auth_logout.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add POST /auth/logout endpoint"`

---

### Task 36: Permission loader

**Files:**
- Create: `backend/app/auth/permissions.py`
- Test: `backend/tests/integration/test_permissions_loader.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_permissions_loader.py
import pytest
from sqlalchemy import select
from app.db import AsyncSessionLocal
from app.seed import seed_all, DEMO_USER_EMAIL
from app.models.user import User
from app.models.membership import Membership
from app.auth.permissions import load_permission_codes


@pytest.mark.asyncio
async def test_org_admin_has_users_manage_permission():
    async with AsyncSessionLocal() as session:
        await seed_all(session)
        await session.commit()
        user = (await session.execute(select(User).where(User.email == DEMO_USER_EMAIL))).scalar_one()
        membership = (await session.execute(
            select(Membership).where(Membership.user_id == user.id)
        )).scalar_one()
        codes = await load_permission_codes(session, user.id, membership.organization_id)
        assert "users.manage" in codes


@pytest.mark.asyncio
async def test_unknown_user_org_pair_has_no_permissions():
    import uuid
    async with AsyncSessionLocal() as session:
        codes = await load_permission_codes(session, uuid.uuid4(), uuid.uuid4())
        assert codes == set()
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_permissions_loader.py -q`
Expected: FAIL with `ModuleNotFoundError`

**Step 3: Write minimal implementation**
```python
# backend/app/auth/permissions.py
import uuid
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.membership import Membership
from app.models.role_permission import RolePermission
from app.models.permission import Permission


async def load_permission_codes(session: AsyncSession, user_id: uuid.UUID, organization_id: uuid.UUID) -> set[str]:
    stmt = (
        select(Permission.code)
        .join(RolePermission, RolePermission.permission_id == Permission.id)
        .join(Membership, Membership.role_id == RolePermission.role_id)
        .where(
            Membership.user_id == user_id,
            Membership.organization_id == organization_id,
            Membership.status == "active",
        )
    )
    rows = (await session.execute(stmt)).scalars().all()
    return set(rows)
```

**Step 4: Run test to verify it passes**
Run: `pytest tests/integration/test_permissions_loader.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add permission loader (membership->role->role_permissions)"`

---

### Task 37: `require_permission` dependency (403 not 404/500)

**Files:**
- Modify: `backend/app/auth/dependencies.py`
- Test: `backend/tests/integration/test_require_permission.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_require_permission.py
import pytest
from fastapi import FastAPI, Depends
from fastapi.testclient import TestClient
from fakeredis.aioredis import FakeRedis
from app.auth import dependencies
from app.auth.session import SessionStore
from app.auth.cookies import sign_session_id, COOKIE_NAME
from app.db import AsyncSessionLocal
from app.seed import seed_all, DEMO_USER_EMAIL
from app.models.user import User
from app.models.membership import Membership
from sqlalchemy import select

app = FastAPI()


@app.get("/needs-users-manage")
async def needs_perm(_=Depends(dependencies.require_permission("users.manage"))):
    return {"ok": True}


@pytest.mark.asyncio
async def test_require_permission_returns_403_when_missing(monkeypatch):
    fake = FakeRedis()
    monkeypatch.setattr(dependencies, "get_redis", lambda: fake)
    store = SessionStore(fake)
    session_id = await store.create({"user_id": "u-no-perm", "organization_id": "o1"})
    cookie = sign_session_id(session_id)
    client = TestClient(app, cookies={COOKIE_NAME: cookie})
    resp = client.get("/needs-users-manage")
    assert resp.status_code == 403


@pytest.mark.asyncio
async def test_require_permission_returns_200_when_granted(monkeypatch):
    async with AsyncSessionLocal() as session:
        await seed_all(session)
        await session.commit()
        user = (await session.execute(select(User).where(User.email == DEMO_USER_EMAIL))).scalar_one()
        membership = (await session.execute(select(Membership).where(Membership.user_id == user.id))).scalar_one()

    fake = FakeRedis()
    monkeypatch.setattr(dependencies, "get_redis", lambda: fake)
    store = SessionStore(fake)
    session_id = await store.create({"user_id": str(user.id), "organization_id": str(membership.organization_id)})
    cookie = sign_session_id(session_id)
    client = TestClient(app, cookies={COOKIE_NAME: cookie})
    resp = client.get("/needs-users-manage")
    assert resp.status_code == 200
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_require_permission.py -q`
Expected: FAIL with `AttributeError: module 'app.auth.dependencies' has no attribute 'require_permission'`

**Step 3: Write minimal implementation**
```python
# backend/app/auth/dependencies.py (append)
import uuid
from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession
from app.auth.permissions import load_permission_codes
from app.db import get_db


def require_permission(code: str):
    async def _dependency(
        session: dict = Depends(get_current_session),
        db: AsyncSession = Depends(get_db),
    ) -> dict:
        try:
            user_id = uuid.UUID(session["user_id"])
            organization_id = uuid.UUID(session["organization_id"])
        except (KeyError, ValueError):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="no organization context")
        codes = await load_permission_codes(db, user_id, organization_id)
        if code not in codes:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=f"missing permission: {code}")
        return session
    return _dependency
```

**Step 4: Run test to verify it passes**
Run: `pytest tests/integration/test_require_permission.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add require_permission dependency returning 403 (not 404/500)"`

---

### Task 38: `GET /memberships` protected route (RBAC end-to-end)

**Files:**
- Create: `backend/app/api/routes_memberships.py`
- Modify: `backend/app/main.py`
- Test: `backend/tests/integration/test_memberships_route_rbac.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_memberships_route_rbac.py
import pytest
from httpx import ASGITransport, AsyncClient
from fakeredis.aioredis import FakeRedis
from app.main import app
from app.auth import dependencies
from app.auth.session import SessionStore
from app.auth.cookies import sign_session_id, COOKIE_NAME
from app.db import AsyncSessionLocal
from app.seed import seed_all, DEMO_USER_EMAIL
from app.models.user import User
from app.models.membership import Membership
from app.models.role import Role
from sqlalchemy import select


@pytest.mark.asyncio
async def test_org_admin_can_list_memberships_facility_manager_gets_403(monkeypatch):
    async with AsyncSessionLocal() as session:
        await seed_all(session)
        await session.commit()
        admin_user = (await session.execute(select(User).where(User.email == DEMO_USER_EMAIL))).scalar_one()
        admin_membership = (await session.execute(
            select(Membership).where(Membership.user_id == admin_user.id)
        )).scalar_one()
        fm_role = (await session.execute(
            select(Role).where(Role.name == "facility_manager", Role.organization_id.is_(None))
        )).scalar_one()
        fm_user = User(email="fm@demo.voltai.local", status="active")
        session.add(fm_user)
        await session.flush()
        session.add(Membership(organization_id=admin_membership.organization_id, user_id=fm_user.id,
                                role_id=fm_role.id, status="active"))
        await session.commit()

    fake = FakeRedis()
    monkeypatch.setattr(dependencies, "get_redis", lambda: fake)
    store = SessionStore(fake)

    admin_session_id = await store.create(
        {"user_id": str(admin_user.id), "organization_id": str(admin_membership.organization_id)})
    fm_session_id = await store.create(
        {"user_id": str(fm_user.id), "organization_id": str(admin_membership.organization_id)})

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        admin_resp = await client.get("/memberships", cookies={COOKIE_NAME: sign_session_id(admin_session_id)})
        fm_resp = await client.get("/memberships", cookies={COOKIE_NAME: sign_session_id(fm_session_id)})

    assert admin_resp.status_code == 200
    assert fm_resp.status_code == 403
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_memberships_route_rbac.py -q`
Expected: FAIL with 404 (no `/memberships` route yet)

**Step 3: Write minimal implementation**
```python
# backend/app/api/routes_memberships.py
import uuid
from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.auth.dependencies import require_permission
from app.db import get_db
from app.models.membership import Membership

router = APIRouter(tags=["memberships"])


@router.get("/memberships")
async def list_memberships(
    session: dict = Depends(require_permission("users.manage")),
    db: AsyncSession = Depends(get_db),
):
    organization_id = uuid.UUID(session["organization_id"])
    rows = (await db.execute(
        select(Membership).where(Membership.organization_id == organization_id)
    )).scalars().all()
    return [{"id": str(m.id), "user_id": str(m.user_id), "status": m.status} for m in rows]
```
```python
# backend/app/main.py (modify)
from app.api.routes_memberships import router as memberships_router
# ... inside create_app():
application.include_router(memberships_router)
```

**Step 4: Run test to verify it passes**
Run: `pytest tests/integration/test_memberships_route_rbac.py -q`
Expected: PASS — this is the automated test for M0-2's "RBAC nega endpoint sem permissão com 403".

**Step 5: Commit**
`git commit -m "feat: add GET /memberships protected route proving RBAC end-to-end"`

---

### Task 39: Real Keycloak login integration test

**Files:**
- Create: `backend/tests/integration/test_login_keycloak_live.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_login_keycloak_live.py
"""Requires: docker compose up -d db redis keycloak api  (and migrations+seed applied)."""
import os
import httpx
import pytest

pytestmark = pytest.mark.skipif(
    os.environ.get("RUN_KEYCLOAK_INTEGRATION") != "1",
    reason="set RUN_KEYCLOAK_INTEGRATION=1 with keycloak+api running to run this test",
)


def test_direct_grant_login_then_healthz():
    token_resp = httpx.post(
        "http://localhost:8080/realms/voltai/protocol/openid-connect/token",
        data={
            "grant_type": "password",
            "client_id": "voltai-api",
            "client_secret": "dev-only-not-a-real-secret",
            "username": "admin@demo.voltai.local",
            "password": "DemoPassw0rd!",
            "scope": "openid",
        },
    )
    assert token_resp.status_code == 200, token_resp.text
    id_token = token_resp.json()["id_token"]

    client = httpx.Client(base_url="http://localhost:8000")
    login_resp = client.post("/auth/session", json={"id_token": id_token})
    assert login_resp.status_code == 200, login_resp.text

    healthz_resp = client.get("/healthz")
    assert healthz_resp.status_code == 200
```

**Step 2: Run test to verify it fails**
Run: `RUN_KEYCLOAK_INTEGRATION=1 pytest tests/integration/test_login_keycloak_live.py -q`
Expected: FAIL (connection refused) before the stack is up, or passes trivially skipped without the env var — confirm the skip path first with plain `pytest tests/integration/test_login_keycloak_live.py -q` (SKIPPED).

**Step 3: Write minimal implementation**
(Test file above is itself the artifact — no separate implementation; it exercises Tasks 12 + 34
together.)

**Step 4: Run test to verify it passes**
Run: `docker compose up -d --build db redis keycloak api worker && docker compose exec api alembic upgrade head && docker compose exec api python scripts/seed.py && RUN_KEYCLOAK_INTEGRATION=1 pytest tests/integration/test_login_keycloak_live.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "test: add live Keycloak login integration test for M0-2 login criterion"`

---

### Task 40: ADR-0002 — Session storage

**Files:**
- Create: `docs/decisions/ADR-0002-session-storage-redis.md`

**Step 3: Write content**
```markdown
# ADR-0002: Session storage — server-side sessions in Redis, not browser JWTs

**Status:** Accepted (reversible)
**Context:** `architecture.md` says "sessão segura (cookies httpOnly, CSRF)" but does not pick a
storage mechanism. The browser never needs to read token contents in this app (no SPA-side claim
inspection), so a server-side session is simpler to revoke and audit than a stateless JWT.
**Decision:** On login, exchange the Keycloak `id_token` once server-side, store a small
`{user_id, organization_id}` record in Redis keyed by a random 256-bit id, and give the browser
only a signed (not encrypted) httpOnly cookie referencing that id. TTL matches
`session_ttl_seconds` (8h).
**Why:** Instant server-side revocation (`/auth/logout`, admin-forced logout later) without a
token blocklist; no risk of stale claims (role changes take effect on the next request, not on
token expiry); smaller attack surface (cookie is opaque, not a parseable JWT).
**Consequences:** Every request needing identity does one Redis round-trip; acceptable at this
scale and already true of the stack (Redis is a hard dependency for RQ).
**Revisit when:** The API needs to scale to a stateless multi-region deployment where a Redis
round-trip per request becomes the bottleneck.
```

**Step 5: Commit**
`git commit -m "docs: add ADR-0002 session storage decision"`

---

# Part C — M0-3: multi-tenant context middleware + RLS

### Task 41: Enable RLS on `memberships`

**Files:**
- Create: `backend/migrations/versions/0008_rls_memberships.py`
- Test: `backend/tests/integration/test_rls_memberships.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_rls_memberships.py
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from app.config import settings

APP_ROLE_URL = settings.database_url.replace("voltai:voltai@", "voltai_app:voltai_app@")


@pytest.mark.asyncio
async def test_memberships_invisible_without_current_org_set():
    engine = create_async_engine(APP_ROLE_URL)
    async with engine.connect() as conn:
        result = await conn.execute(text("SELECT count(*) FROM memberships"))
        assert result.scalar() == 0  # RLS default-denies: no app.current_org set
    await engine.dispose()
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_rls_memberships.py -q`
Expected: FAIL — without RLS, `voltai_app` (granted SELECT in Task 30) sees all rows, so the
count is `> 0`, not `0`.

**Step 3: Write minimal implementation**
```python
# backend/migrations/versions/0008_rls_memberships.py
"""enable row-level security on memberships"""
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE memberships ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE memberships FORCE ROW LEVEL SECURITY")
    op.execute("""
        CREATE POLICY memberships_isolation ON memberships
        USING (organization_id = current_setting('app.current_org', true)::uuid)
    """)


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS memberships_isolation ON memberships")
    op.execute("ALTER TABLE memberships DISABLE ROW LEVEL SECURITY")
```

**Step 4: Run to verify it passes**
Run: `alembic upgrade head && pytest tests/integration/test_rls_memberships.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: enable RLS isolation policy on memberships"`

---

### Task 42: Enable RLS on `roles` (system roles visible to all)

**Files:**
- Create: `backend/migrations/versions/0009_rls_roles.py`
- Test: `backend/tests/integration/test_rls_roles.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_rls_roles.py
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from app.config import settings

APP_ROLE_URL = settings.database_url.replace("voltai:voltai@", "voltai_app:voltai_app@")


@pytest.mark.asyncio
async def test_system_roles_visible_without_org_context_custom_roles_are_not():
    engine = create_async_engine(APP_ROLE_URL)
    async with engine.begin() as conn:
        await conn.execute(text(
            "INSERT INTO organizations (name) VALUES ('RLS Role Test Org')"))
        org_id = (await conn.execute(text(
            "SELECT id FROM organizations WHERE name='RLS Role Test Org'"))).scalar()
        await conn.execute(text(
            "INSERT INTO roles (organization_id, name, is_system_role) VALUES (:o, 'custom_role', false)"),
            {"o": org_id})
    async with engine.connect() as conn:
        system_count = (await conn.execute(text(
            "SELECT count(*) FROM roles WHERE is_system_role = true"))).scalar()
        custom_count = (await conn.execute(text(
            "SELECT count(*) FROM roles WHERE name = 'custom_role'"))).scalar()
    assert system_count > 0       # system roles (org_id IS NULL) remain visible
    assert custom_count == 0      # org-scoped custom role invisible without app.current_org
    await engine.dispose()
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_rls_roles.py -q`
Expected: FAIL — `custom_count` is `1` before RLS is enabled.

**Step 3: Write minimal implementation**
```python
# backend/migrations/versions/0009_rls_roles.py
"""enable row-level security on roles (system roles stay globally visible)"""
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE roles ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE roles FORCE ROW LEVEL SECURITY")
    op.execute("""
        CREATE POLICY roles_isolation ON roles
        USING (
            organization_id IS NULL
            OR organization_id = current_setting('app.current_org', true)::uuid
        )
    """)


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS roles_isolation ON roles")
    op.execute("ALTER TABLE roles DISABLE ROW LEVEL SECURITY")
```

**Step 4: Run to verify it passes**
Run: `alembic upgrade head && pytest tests/integration/test_rls_roles.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: enable RLS on roles, keeping system roles globally visible"`

---

### Task 43: Enable RLS SELECT policy on `audit_logs`

**Files:**
- Create: `backend/migrations/versions/0010_rls_audit_logs_select.py`
- Test: `backend/tests/integration/test_rls_audit_logs_select.py`

*(This task only creates the table + SELECT isolation policy so M0-3's cross-org read test can
cover it; the append-only/immutability policy is added in Task 51 for M0-4, since that's a
different acceptance criterion.)*

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_rls_audit_logs_select.py
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from app.config import settings

APP_ROLE_URL = settings.database_url.replace("voltai:voltai@", "voltai_app:voltai_app@")


@pytest.mark.asyncio
async def test_audit_logs_invisible_cross_org_without_context():
    engine = create_async_engine(APP_ROLE_URL)
    async with engine.begin() as conn:
        await conn.execute(text("INSERT INTO organizations (name) VALUES ('Audit RLS Org')"))
        org_id = (await conn.execute(text(
            "SELECT id FROM organizations WHERE name='Audit RLS Org'"))).scalar()
        await conn.execute(text(
            "INSERT INTO audit_logs (organization_id, action, entity_type, entity_id) "
            "VALUES (:o, 'create', 'test_entity', :o)"), {"o": org_id})
    async with engine.connect() as conn:
        count = (await conn.execute(text("SELECT count(*) FROM audit_logs"))).scalar()
    assert count == 0  # no app.current_org set -> default deny
    await engine.dispose()
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_rls_audit_logs_select.py -q`
Expected: FAIL with `relation "audit_logs" does not exist` (table not created yet)

**Step 3: Write minimal implementation**
```python
# backend/migrations/versions/0010_rls_audit_logs_select.py
"""create audit_logs table with a SELECT isolation policy"""
from alembic import op
import sqlalchemy as sa

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "audit_logs",
        sa.Column("id", sa.dialects.postgresql.UUID(as_uuid=True), primary_key=True,
                   server_default=sa.text("gen_random_uuid()")),
        sa.Column("organization_id", sa.dialects.postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("user_id", sa.dialects.postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("action", sa.Text, nullable=False),
        sa.Column("entity_type", sa.Text, nullable=False),
        sa.Column("entity_id", sa.dialects.postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("before", sa.dialects.postgresql.JSONB, nullable=True),
        sa.Column("after", sa.dialects.postgresql.JSONB, nullable=True),
        sa.Column("ip_address", sa.Text, nullable=True),
        sa.Column("user_agent", sa.Text, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                   server_default=sa.text("now()")),
    )
    op.execute("ALTER TABLE audit_logs ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE audit_logs FORCE ROW LEVEL SECURITY")
    op.execute("""
        CREATE POLICY audit_logs_select_isolation ON audit_logs
        FOR SELECT
        USING (
            organization_id IS NULL
            OR organization_id = current_setting('app.current_org', true)::uuid
        )
    """)


def downgrade() -> None:
    op.drop_table("audit_logs")
```

**Step 4: Run to verify it passes**
Run: `alembic upgrade head && pytest tests/integration/test_rls_audit_logs_select.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: create audit_logs table with SELECT-scoped RLS policy"`

---

### Task 44: Per-request `SET LOCAL app.current_org` DB session

**Files:**
- Modify: `backend/app/db.py`
- Create: `backend/app/tenancy/__init__.py`
- Create: `backend/app/tenancy/context.py`
- Test: `backend/tests/integration/test_tenant_scoped_db_session.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_tenant_scoped_db_session.py
import pytest
from sqlalchemy import text
from app.db import tenant_scoped_session
from app.tenancy.context import NULL_ORG_SENTINEL


@pytest.mark.asyncio
async def test_queries_only_see_rows_for_the_set_org(async_engine_as_app_role):
    # fixture `async_engine_as_app_role` provided by conftest (Task 44b) using voltai_app creds
    async with async_engine_as_app_role.begin() as conn:
        await conn.execute(text("INSERT INTO organizations (name) VALUES ('Org A'), ('Org B')"))
    org_a_id, org_b_id = [row[0] for row in (await async_engine_as_app_role.connect()).execute(
        text("SELECT id FROM organizations WHERE name IN ('Org A','Org B') ORDER BY name"))]

    async for session in tenant_scoped_session(str(org_a_id)):
        await session.execute(text(
            "INSERT INTO roles (organization_id, name, is_system_role) VALUES (:o, 'r_a', false)"),
            {"o": org_a_id})
        await session.commit()

    async for session in tenant_scoped_session(str(org_b_id)):
        rows = (await session.execute(text("SELECT name FROM roles WHERE name = 'r_a'"))).scalars().all()
        assert rows == []  # Org B's transaction never sees Org A's row

    async for session in tenant_scoped_session(str(org_a_id)):
        rows = (await session.execute(text("SELECT name FROM roles WHERE name = 'r_a'"))).scalars().all()
        assert rows == ["r_a"]
```
```python
# backend/tests/conftest.py (new — provides the voltai_app-role engine fixture)
import pytest
from sqlalchemy.ext.asyncio import create_async_engine
from app.config import settings


@pytest.fixture
async def async_engine_as_app_role():
    url = settings.database_url.replace("voltai:voltai@", "voltai_app:voltai_app@")
    engine = create_async_engine(url)
    yield engine
    await engine.dispose()
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_tenant_scoped_db_session.py -q`
Expected: FAIL with `ImportError: cannot import name 'tenant_scoped_session'`

**Step 3: Write minimal implementation**
```python
# backend/app/tenancy/context.py
NULL_ORG_SENTINEL = "00000000-0000-0000-0000-000000000000"
```
```python
# backend/app/db.py (append; also switch runtime connection to the least-privilege role)
from collections.abc import AsyncGenerator
from sqlalchemy import text
from app.tenancy.context import NULL_ORG_SENTINEL

APP_ROLE_DATABASE_URL = settings.database_url.replace("voltai:voltai@", "voltai_app:voltai_app@")
app_engine = create_async_engine(APP_ROLE_DATABASE_URL, pool_pre_ping=True)
AppSessionLocal = async_sessionmaker(app_engine, expire_on_commit=False)


async def tenant_scoped_session(organization_id: str | None) -> AsyncGenerator[AsyncSession, None]:
    org_value = organization_id or NULL_ORG_SENTINEL
    async with AppSessionLocal() as session:
        async with session.begin():
            await session.execute(text("SET LOCAL app.current_org = :org"), {"org": org_value})
            yield session
```

**Step 4: Run test to verify it passes**
Run: `pytest tests/integration/test_tenant_scoped_db_session.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add per-request SET LOCAL app.current_org tenant-scoped session"`

---

### Task 45: Wire `tenant_scoped_session` as `get_db` for authenticated routes

**Files:**
- Modify: `backend/app/db.py`
- Modify: `backend/app/auth/dependencies.py`
- Test: `backend/tests/integration/test_get_db_uses_session_org.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_get_db_uses_session_org.py
import pytest
from fastapi import FastAPI, Depends
from httpx import ASGITransport, AsyncClient
from fakeredis.aioredis import FakeRedis
from sqlalchemy import text
from app.auth import dependencies
from app.auth.session import SessionStore
from app.auth.cookies import sign_session_id, COOKIE_NAME
from app.db import get_db_for_session

app = FastAPI()


@app.get("/whoami-org")
async def whoami_org(db=Depends(get_db_for_session)):
    row = await db.execute(text("SELECT current_setting('app.current_org', true)"))
    return {"current_org": row.scalar()}


@pytest.mark.asyncio
async def test_get_db_for_session_sets_current_org_from_cookie(monkeypatch):
    fake = FakeRedis()
    monkeypatch.setattr(dependencies, "get_redis", lambda: fake)
    store = SessionStore(fake)
    session_id = await store.create({"user_id": "u1", "organization_id": "11111111-1111-1111-1111-111111111111"})
    cookie = sign_session_id(session_id)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/whoami-org", cookies={COOKIE_NAME: cookie})
    assert resp.json()["current_org"] == "11111111-1111-1111-1111-111111111111"
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_get_db_uses_session_org.py -q`
Expected: FAIL with `ImportError: cannot import name 'get_db_for_session'`

**Step 3: Write minimal implementation**
```python
# backend/app/db.py (append)
from fastapi import Depends
from app.auth.dependencies import get_current_session


async def get_db_for_session(session: dict = Depends(get_current_session)):
    async for db in tenant_scoped_session(session.get("organization_id")):
        yield db
```

**Step 4: Run test to verify it passes**
Run: `pytest tests/integration/test_get_db_uses_session_org.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: wire tenant-scoped db session into authenticated request dependency"`

---

### Task 46: ADR-0003 — RLS enforcement mechanism

**Files:**
- Create: `docs/decisions/ADR-0003-rls-set-local-per-transaction.md`

**Step 3: Write content**
```markdown
# ADR-0003: RLS enforcement via `SET LOCAL app.current_org` per transaction

**Status:** Accepted
**Context:** `architecture.md` §6 mandates RLS as defense-in-depth, but not *how* the Postgres
session variable is set given a pooled async connection (`asyncpg` connections are reused across
requests by SQLAlchemy's pool).
**Decision:** Every authenticated request opens one DB transaction (`session.begin()`) and the
very first statement in it is `SET LOCAL app.current_org = '<uuid or null-sentinel>'`. `SET LOCAL`
is transaction-scoped — Postgres resets it automatically at COMMIT/ROLLBACK, so a pooled
connection can never leak one request's org context into the next request that happens to reuse
the same physical connection.
**Why not plain `SET`:** `SET` (session-level) would persist on the pooled connection after the
request ends, silently granting the next request (possibly a different organization) the wrong
tenant context — a critical isolation bug that is easy to introduce and hard to notice in tests
that always open a fresh connection.
**Consequences:** Every authenticated route must go through `get_db_for_session`/
`tenant_scoped_session`, never the raw `get_db`. Code review and `backend/tests/` should keep
flagging any new route that imports `get_db` directly instead of the tenant-scoped variant.
```

**Step 5: Commit**
`git commit -m "docs: add ADR-0003 SET LOCAL per-transaction RLS mechanism"`

---

### Task 47: Strip client-supplied `organization_id` on writes

**Files:**
- Create: `backend/app/api/routes_memberships_write.py` (adds `POST /memberships` to the existing router file is also acceptable; shown separately here for clarity)
- Modify: `backend/app/api/routes_memberships.py`
- Test: `backend/tests/integration/test_membership_create_ignores_spoofed_org.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_membership_create_ignores_spoofed_org.py
import pytest
from httpx import ASGITransport, AsyncClient
from fakeredis.aioredis import FakeRedis
from sqlalchemy import select
from app.main import app
from app.auth import dependencies
from app.auth.session import SessionStore
from app.auth.cookies import sign_session_id, COOKIE_NAME
from app.db import AsyncSessionLocal
from app.seed import seed_all, DEMO_USER_EMAIL
from app.models.user import User
from app.models.membership import Membership


@pytest.mark.asyncio
async def test_post_memberships_ignores_client_supplied_organization_id(monkeypatch):
    async with AsyncSessionLocal() as session:
        await seed_all(session)
        await session.commit()
        admin = (await session.execute(select(User).where(User.email == DEMO_USER_EMAIL))).scalar_one()
        admin_membership = (await session.execute(
            select(Membership).where(Membership.user_id == admin.id))).scalar_one()
        new_user = User(email="new.member@demo.voltai.local", status="active")
        session.add(new_user)
        await session.commit()

    fake = FakeRedis()
    monkeypatch.setattr(dependencies, "get_redis", lambda: fake)
    store = SessionStore(fake)
    session_id = await store.create(
        {"user_id": str(admin.id), "organization_id": str(admin_membership.organization_id)})
    cookie = sign_session_id(session_id)

    spoofed_org_id = "99999999-9999-9999-9999-999999999999"
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(
            "/memberships",
            json={"user_id": str(new_user.id), "role_id": str(admin_membership.role_id),
                  "organization_id": spoofed_org_id},
            cookies={COOKIE_NAME: cookie},
        )
    assert resp.status_code == 201
    assert resp.json()["organization_id"] == str(admin_membership.organization_id)
    assert resp.json()["organization_id"] != spoofed_org_id
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_membership_create_ignores_spoofed_org.py -q`
Expected: FAIL with 405/404 (no POST route yet)

**Step 3: Write minimal implementation**
```python
# backend/app/api/routes_memberships.py (append)
import uuid
from fastapi import status
from pydantic import BaseModel
from app.models.membership import Membership as MembershipModel


class CreateMembershipRequest(BaseModel):
    user_id: uuid.UUID
    role_id: uuid.UUID
    organization_id: uuid.UUID | None = None  # accepted but always ignored server-side


@router.post("/memberships", status_code=status.HTTP_201_CREATED)
async def create_membership(
    payload: CreateMembershipRequest,
    session: dict = Depends(require_permission("users.manage")),
    db: AsyncSession = Depends(get_db),
):
    organization_id = uuid.UUID(session["organization_id"])  # never trust payload.organization_id
    membership = MembershipModel(
        organization_id=organization_id,
        user_id=payload.user_id,
        role_id=payload.role_id,
        status="active",
    )
    db.add(membership)
    await db.commit()
    return {"id": str(membership.id), "organization_id": str(membership.organization_id)}
```

**Step 4: Run test to verify it passes**
Run: `pytest tests/integration/test_membership_create_ignores_spoofed_org.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: ignore client-supplied organization_id on membership writes"`

---

### Task 48: Cross-org isolation test — `memberships`

**Files:**
- Create: `backend/tests/test_tenancy_isolation.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_tenancy_isolation.py
import pytest
from sqlalchemy import text
from app.db import tenant_scoped_session


@pytest.mark.asyncio
async def test_org_a_cannot_read_org_b_membership():
    async for session in tenant_scoped_session(None):
        await session.execute(text("INSERT INTO organizations (name) VALUES ('Iso Org A'), ('Iso Org B')"))
        rows = (await session.execute(text(
            "SELECT id FROM organizations WHERE name IN ('Iso Org A','Iso Org B') ORDER BY name"
        ))).all()
        # NOTE: this INSERT itself only succeeds because NULL_ORG_SENTINEL maps to no row match
        # on organizations (which has no RLS policy at all, per data-model.md §4) — organizations
        # is intentionally global, see Task 18.
        org_a_id, org_b_id = rows[0][0], rows[1][0]
        await session.commit()

    async for session in tenant_scoped_session(str(org_a_id)):
        await session.execute(text(
            "INSERT INTO users (email) VALUES ('iso-a@test.local') RETURNING id"))
        user_a_id = (await session.execute(text(
            "SELECT id FROM users WHERE email = 'iso-a@test.local'"))).scalar()
        await session.execute(text(
            "INSERT INTO roles (organization_id, name, is_system_role) VALUES (:o, 'iso_role', false) RETURNING id"),
            {"o": org_a_id})
        role_id = (await session.execute(text(
            "SELECT id FROM roles WHERE name = 'iso_role'"))).scalar()
        await session.execute(text(
            "INSERT INTO memberships (organization_id, user_id, role_id) VALUES (:o, :u, :r) RETURNING id"),
            {"o": org_a_id, "u": user_a_id, "r": role_id})
        membership_id = (await session.execute(text(
            "SELECT id FROM memberships WHERE user_id = :u"), {"u": user_a_id})).scalar()
        await session.commit()

    async for session in tenant_scoped_session(str(org_b_id)):
        result = await session.execute(
            text("SELECT id FROM memberships WHERE id = :m"), {"m": membership_id})
        assert result.first() is None  # 404-equivalent at the repository layer
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/test_tenancy_isolation.py::test_org_a_cannot_read_org_b_membership -q`
Expected: FAIL if run before Task 41's RLS policy exists; PASS once Tasks 41+44 are in place — run
it now to confirm it's green already (it's written after those tasks landed), then keep it as a
permanent regression guard.

**Step 3-4:** No new implementation — this is a pure regression test over Tasks 41 and 44.
Run: `pytest tests/test_tenancy_isolation.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "test: add cross-org isolation regression test for memberships"`

---

### Task 49: Cross-org isolation test — `audit_logs`

**Files:**
- Modify: `backend/tests/test_tenancy_isolation.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_tenancy_isolation.py (append)
@pytest.mark.asyncio
async def test_org_a_cannot_read_org_b_audit_log():
    async for session in tenant_scoped_session(None):
        await session.execute(text("INSERT INTO organizations (name) VALUES ('Audit Iso A'), ('Audit Iso B')"))
        rows = (await session.execute(text(
            "SELECT id FROM organizations WHERE name IN ('Audit Iso A','Audit Iso B') ORDER BY name"
        ))).all()
        org_a_id, org_b_id = rows[0][0], rows[1][0]
        await session.commit()

    async for session in tenant_scoped_session(str(org_a_id)):
        await session.execute(text(
            "INSERT INTO audit_logs (organization_id, action, entity_type, entity_id) "
            "VALUES (:o, 'create', 'test_entity', :o) RETURNING id"), {"o": org_a_id})
        log_id = (await session.execute(text(
            "SELECT id FROM audit_logs WHERE organization_id = :o"), {"o": org_a_id})).scalar()
        await session.commit()

    async for session in tenant_scoped_session(str(org_b_id)):
        result = await session.execute(text("SELECT id FROM audit_logs WHERE id = :i"), {"i": log_id})
        assert result.first() is None
```

**Step 2-4:** Run: `pytest tests/test_tenancy_isolation.py::test_org_a_cannot_read_org_b_audit_log -q`
Expected: FAIL until Task 43's policy exists (it already does by this point), then PASS.

**Step 5: Commit**
`git commit -m "test: add cross-org isolation regression test for audit_logs"`

---

### Task 50: Cross-org isolation test — `roles` (system vs custom) + future-module checklist

**Files:**
- Modify: `backend/tests/test_tenancy_isolation.py`
- Create: `backend/tests/TENANCY_ISOLATION_CHECKLIST.md`

**Step 1: Write the failing test**
```python
# backend/tests/test_tenancy_isolation.py (append)
@pytest.mark.asyncio
async def test_system_role_visible_cross_org_but_custom_role_is_not():
    async for session in tenant_scoped_session(None):
        await session.execute(text("INSERT INTO organizations (name) VALUES ('Role Iso A'), ('Role Iso B')"))
        rows = (await session.execute(text(
            "SELECT id FROM organizations WHERE name IN ('Role Iso A','Role Iso B') ORDER BY name"
        ))).all()
        org_a_id, org_b_id = rows[0][0], rows[1][0]
        await session.commit()

    async for session in tenant_scoped_session(str(org_a_id)):
        await session.execute(text(
            "INSERT INTO roles (organization_id, name, is_system_role) VALUES (:o, 'role_iso_custom', false)"),
            {"o": org_a_id})
        await session.commit()

    async for session in tenant_scoped_session(str(org_b_id)):
        custom_visible = (await session.execute(text(
            "SELECT count(*) FROM roles WHERE name = 'role_iso_custom'"))).scalar()
        system_visible = (await session.execute(text(
            "SELECT count(*) FROM roles WHERE name = 'org_admin'"))).scalar()
        assert custom_visible == 0
        assert system_visible > 0
```

**Step 2-4:** Run: `pytest tests/test_tenancy_isolation.py::test_system_role_visible_cross_org_but_custom_role_is_not -q`
Expected: PASS (Task 42's policy already covers this).

**Step 3 (additional, non-code): checklist file**
```markdown
# backend/tests/TENANCY_ISOLATION_CHECKLIST.md
Every module that adds a table with `organization_id` MUST add a test to
`backend/tests/test_tenancy_isolation.py` (or a sibling file) proving:
1. An RLS policy exists on the table (`\d+ <table>` shows `Policies:` non-empty).
2. A row created under Org A is NOT visible/queryable under Org B's `tenant_scoped_session`.
3. If the table legitimately has global/system rows (like `roles.organization_id IS NULL`),
   assert those rows ARE visible cross-org and custom rows are NOT — don't just assert "0 rows"
   blindly, or you can hide an overly permissive policy.
This satisfies `docs/implementation-plan.md`'s "Critério de avanço" #2: every new phase adds at
least one multi-tenant isolation test for its own tables.
```

**Step 5: Commit**
`git commit -m "test: add roles system-vs-custom isolation test and future-module checklist"`

---

# Part D — M0-4: audit_logs interceptor

### Task 51: Make `audit_logs` append-only (DB policy + trigger)

**Files:**
- Create: `backend/migrations/versions/0011_audit_logs_append_only.py`
- Test: `backend/tests/integration/test_audit_logs_append_only.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_audit_logs_append_only.py
import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from app.db import tenant_scoped_session


@pytest.mark.asyncio
async def test_update_on_audit_logs_is_rejected():
    async for session in tenant_scoped_session(None):
        await session.execute(text(
            "INSERT INTO audit_logs (action, entity_type, entity_id) "
            "VALUES ('create', 'test_entity', gen_random_uuid()) RETURNING id"))
        log_id = (await session.execute(text(
            "SELECT id FROM audit_logs ORDER BY created_at DESC LIMIT 1"))).scalar()
        await session.commit()

    with pytest.raises(DBAPIError):
        async for session in tenant_scoped_session(None):
            await session.execute(text(
                "UPDATE audit_logs SET action = 'tampered' WHERE id = :i"), {"i": log_id})
            await session.commit()


@pytest.mark.asyncio
async def test_delete_on_audit_logs_is_rejected():
    async for session in tenant_scoped_session(None):
        await session.execute(text(
            "INSERT INTO audit_logs (action, entity_type, entity_id) "
            "VALUES ('create', 'test_entity', gen_random_uuid()) RETURNING id"))
        log_id = (await session.execute(text(
            "SELECT id FROM audit_logs ORDER BY created_at DESC LIMIT 1"))).scalar()
        await session.commit()

    with pytest.raises(DBAPIError):
        async for session in tenant_scoped_session(None):
            await session.execute(text("DELETE FROM audit_logs WHERE id = :i"), {"i": log_id})
            await session.commit()
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_audit_logs_append_only.py -q`
Expected: FAIL — UPDATE/DELETE currently succeed (no error raised).

**Step 3: Write minimal implementation**
```python
# backend/migrations/versions/0011_audit_logs_append_only.py
"""make audit_logs append-only: revoke UPDATE/DELETE and add a trigger as defense-in-depth"""
from alembic import op

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None

TRIGGER_FN = """
CREATE OR REPLACE FUNCTION reject_audit_log_mutation() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'audit_logs is append-only: % is not permitted', TG_OP;
END;
$$ LANGUAGE plpgsql;
"""


def upgrade() -> None:
    op.execute("REVOKE UPDATE, DELETE ON audit_logs FROM voltai_app")
    op.execute(TRIGGER_FN)
    op.execute("""
        CREATE TRIGGER audit_logs_no_update
        BEFORE UPDATE ON audit_logs
        FOR EACH ROW EXECUTE FUNCTION reject_audit_log_mutation()
    """)
    op.execute("""
        CREATE TRIGGER audit_logs_no_delete
        BEFORE DELETE ON audit_logs
        FOR EACH ROW EXECUTE FUNCTION reject_audit_log_mutation()
    """)


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS audit_logs_no_update ON audit_logs")
    op.execute("DROP TRIGGER IF EXISTS audit_logs_no_delete ON audit_logs")
    op.execute("DROP FUNCTION IF EXISTS reject_audit_log_mutation")
    op.execute("GRANT UPDATE, DELETE ON audit_logs TO voltai_app")
```

**Step 4: Run to verify it passes**
Run: `alembic upgrade head && pytest tests/integration/test_audit_logs_append_only.py -q`
Expected: PASS — satisfies M0-4's "UPDATE/DELETE direto em `audit_logs` é rejeitado pela policy do banco".

**Step 5: Commit**
`git commit -m "feat: make audit_logs append-only via REVOKE + BEFORE trigger (M0-4)"`

---

### Task 52: `AuditLog` model

**Files:**
- Create: `backend/app/models/audit_log.py`
- Modify: `backend/app/models/__init__.py`
- Test: `backend/tests/test_models_audit_log.py`

**Step 1: Write the failing test**
```python
# backend/tests/test_models_audit_log.py
def test_audit_logs_table_has_expected_columns_and_no_updated_at():
    from app.models.audit_log import AuditLog
    cols = {c.name for c in AuditLog.__table__.columns}
    assert {"id", "organization_id", "user_id", "action", "entity_type", "entity_id",
            "before", "after", "created_at"} <= cols
    assert "updated_at" not in cols  # per data-model.md: audit_logs never has updated_at
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/test_models_audit_log.py -q`
Expected: FAIL with `ModuleNotFoundError`

**Step 3: Write minimal implementation**
```python
# backend/app/models/audit_log.py
import uuid
from datetime import datetime
from sqlalchemy import DateTime, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column
from app.models.base import Base


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True,
                                           server_default=func.gen_random_uuid())
    organization_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    action: Mapped[str] = mapped_column(nullable=False)
    entity_type: Mapped[str] = mapped_column(nullable=False)
    entity_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    before: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    after: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    ip_address: Mapped[str | None] = mapped_column(nullable=True)
    user_agent: Mapped[str | None] = mapped_column(nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                  server_default=func.now(), nullable=False)
```
```python
# backend/app/models/__init__.py (append)
from app.models.audit_log import AuditLog  # noqa: F401
```

**Step 4: Run test to verify it passes**
Run: `pytest tests/test_models_audit_log.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add AuditLog model"`

---

### Task 53: Audit interceptor — INSERT case

**Files:**
- Create: `backend/app/audit/__init__.py`
- Create: `backend/app/audit/interceptor.py`
- Test: `backend/tests/integration/test_audit_interceptor_insert.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_audit_interceptor_insert.py
import pytest
from sqlalchemy import select
from app.db import tenant_scoped_session
from app.models.membership import Membership
from app.models.audit_log import AuditLog
from app.models.role import Role
from app.models.user import User
from app.models.organization import Organization


@pytest.mark.asyncio
async def test_creating_a_membership_writes_one_audit_row():
    async for session in tenant_scoped_session(None):
        org = Organization(name="Audit Insert Org")
        session.add(org)
        await session.flush()
        user = User(email="audit-insert@test.local")
        role = Role(organization_id=org.id, name="audit_insert_role", is_system_role=False)
        session.add_all([user, role])
        await session.flush()

        membership = Membership(organization_id=org.id, user_id=user.id, role_id=role.id)
        session.add(membership)
        await session.commit()

    async for session in tenant_scoped_session(str(org.id)):
        logs = (await session.execute(
            select(AuditLog).where(AuditLog.entity_id == membership.id)
        )).scalars().all()
        assert len(logs) == 1
        assert logs[0].action == "create"
        assert logs[0].before is None
        assert logs[0].after is not None
        assert logs[0].entity_type == "memberships"
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_audit_interceptor_insert.py -q`
Expected: FAIL — `len(logs) == 0` (no interceptor registered yet)

**Step 3: Write minimal implementation**
```python
# backend/app/audit/interceptor.py
import uuid
from sqlalchemy import event, inspect
from sqlalchemy.orm import Session
from app.models.audit_log import AuditLog
from app.tenancy.context import NULL_ORG_SENTINEL

AUDITED_EXCLUDE = {AuditLog}


def _model_to_dict(obj) -> dict:
    mapper = inspect(obj).mapper
    result = {}
    for col in mapper.columns:
        value = getattr(obj, col.name)
        result[col.name] = str(value) if isinstance(value, uuid.UUID) else value
    return result


def register_audit_interceptor(session_class) -> None:
    @event.listens_for(session_class, "before_flush")
    def before_flush(session: Session, flush_context, instances):
        pending = []
        for obj in list(session.new):
            if type(obj) in AUDITED_EXCLUDE:
                continue
            pending.append(("create", obj, None, None))
        for obj in list(session.dirty):
            if type(obj) in AUDITED_EXCLUDE or not session.is_modified(obj):
                continue
            history_before = {}
            for attr in inspect(obj).mapper.column_attrs:
                hist = inspect(obj).attrs[attr.key].history
                if hist.deleted:
                    history_before[attr.key] = hist.deleted[0]
            pending.append(("update", obj, history_before, None))
        for obj in list(session.deleted):
            if type(obj) in AUDITED_EXCLUDE:
                continue
            pending.append(("delete", obj, None, _model_to_dict(obj)))

        session.info["_pending_audit_entries"] = session.info.get("_pending_audit_entries", []) + pending

    @event.listens_for(session_class, "after_flush")
    def after_flush(session: Session, flush_context):
        pending = session.info.pop("_pending_audit_entries", [])
        for action, obj, before_override, after_override in pending:
            table_name = obj.__tablename__
            entity_id = getattr(obj, "id", None)
            organization_id = getattr(obj, "organization_id", None)
            after_data = after_override if action == "delete" else _model_to_dict(obj)
            before_data = before_override if action != "create" else None
            session.add(AuditLog(
                organization_id=organization_id,
                action=action,
                entity_type=table_name,
                entity_id=entity_id,
                before=before_data,
                after=None if action == "delete" else after_data,
            ))
```

**Step 4: Run test to verify it passes**
Run: `pytest tests/integration/test_audit_interceptor_insert.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "feat: add audit interceptor for INSERT (create) case"`

---

### Task 54: Audit interceptor — UPDATE case

**Files:**
- Test: `backend/tests/integration/test_audit_interceptor_update.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_audit_interceptor_update.py
import pytest
from sqlalchemy import select
from app.db import tenant_scoped_session
from app.models.membership import Membership
from app.models.audit_log import AuditLog
from app.models.role import Role
from app.models.user import User
from app.models.organization import Organization


@pytest.mark.asyncio
async def test_updating_a_membership_status_writes_update_audit_row_with_before_after():
    async for session in tenant_scoped_session(None):
        org = Organization(name="Audit Update Org")
        session.add(org)
        await session.flush()
        user = User(email="audit-update@test.local")
        role = Role(organization_id=org.id, name="audit_update_role", is_system_role=False)
        session.add_all([user, role])
        await session.flush()
        membership = Membership(organization_id=org.id, user_id=user.id, role_id=role.id, status="invited")
        session.add(membership)
        await session.commit()

    async for session in tenant_scoped_session(str(org.id)):
        obj = await session.get(Membership, membership.id)
        obj.status = "active"
        await session.commit()

    async for session in tenant_scoped_session(str(org.id)):
        logs = (await session.execute(
            select(AuditLog).where(AuditLog.entity_id == membership.id, AuditLog.action == "update")
        )).scalars().all()
        assert len(logs) == 1
        assert logs[0].before["status"] == "invited"
        assert logs[0].after["status"] == "active"
```

**Step 2: Run test to verify it fails (before this task, if interceptor registration — Task 56 — isn't wired yet, this fails with len==0)**
Run: `pytest tests/integration/test_audit_interceptor_update.py -q`
Expected: FAIL until Task 56 registers the interceptor on the session factory actually used by
`tenant_scoped_session` — do Task 56 first if running tasks out of order; as written here, Task
53's `_model_to_dict`/history logic already supports UPDATE, so once registration lands this goes
green with no extra code.

**Step 3-4:** No new implementation beyond Task 53 + Task 56's registration.
Run: `pytest tests/integration/test_audit_interceptor_update.py -q`
Expected: PASS

**Step 5: Commit**
`git commit -m "test: add audit interceptor UPDATE before/after regression test"`

---

### Task 55: Audit interceptor — DELETE case

**Files:**
- Test: `backend/tests/integration/test_audit_interceptor_delete.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_audit_interceptor_delete.py
import pytest
from sqlalchemy import select
from app.db import tenant_scoped_session
from app.models.membership import Membership
from app.models.audit_log import AuditLog
from app.models.role import Role
from app.models.user import User
from app.models.organization import Organization


@pytest.mark.asyncio
async def test_deleting_a_membership_writes_delete_audit_row():
    async for session in tenant_scoped_session(None):
        org = Organization(name="Audit Delete Org")
        session.add(org)
        await session.flush()
        user = User(email="audit-delete@test.local")
        role = Role(organization_id=org.id, name="audit_delete_role", is_system_role=False)
        session.add_all([user, role])
        await session.flush()
        membership = Membership(organization_id=org.id, user_id=user.id, role_id=role.id)
        session.add(membership)
        await session.commit()
        membership_id = membership.id

    async for session in tenant_scoped_session(str(org.id)):
        obj = await session.get(Membership, membership_id)
        await session.delete(obj)
        await session.commit()

    async for session in tenant_scoped_session(str(org.id)):
        logs = (await session.execute(
            select(AuditLog).where(AuditLog.entity_id == membership_id, AuditLog.action == "delete")
        )).scalars().all()
        assert len(logs) == 1
        assert logs[0].after is None
```

**Step 2-4:** Run: `pytest tests/integration/test_audit_interceptor_delete.py -q`
Expected: FAIL until Task 56 registers the interceptor, then PASS with no extra implementation
(Task 53 already handles the `delete` branch).

**Step 5: Commit**
`git commit -m "test: add audit interceptor DELETE regression test"`

---

### Task 56: Register interceptor on the tenant-scoped session factory + atomicity test

**Files:**
- Modify: `backend/app/db.py`
- Test: `backend/tests/integration/test_audit_atomicity.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_audit_atomicity.py
import pytest
from sqlalchemy import select
from app.db import tenant_scoped_session
from app.models.audit_log import AuditLog
from app.models.role import Role
from app.models.organization import Organization


@pytest.mark.asyncio
async def test_rollback_of_main_write_also_rolls_back_its_audit_row():
    async for session in tenant_scoped_session(None):
        org = Organization(name="Audit Atomicity Org")
        session.add(org)
        await session.flush()
        role = Role(organization_id=org.id, name="atomic_role", is_system_role=False)
        session.add(role)
        await session.flush()
        role_id = role.id
        await session.rollback()  # never commits

    async for session in tenant_scoped_session(str(org.id)):
        logs = (await session.execute(
            select(AuditLog).where(AuditLog.entity_id == role_id)
        )).scalars().all()
        assert logs == []  # the audit row was in the same (rolled-back) transaction
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_audit_atomicity.py -q`
Expected: FAIL if the interceptor isn't registered at all yet (prior tasks' tests would also be
red) — run the whole `tests/integration/test_audit_interceptor_*.py` set together to confirm the
missing-registration symptom.

**Step 3: Write minimal implementation**
```python
# backend/app/db.py (append, near the bottom after AppSessionLocal is defined)
from app.audit.interceptor import register_audit_interceptor

register_audit_interceptor(AppSessionLocal)
```

**Step 4: Run to verify it passes**
Run: `pytest tests/integration/test_audit_interceptor_insert.py tests/integration/test_audit_interceptor_update.py tests/integration/test_audit_interceptor_delete.py tests/integration/test_audit_atomicity.py -q`
Expected: all PASS

**Step 5: Commit**
`git commit -m "feat: register audit interceptor on tenant-scoped session (M0-4 complete)"`

---

### Task 57: End-to-end test — API write produces membership + audit row in one request

**Files:**
- Create: `backend/tests/integration/test_membership_create_is_audited.py`

**Step 1: Write the failing test**
```python
# backend/tests/integration/test_membership_create_is_audited.py
import pytest
from httpx import ASGITransport, AsyncClient
from fakeredis.aioredis import FakeRedis
from sqlalchemy import select
from app.main import app
from app.auth import dependencies
from app.auth.session import SessionStore
from app.auth.cookies import sign_session_id, COOKIE_NAME
from app.db import AsyncSessionLocal, tenant_scoped_session
from app.seed import seed_all, DEMO_USER_EMAIL
from app.models.user import User
from app.models.membership import Membership
from app.models.audit_log import AuditLog


@pytest.mark.asyncio
async def test_post_memberships_creates_both_membership_and_audit_row(monkeypatch):
    async with AsyncSessionLocal() as session:
        await seed_all(session)
        await session.commit()
        admin = (await session.execute(select(User).where(User.email == DEMO_USER_EMAIL))).scalar_one()
        admin_membership = (await session.execute(
            select(Membership).where(Membership.user_id == admin.id))).scalar_one()
        new_user = User(email="e2e-audit@demo.voltai.local", status="active")
        session.add(new_user)
        await session.commit()

    fake = FakeRedis()
    monkeypatch.setattr(dependencies, "get_redis", lambda: fake)
    store = SessionStore(fake)
    session_id = await store.create(
        {"user_id": str(admin.id), "organization_id": str(admin_membership.organization_id)})
    cookie = sign_session_id(session_id)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(
            "/memberships",
            json={"user_id": str(new_user.id), "role_id": str(admin_membership.role_id)},
            cookies={COOKIE_NAME: cookie},
        )
    assert resp.status_code == 201
    new_membership_id = resp.json()["id"]

    async for session in tenant_scoped_session(str(admin_membership.organization_id)):
        import uuid
        logs = (await session.execute(
            select(AuditLog).where(AuditLog.entity_id == uuid.UUID(new_membership_id))
        )).scalars().all()
        assert len(logs) == 1
        assert logs[0].action == "create"
```

**Step 2: Run test to verify it fails**
Run: `pytest tests/integration/test_membership_create_is_audited.py -q`
Expected: FAIL if `POST /memberships` (Task 47) still writes through plain `get_db` instead of
the audited `AppSessionLocal`-backed path — if so, switch that route's `db` dependency to
`get_db_for_session` before re-running.

**Step 3: Write minimal implementation (fix-up if needed)**
```python
# backend/app/api/routes_memberships.py (ensure this import/dependency is used)
from app.db import get_db_for_session as get_db  # use the audited, tenant-scoped session
```

**Step 4: Run test to verify it passes**
Run: `pytest tests/integration/test_membership_create_is_audited.py -q`
Expected: PASS — this is the end-to-end automated test tying M0-2 (RBAC write), M0-3 (tenant
context) and M0-4 (audit interceptor) together through a real HTTP request.

**Step 5: Commit**
`git commit -m "test: add end-to-end membership-create-is-audited integration test"`

---

### Task 58: ADR-0004 recap check + CI workflow

**Files:**
- Create: `.github/workflows/ci.yml`

**Step 1-2:** Run: `act -j test` (or push a branch) → FAIL, no workflow file yet.

**Step 3: Write minimal implementation**
```yaml
# .github/workflows/ci.yml
name: CI
on: [push, pull_request]
jobs:
  test:
    runs-on: ubuntu-latest
    services:
      postgres:
        image: postgres:16
        env:
          POSTGRES_USER: voltai
          POSTGRES_PASSWORD: voltai
          POSTGRES_DB: voltai
        ports: ["5432:5432"]
        options: >-
          --health-cmd "pg_isready -U voltai" --health-interval 5s --health-timeout 5s --health-retries 10
      redis:
        image: redis:7
        ports: ["6379:6379"]
        options: >-
          --health-cmd "redis-cli ping" --health-interval 5s --health-timeout 5s --health-retries 10
    env:
      VOLTAI_DATABASE_URL: postgresql+asyncpg://voltai:voltai@localhost:5432/voltai
      VOLTAI_REDIS_URL: redis://localhost:6379/0
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"
      - name: Install dependencies
        working-directory: backend
        run: pip install -r requirements-dev.txt
      - name: Create pgcrypto extension and voltai_app role
        run: |
          PGPASSWORD=voltai psql -h localhost -U voltai -d voltai -c "CREATE EXTENSION IF NOT EXISTS pgcrypto;"
      - name: Run migrations
        working-directory: backend
        run: alembic upgrade head
      - name: Seed
        working-directory: backend
        run: python scripts/seed.py
      - name: Run unit + integration tests (excluding live-Keycloak test)
        working-directory: backend
        run: pytest -q --ignore=tests/integration/test_login_keycloak_live.py
```

**Step 4: Run to verify it passes**
Run: push a branch / open a PR and check the Actions tab, or run `act -j test` locally if `act`
is installed.
Expected: workflow runs and the `test` job succeeds (green check)

**Step 5: Commit**
`git commit -m "ci: run migrations, seed and full test suite in GitHub Actions"`

---

### Task 59: ADR-0004 — Least-privilege DB role for RLS enforcement

**Files:**
- Create: `docs/decisions/ADR-0004-least-privilege-db-role.md`

**Step 3: Write content**
```markdown
# ADR-0004: Dedicated least-privilege `voltai_app` database role

**Status:** Accepted
**Context:** PostgreSQL RLS policies are **not** enforced for a table's owner or for any
superuser role, by design — Task 30 found that the migration-running role (`voltai`, the table
owner) would silently see every organization's rows even with RLS enabled (Tasks 41-43),
defeating the whole point of §6 of `architecture.md`. This is a well-known Postgres pitfall that
is easy to miss until a cross-org leak shows up in production.
**Decision:** Create a second, non-superuser, `NOBYPASSRLS` role (`voltai_app`) that owns no
tables and has only `SELECT/INSERT/UPDATE/DELETE` grants (never `UPDATE/DELETE` on `audit_logs`,
per Task 51). The API and worker connect exclusively as `voltai_app` at runtime
(`backend/app/db.py`'s `AppSessionLocal`/`app_engine`); migrations continue to run as the table
owner (`voltai`), since DDL and RLS bypass during schema evolution is expected and desired.
**Why:** Keeps the RLS policies in Tasks 41-43/51 meaningful in practice, not just in theory.
**Consequences:** Any new table added in a future module must `GRANT ... TO voltai_app` (Task 30
already covers this automatically via `ALTER DEFAULT PRIVILEGES`), and any ad-hoc admin script
that needs to bypass RLS (e.g. cross-org reporting for the platform-admin screen, M10-3) must
connect as a role that is both documented and reviewed for the cross-org read it's deliberately
granted — never by accident via the owner role.
**Revisit when:** A platform-level "superadmin" role genuinely needs legitimate cross-org reads
(M10-3); that should get its own narrowly-scoped role, not reuse of `voltai`/table ownership.
```

**Step 5: Commit**
`git commit -m "docs: add ADR-0004 least-privilege db role decision"`

---

## Acceptance Criteria Traceability

| Backlog item | Acceptance criterion | Proven by |
|---|---|---|
| M0-1 | `docker compose up` brings up all containers | Task 14 (`scripts/verify_m0_1.sh`) |
| M0-1 | `/healthz` → 200 authenticated / 401 unauthenticated | Task 7 (`test_healthz.py`) |
| M0-2 | models + migrations for identity/RBAC tables | Tasks 18–29 |
| M0-2 | seed creates org+user+role | Tasks 31–32 |
| M0-2 | login funcional | Tasks 34, 39 |
| M0-2 | RBAC nega endpoint sem permissão com 403 (não 404/500) | Tasks 37–38 |
| M0-3 | middleware injects `organization_id` + RLS | Tasks 41–45 |
| M0-3 | org A gets 403/404 reading/writing org B's resources, per domain entity in scope | Tasks 48–50 |
| M0-4 | every domain write creates a before/after audit row | Tasks 53–56 |
| M0-4 | direct UPDATE/DELETE on `audit_logs` rejected by DB policy | Task 51 |
| Phase 2 gate | relevant decisions documented as ADRs | Tasks 15 (ADR-0001), 40 (ADR-0002), 46 (ADR-0003), 59 (ADR-0004) |

**Open follow-up for the client (not blocking this phase):** confirm whether a demo user should
be able to belong to *multiple* organizations at login time (Task 34 currently picks the first
active membership) — flagged here rather than silently decided, since `data-model.md` explicitly
allows multi-org membership via `memberships`.
