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
