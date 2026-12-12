# VoltAI Enterprise — Modelo de Dados (Fase 1)

Status: **proposta para aprovação**. Tipos exatos podem mudar na migration real; o que não deve
mudar sem nova aprovação são as relações, a obrigatoriedade de `organization_id` e os tipos
monetários.

## 1. Convenções

- Chave primária: `id uuid default gen_random_uuid()` em todas as tabelas.
- Toda tabela de domínio (exceto `organizations` e tabelas puramente globais como
  `permissions`) tem `organization_id uuid not null references organizations(id)`.
- Toda tabela tem `created_at timestamptz not null default now()` e `updated_at timestamptz not
  null default now()`.
- Valores monetários: `numeric(14,2)` (nunca float). Quantidades de energia: `numeric(14,3)` com
  `unit text` explícito (kWh, kW, m³ para dados correlatos, etc.) — nunca uma unidade implícita.
- Proveniência: toda tabela de fato (leituras, faturas, anomalias, previsões, recomendações)
  tem `data_source_id` e/ou `ingestion_batch_id` apontando para a origem do dado.
- Soft delete não é usado; exclusão lógica é feita via `status`/`is_active` explícito, e
  exclusão física é restrita a fluxos de LGPD, sempre registrada em `audit_logs`.

## 2. ERD

```mermaid
erDiagram
  ORGANIZATIONS ||--o{ MEMBERSHIPS : has
  USERS ||--o{ MEMBERSHIPS : has
  ROLES ||--o{ MEMBERSHIPS : grants
  ROLES ||--o{ ROLE_PERMISSIONS : has
  PERMISSIONS ||--o{ ROLE_PERMISSIONS : granted_by

  ORGANIZATIONS ||--o{ REGIONS : has
  ORGANIZATIONS ||--o{ SITES : has
  REGIONS ||--o{ SITES : contains

  SITES ||--o{ UTILITY_ACCOUNTS : has
  SITES ||--o{ METERS : has
  UTILITY_ACCOUNTS ||--o{ ENERGY_BILLS : has
  UTILITY_ACCOUNTS ||--o{ TARIFFS : priced_by

  ENERGY_BILLS ||--o{ BILL_LINE_ITEMS : contains
  ENERGY_BILLS }o--|| TARIFFS : references

  METERS ||--o{ METER_READINGS : produces

  ORGANIZATIONS ||--o{ DATA_SOURCES : has
  DATA_SOURCES ||--o{ INGESTION_BATCHES : produces
  INGESTION_BATCHES ||--o{ ENERGY_BILLS : creates
  INGESTION_BATCHES ||--o{ METER_READINGS : creates
  INGESTION_BATCHES ||--o{ FILES : attaches

  SITES ||--o{ ANOMALIES : detected_at
  METERS ||--o{ ANOMALIES : detected_on

  SITES ||--o{ FORECASTS : projected_for

  ANOMALIES ||--o{ RECOMMENDATIONS : triggers
  SITES ||--o{ RECOMMENDATIONS : applies_to
  RECOMMENDATIONS ||--o{ ACTION_PLANS : tracked_by
  ACTION_PLANS ||--o{ SAVINGS_MEASUREMENTS : verified_by

  ORGANIZATIONS ||--o{ NOTIFICATIONS : receives
  USERS ||--o{ NOTIFICATIONS : addressed_to

  ORGANIZATIONS ||--o{ INTEGRATIONS : configures
  INTEGRATIONS ||--o{ METERS : feeds

  ORGANIZATIONS ||--o{ AUDIT_LOGS : logs
  USERS ||--o{ AUDIT_LOGS : performs

  ORGANIZATIONS ||--o{ FILES : owns
```

## 3. Dicionário de dados (entidades mínimas do prompt mestre)

### organizations
Tenant raiz. `id, name, legal_id (CNPJ), sector, status (trial|active|suspended), timezone,
retention_policy jsonb, created_at, updated_at`. Sem `organization_id` (é a raiz do isolamento).

### users
Identidade global da pessoa (pode pertencer a várias organizações via `memberships`).
`id, email (unique), full_name, auth_provider_subject (id no OIDC), mfa_enrolled boolean,
status (active|disabled), last_login_at`. Sem `organization_id`.

### memberships
Vínculo usuário↔organização↔papel. `id, organization_id, user_id, role_id, status
(invited|active|removed), invited_by_user_id, joined_at`. Unique `(organization_id, user_id)`.

### roles
`id, organization_id (null = papel de sistema, reutilizável por todas as orgs), name
(ex.: org_admin, facility_manager, auditor, executive_viewer), is_system_role boolean`.

### permissions
Catálogo global de permissões (`id, code` ex.: `bills.audit`, `anomalies.resolve`,
`sites.write`, `users.manage`, `integrations.manage`). Sem `organization_id`.

### role_permissions
Tabela de junção `roles`↔`permissions` (`role_id, permission_id`).

### regions
Agrupamento geográfico/organizacional de sites. `id, organization_id, name, parent_region_id
(hierarquia opcional)`.

### sites
A unidade consumidora (loja, hospital, campus, fábrica...). `id, organization_id, region_id,
name, type (retail|hospital|university|industrial|...), address, area_m2, occupancy_profile
jsonb, operating_hours jsonb, status (active|inactive), authorized_demand_kw`.

### utility_accounts
Conta/contrato com a concessionária para um site (um site pode ter mais de uma, ex.: energia +
água, ou múltiplos medidores de concessionária). `id, organization_id, site_id, utility_provider
name, account_number, commodity (electricity|water|gas), status`.

### meters
Medidor físico ou virtual associado a um site (e opcionalmente a um `utility_account` quando é o
medidor de faturamento). `id, organization_id, site_id, utility_account_id (nullable),
integration_id (nullable — quando alimentado por IoT), serial_number, meter_type
(utility_billing|submeter|equipment), unit (kWh|kW|m3), status`.

### meter_readings
Série temporal. `id, organization_id, meter_id, ts timestamptz, value numeric(14,3), unit,
reading_type (interval|cumulative|demand), quality (good|suspect|estimated),
data_source_id, ingestion_batch_id`. Candidata a hypertable TimescaleDB particionada por `ts`.
Index obrigatório: `(meter_id, ts)`.

### energy_bills
Fatura importada. `id, organization_id, utility_account_id, ingestion_batch_id, reference_month
date, issue_date, due_date, total_amount numeric(14,2), total_consumption numeric(14,3), unit,
tariff_id (nullable até auditoria), status (imported|under_review|audited|disputed|paid),
source_file_id (-> files)`.

### bill_line_items
Linhas de cobrança de uma fatura (energia, demanda, bandeira tarifária, impostos, multas...).
`id, organization_id, energy_bill_id, description, category (energy|demand|tax|fee|penalty|
other), quantity numeric(14,3), unit_price numeric(14,4), amount numeric(14,2)`.

### tariffs
Estrutura tarifária vigente para um `utility_account` em um período. `id, organization_id,
utility_account_id, modality (convencional|branca|verde|azul), effective_from, effective_to,
rates jsonb (postos tarifários, bandeiras, valores por kWh/kW), source (ex.: resolução da
ANEEL/concessionária)`.

### data_sources
Origem lógica de um dado (upload manual, conector IoT X, planilha Y). `id, organization_id,
type (manual_upload|spreadsheet|iot_connector|api), name, integration_id (nullable)`.

### ingestion_batches
Execução de uma importação. `id, organization_id, data_source_id, status (pending|processing|
succeeded|failed|partially_failed), started_at, finished_at, error_summary, row_count,
error_count`.

### anomalies
Saída do motor de detecção. `id, organization_id, site_id, meter_id (nullable),
detected_at, period_start, period_end, anomaly_type (spike|night_consumption|drift|
cross_site_deviation), severity (low|medium|high|critical), estimated_impact_amount
numeric(14,2), confidence numeric(5,4), methodology_version, assumptions jsonb,
data_source_ids uuid[], status (open|investigating|resolved|dismissed), explanation_text`.

### forecasts
Saída do motor de previsão. `id, organization_id, site_id, metric (consumption|cost|demand),
horizon (monthly|annual), period_start, period_end, predicted_value numeric(14,3),
confidence_low numeric(14,3), confidence_high numeric(14,3), methodology_version,
scenario_id (nullable — para simulações), generated_at`.

### recommendations
Oportunidade de eficiência. `id, organization_id, site_id, anomaly_id (nullable — pode nascer de
uma anomalia ou de análise de eficiência direta), title, description, estimated_savings_amount
numeric(14,2), estimated_savings_kwh numeric(14,3), confidence numeric(5,4), priority_score
numeric(6,3) (determinístico: impacto × confiança × facilidade), status (proposed|approved|
in_progress|done|rejected), owner_user_id (nullable)`.

### action_plans
Plano de ação para uma recomendação aprovada. `id, organization_id, recommendation_id, title,
owner_user_id, due_date, status (planned|in_progress|completed|overdue|cancelled),
started_at, completed_at`.

### savings_measurements
Resultado de M&V para um `action_plan`. `id, organization_id, action_plan_id, baseline_id (fk
interna para o registro de linha de base), method (IPMVP_A|IPMVP_B|IPMVP_C|IPMVP_D),
period_start, period_end, baseline_consumption numeric(14,3), adjusted_baseline_consumption
numeric(14,3) (após ajuste climático/produção/ocupação), actual_consumption numeric(14,3),
estimated_savings numeric(14,3), verified_savings numeric(14,3) (nullable até verificação),
savings_type (estimated|verified), adjustment_factors jsonb, evidence_file_ids uuid[]`.

### notifications
`id, organization_id, user_id (destinatário), type (anomaly_alert|bill_due|action_plan_overdue|
integration_down|system), severity (info|warning|critical), title, body, related_entity_type,
related_entity_id, channel (in_app|email), status (pending|sent|acknowledged|escalated),
acknowledged_at, escalated_to_user_id`.

### files
Metadado de arquivo em object storage. `id, organization_id, bucket_key, original_filename,
mime_type, size_bytes, uploaded_by_user_id, purpose (bill_source|evidence|export|other)`.

### integrations
Configuração de conector/integração externa. `id, organization_id, type (modbus_tcp|mqtt|
bacnet|opc_ua|manufacturer_api|bms|ems), name, config jsonb (endpoints, mapeamentos — nunca
credenciais em claro), credential_ref (referência a um cofre, não o segredo), status (active|
inactive|error), last_heartbeat_at, health_status (healthy|degraded|down)`.

### audit_logs
Append-only. `id, organization_id (nullable para ações de nível de plataforma), user_id
(nullable para ações de sistema), action, entity_type, entity_id, before jsonb, after jsonb,
ip_address, user_agent, created_at`. Nunca tem `updated_at`/UPDATE permitido por policy de banco.

## 4. Isolamento multi-tenant no banco

- RLS habilitada em toda tabela com `organization_id`, policy padrão:
  `USING (organization_id = current_setting('app.current_org')::uuid)`.
- A API define `app.current_org` na conexão por request, a partir do token de sessão — nunca a
  partir de input do cliente.
- `users`, `roles` (quando `organization_id is null`) e `permissions` são as únicas tabelas sem
  RLS (dados globais/compartilhados por design).

## 5. Pendências que afetam o schema final (ver também riscos da arquitetura)

1. Confirmar se `sites` precisa de hierarquia arbitrária (ex.: campus → prédio → andar) ou se
   `regions` + `sites` plano é suficiente para a V1.
2. Confirmar granularidade de `meter_readings` (intervalo de 15 min é o padrão de mercado para
   demanda; faturas mensais não precisam dessa granularidade — isso define o volume e se/quando
   a hypertable do TimescaleDB entra em produção).
3. Confirmar se `tariffs` precisa modelar bandeira tarifária horária (ponta/fora-ponta) desde a
   V1 ou se entra na Fase 4 avançada.
