# ADR-0007: Bill parsing stays synchronous-in-request for V1 (no RQ worker wiring yet)

**Status:** Accepted
**Context:** `architecture.md` §2-3 lists "parsing de PDF" as a reason Redis+RQ workers exist, and
`user-journeys.md` Jornada 2 step 2 describes bill upload as "enfileira parsing assíncrono; tela
mostra estado de carregamento com progresso." `rq==1.16.2` has been present in
`backend/requirements.txt` since Fase 1 but has never been wired to anything in `backend/app/` —
no worker process, no job-enqueue route, no job-status polling contract exists anywhere in this
codebase as of Fase 4.
**Decision:** Fase 4's bill upload route (`POST /energy-bills/import`) parses the uploaded file
synchronously inside the request, exactly like Fase 3's `POST /meters/import-readings` already
does for meter readings. The response returns the finished `ingestion_batch` status (and the
created `energy_bills` row, if parsing succeeded) directly in the `201` body. No RQ worker, job
queue route, or polling UI is introduced in this phase.
**Why:** V1's parser (per this phase's Assumption #3) is a deterministic CSV-template parser with
the same cost profile as Fase 3's reading-CSV import — there is no actual slow operation (no real
PDF rendering, no OCR, no network call to an external extraction service) that would justify
asynchronous execution yet. Building the RQ plumbing now — a worker process, a job-status
contract, and test harnessing for it, none of which exist anywhere in this repo today — would be a
substantial, under-tested addition whose entire justification (slow PDF/OCR parsing) doesn't exist
in this phase. That plumbing would very likely need to be rewritten once real PDF/OCR parsing
lands anyway, since the actual bottleneck and failure modes of a real extraction pipeline will
shape the job contract more usefully than a synchronous CSV parser's absence of one can.
**Consequences:** Tela 9's "loading state" is simply the browser's natural pending-fetch UI while
awaiting the `POST` response, not a polling loop against a `processing` batch — acceptable for a
CSV-sized upload. `GET /ingestion-batches/{batch_id}` (built in Fase 3, unchanged here) remains
available and requires no changes to support a future polling-based flow once a worker exists.
This does not reopen or contradict `architecture.md`'s decision to use Redis+RQ for genuinely long
tasks — it is a sequencing choice about *when* real asynchronous parsing work begins, mirroring
ADR-0006's "defer MinIO" reasoning for the same kind of premature-infrastructure concern.
**Revisit when:** A real PDF/OCR parser (or any extraction step slow enough to risk request
timeouts) is introduced — at that point, wire an actual RQ worker, a job-status contract, and a
polling (or WebSocket/SSE) UI update for tela 9, informed by that real parser's actual failure
modes and latency, rather than guessing at them now.
