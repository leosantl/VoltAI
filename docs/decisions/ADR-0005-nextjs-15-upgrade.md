# ADR-0005: Frontend framework version — Next.js 15.x instead of 14.x

**Status:** Accepted (reversible)

**Context:** `docs/architecture.md` specifies Next.js 14 as the frontend framework. The Fase 2
implementation plan (Task 13) pinned `next@14.2.15` to scaffold the placeholder frontend. During
review of that task, `npm audit` against the installed dependency tree showed `next` itself
flagged **critical** for a bundle of advisories not backported to any 14.x release, including:

- GHSA-p293-qw3h-jr36 — unauthenticated RCE on Windows-hosted servers (fixed only at 15.5.24+)
- GHSA-2xp9-vwfh-vxw4 / GHSA-2464-fhr4-w9xw — unauthenticated RCE in the Image Optimization API
  via crafted AVIF/SVG input (fixed only at 15.5.16+/15.5.27+)
- Several additional medium/high DoS and cache-poisoning advisories, none backported past 14.x.

A first correction (bumping `14.2.15` → `14.2.35`) only fixed the one advisory that *was*
backported to the 14.x line (GHSA-f82v-jwr5-mffw, a critical middleware authorization bypass).
The remaining critical RCE-class findings on the `next` package itself have no fix inside 14.x.

**Decision:** Upgrade the frontend to `next@15.5.29` (the latest stable 15.x release at the time
of this decision) and `react`/`react-dom@18.3.1` (Next 15 still supports React 18.3, no React 19
migration required). This resolves every `next`-specific advisory currently known; only a
vendored `postcss` finding remains, which is internal to Next's own build pipeline (not invoked
by application code with user input) and has no fix available inside any Next 14/15 release —
only a Next 16 major upgrade addresses it, which is deferred to a future, deliberate decision.

**Why now and not deferred to Fase 12 (security review):** This decision point coincided with
the very first frontend commit — a placeholder page with zero application logic, zero routes
beyond `/`, and no use of the Image Optimization API. The cost of upgrading was therefore a
one-line version bump plus a clean re-verified build (`npm install`, `tsc --noEmit`, `next
build`, and a real `next start` + `curl` smoke test, all re-run and passing). Deferring a
critical, unauthenticated RCE on the chosen framework to a security review many phases away,
when fixing it today costs nothing, would not be a defensible tradeoff.

**Consequences:**
- `docs/architecture.md`'s "Next.js" stack entry should be read as "Next.js 15.x" going forward;
  this ADR is the record of record for that correction, superseding the table's literal "Next.js"
  entry (the table itself is not being hand-edited to avoid merge noise against the Fase 1
  planning documents, which remain under the client's prior approval).
- Next.js 15's breaking changes (async `cookies()`/`headers()`/`params` APIs, caching defaults)
  do not affect any code written so far (the placeholder page uses neither), so no migration work
  was needed. Future tasks that touch these APIs should write them against Next 15's async
  contract from the start, not Next 14's.
- The residual vendored-`postcss` finding is carried forward to the Fase 12 (Testes, segurança e
  implantação comercial) security review, alongside the already-flagged Dockerfile hardening
  items (non-root user, `.dockerignore`, multi-stage build) from Task 8's review.

**Revisit when:** A Next.js 16 stable release is evaluated for the postcss fix, or if a future
dependency requires React 19 (Next 15 supports both; no forced migration yet).
