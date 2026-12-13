# ADR-0006: Local filesystem object storage behind a `FileStorage` interface (dev-mode)

**Status:** Accepted
**Context:** `architecture.md` §3 already decided object storage should be S3-compatible
(MinIO in dev, S3/R2 in production), but neither Fase 1 nor Fase 2 actually scaffolded any
object storage service — `docker-compose.yml` has no MinIO/S3 container, and no `files`-handling
code exists. M1-3 (manual spreadsheet ingestion) is the first feature in the codebase that needs
to durably store an uploaded file ("arquivo original preservado em `files`, nunca descartado" —
`backlog.md`, M2-1, the same principle applies here one phase early for the reading-import CSV).
**Decision:** Introduce a `FileStorage` abstract interface (`backend/app/storage/base.py`) with
exactly one implementation for now, `LocalFileStorage` (`backend/app/storage/local.py`), which
writes under a configurable local directory (`settings.file_storage_dir`, default
`./var/storage`, overridable via `VOLTAI_FILE_STORAGE_DIR`). `get_file_storage()` is the single
factory function all callers use; no caller ever imports `LocalFileStorage` directly.
**Why not stand up MinIO now:** Fase 3's only object-storage consumer is a single upload
endpoint for small CSV files. Adding a new Docker Compose service, a client SDK dependency, and
bucket/credential provisioning for that is disproportionate to this phase's scope, and would be
thrown away in favor of the real `S3FileStorage` implementation anyway once Fase 4's
heavier bill-PDF storage needs land. This does not reopen or contradict `architecture.md`'s
decision — it is a sequencing choice about *when* to wire the already-decided backend, scoped
explicitly as a dev-mode default.
**Consequences:** `files.bucket_key` values are local filesystem paths, not real S3 keys, until
an `S3FileStorage` is written; nothing that depends on `files.bucket_key`'s *format* (nothing
does yet) needs to change when that happens, only `get_file_storage()`'s internals. Production
deployment **must not** ship with `LocalFileStorage` (no durability, no multi-instance sharing) —
this is flagged here explicitly so it isn't missed before go-live (Fase 12's security review
should check this).
**Revisit when:** Fase 4 (bill PDF storage) or Fase 12 (commercial deployment review) — whichever
comes first forces writing `S3FileStorage` and switching `get_file_storage()`'s default.
