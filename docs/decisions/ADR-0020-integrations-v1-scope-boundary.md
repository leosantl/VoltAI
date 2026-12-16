# ADR-0020: `integrations` V1 is restricted to modbus_tcp/mqtt, and `credential_ref` is an opaque, non-vault-backed reference

**Status:** Accepted
**Context:** `data-model.md`'s own prose for `integrations` lists seven `type` values
(`modbus_tcp|mqtt|bacnet|opc_ua|manufacturer_api|bms|ems`) and describes `credential_ref` as "uma
referência a um cofre, não o segredo." M8-1's own acceptance criterion asks only for "interface
comum de conector + implementação de referência Modbus TCP e MQTT" — two reference
implementations, not seven. `architecture.md` §9 lists "gestão de credenciais de integrações
IoT/terceiros em cofre... nunca em texto puro" as a security requirement, but no secrets-manager
product is configured anywhere in this codebase (a live grep of `backend/app` for
`vault`/`hashicorp`/`aws_secrets`/`kms` returns zero hits), mirroring exactly the situation
ADR-0017 (no SMTP provider) and ADR-0018 (no climate-data provider) already resolved the same way.
**Decision:**
1. `integrations.type`'s `CHECK` constraint allows **only** `('modbus_tcp','mqtt')` — narrower
   than `data-model.md`'s own prose, not wider. The other five values do not appear anywhere in
   this phase's code, not even as unused schema-only placeholders (unlike `baselines.method`'s
   `IPMVP_B/C/D`, which at least exist in that table's own `CHECK` constraint for forward
   compatibility) — a later phase that ships a BACnet or OPC-UA reference connector does its own
   additive migration widening this constraint, the exact same shape as `meters.integration_id`'s
   own deferred FK (Task 6).
2. `credential_ref` is stored and returned as an **opaque string, verbatim** — this phase never
   resolves it to an actual secret, never calls a vault API, and never accepts a raw credential
   value in any request body field named anything resembling a password/token/API key. The column
   exists so the *shape* of "a reference, not the secret" is already correct in the schema and API
   contract; the real vault product/flow is a client infrastructure decision this plan does not
   make unilaterally, following ADR-0017/ADR-0018's own precedent exactly.
**Why not even a stub vault call:** there is no secrets-manager product configured in this
codebase at all, so a "stub" call would either silently no-op (dishonest — it would look
implemented) or require picking a provider/credential scheme now, which is out of this phase's
scope.
**Consequences:** an organization that needs BACnet/OPC-UA/a manufacturer API/a BMS/an EMS
integration in V1 has no path to configure one — `POST /integrations` with any of those five
`type` values is rejected at the route layer (422, mirroring every other "unsupported enum value"
rejection in this codebase) before the request even reaches the database's own `CHECK` constraint.
`credential_ref`'s value is only as safe as whatever opaque string the organization chooses to
store there today — this phase provides no encryption-at-rest guarantee beyond the database's own
(`architecture.md` §9's "criptografia nativa do banco... + pgcrypto para campos sensíveis," which
this phase does not additionally wire for this specific column).
**Revisit when:** the client picks and contracts a secrets-manager product, at which point a new
ADR should define how `credential_ref` is actually resolved to a usable secret at connect time
(and whether that happens in this backend process, in a separate credential-broker service, or via
a sidecar) — never by relaxing this one to store a plaintext secret directly. A connector for one
of the five excluded `type` values gets its own additive migration + its own reference
implementation, following this phase's `ModbusTCPConnector`/`MQTTConnector` shape (an ABC
subclass, an injected client, full fake-injectable test coverage) rather than a special case.
