# ADR-0003: RLS enforcement via `SET LOCAL app.current_org` per transaction

**Status:** Accepted
**Context:** `architecture.md` §6 mandates RLS as defense-in-depth, but not *how* the Postgres
session variable is set given a pooled async connection (`asyncpg` connections are reused across
requests by SQLAlchemy's pool).
**Decision:** Every authenticated request opens one DB transaction (`session.begin()`) and the
very first statement in it is `SELECT set_config('app.current_org', '<uuid or null-sentinel>', true)`
— the parameterized equivalent of `SET LOCAL app.current_org = ...`, used because `SET`/`SET LOCAL`
statements do not accept bind parameters under `asyncpg`. The third argument (`true`) makes the
setting transaction-scoped, exactly like `SET LOCAL`: Postgres resets it automatically at
COMMIT/ROLLBACK, so a pooled connection can never leak one request's org context into the next
request that happens to reuse the same physical connection.
**Why not plain `SET`:** `SET` (session-level) would persist on the pooled connection after the
request ends, silently granting the next request (possibly a different organization) the wrong
tenant context — a critical isolation bug that is easy to introduce and hard to notice in tests
that always open a fresh connection.
**Consequences:** Every authenticated route must go through `get_db_for_session`/
`tenant_scoped_session`, never the raw `get_db`. Code review and `backend/tests/` should keep
flagging any new route that imports `get_db` directly instead of the tenant-scoped variant.
