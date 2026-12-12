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
