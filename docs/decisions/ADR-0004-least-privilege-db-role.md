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
