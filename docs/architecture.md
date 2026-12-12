# VoltAI Enterprise — Arquitetura Técnica (Fase 1)

Status: **proposta para aprovação** — nenhum código de produção foi escrito a partir deste documento.

## 1. Visão geral

VoltAI Enterprise é um SaaS B2B multi-tenant de inteligência energética. A primeira versão
("V1") opera **sem dependência de sensores**: ingestão por faturas (PDF/planilha) e, quando
disponíveis, leituras de medidores via conectores IoT. IA generativa nunca calcula valores
financeiros ou inventa causas; todo cálculo financeiro é determinístico e testável. Esse
princípio (seção 5 do prompt mestre) é a restrição arquitetural mais importante do sistema e
aparece em todo este documento como "regra de determinismo".

## 2. Decisão de arquitetura: monólito modular

**Decisão:** um único serviço backend (FastAPI) organizado em módulos de domínio isolados por
pacote Python, um único banco PostgreSQL com schemas/namespaces por domínio, um frontend Next.js
único. Workers assíncronos (Redis + RQ/Celery) para tarefas longas (parsing de PDF, treino/
inferência de modelos, notificações).

**Por que não microsserviços agora:**
- Nenhum módulo tem carga ou cadência de deploy que justifique isolamento de processo.
- Multi-tenancy e RBAC precisam de uma única fonte de verdade de autorização; separar em
  serviços cedo duplica essa lógica e cria superfícies de falha de isolamento entre tenants.
- Monólito modular permite extrair qualquer módulo (ex.: Forecast Engine, IoT Hub) como serviço
  próprio depois, pois os limites de módulo já são explícitos (interface Python + schema de
  banco dedicado + fila dedicada).

**Gatilhos documentados para extração futura:** IoT Hub (quando o volume de conectores/
dispositivos exigir isolamento de rede e ciclo de deploy próprio) e os motores de IA (quando
precisarem de GPU ou escalonamento independente do resto da API).

## 3. Stack

| Camada | Tecnologia | Justificativa |
|---|---|---|
| Frontend | Next.js 14 (App Router) + TypeScript | SSR para dashboards pesados em dados, tipagem ponta a ponta com o backend via OpenAPI codegen. |
| UI | Tailwind CSS + componentes próprios (ver seção 8 — Design System) | Consistência entre 28 telas sem depender de um design system de terceiros ainda não avaliado. |
| Gráficos | Recharts (cliente) | Suficiente para séries temporais e comparativos; evita custo de libs de BI completas na V1. |
| Backend | Python 3.12 + FastAPI | Async nativo, OpenAPI automático, ecossistema de dados (pandas/scikit-learn) no mesmo runtime dos motores de IA. |
| Banco relacional | PostgreSQL 16 | Suporte nativo a JSONB (payloads de conectores), constraints fortes, extensões (pgcrypto, uuid-ossp). |
| Séries temporais | TimescaleDB (extensão do mesmo Postgres) | Evita operar um segundo banco; hypertables para `meter_readings` quando o volume justificar (ver seção 6.4). |
| Processamento de dados | Pandas | Parsing/normalização de faturas e planilhas, features para os motores de IA. |
| IA/ML | Scikit-learn (detecção de anomalias, regressão para forecast) | Modelos determinísticos, explicáveis, versionáveis — sem depender de LLM para número nenhum. |
| LLM (apenas para texto explicativo) | Camada de "explicação" isolada, opcional e feature-flagged | Gera a frase humana a partir de números já calculados; nunca é a fonte dos números (ver seção 7). |
| Filas/cache | Redis + RQ (workers Python) | Parsing assíncrono de faturas, execução de pipelines de forecast/anomalia, envio de notificações. |
| Storage de objetos | S3-compatível (MinIO em dev, S3/R2 em produção) | Faturas originais, evidências de M&V, exports. |
| Autenticação | OAuth2/OIDC (via Auth0/Keycloak ou provedor equivalente) + sessão segura (cookies httpOnly, CSRF) | Suporta SSO corporativo (requisito de clientes enterprise) e MFA nativo do provedor. |
| Infra | Docker Compose (dev) → Docker + orquestrador gerenciado (produção) | Portável, mesmo ambiente dev/CI/prod. |
| API | REST + OpenAPI 3 | Contratos gerados automaticamente para o frontend; webhooks para integrações externas. |
| Observabilidade | OpenTelemetry (traces/metrics) + logs estruturados (JSON) | Pré-requisito para SLAs enterprise e auditoria de incidentes. |

Qualquer desvio desta tabela durante a implementação deve ser registrado em
`docs/decisions/ADR-XXXX.md` com a alternativa considerada e o motivo da mudança.

## 4. Diagrama C4 — Nível 1: Contexto

```mermaid
C4Context
  title VoltAI Enterprise — Contexto do Sistema
  Person(facilityMgr, "Gestor de Unidade", "Monitora consumo e trata anomalias")
  Person(exec, "Executivo/Diretoria", "Acompanha indicadores financeiros")
  Person(auditor, "Analista de Faturas", "Audita e concilia faturas")
  Person(admin, "Administrador da Organização", "Gerencia usuários, unidades e integrações")

  System(voltai, "VoltAI Enterprise", "Plataforma de inteligência e gestão energética")

  System_Ext(utility, "Concessionária / Fatura", "PDF ou portal de faturas")
  System_Ext(iot, "Dispositivos/Gateways IoT", "Modbus, MQTT, BACnet, OPC UA, BMS/EMS")
  System_Ext(email, "Provedor de e-mail", "Notificações e alertas")
  System_Ext(idp, "Provedor de identidade (OIDC/SSO)", "Autenticação corporativa e MFA")

  Rel(facilityMgr, voltai, "Usa", "HTTPS")
  Rel(exec, voltai, "Usa", "HTTPS")
  Rel(auditor, voltai, "Usa", "HTTPS")
  Rel(admin, voltai, "Usa", "HTTPS")
  Rel(voltai, utility, "Importa faturas (upload manual na V1)")
  Rel(voltai, iot, "Lê leituras via conectores (opcional, por site)")
  Rel(voltai, email, "Envia notificações")
  Rel(voltai, idp, "Autentica usuários")
```

## 5. Diagrama C4 — Nível 2: Containers

```mermaid
C4Container
  title VoltAI Enterprise — Containers

  Person(user, "Usuário", "Qualquer papel")

  Container_Boundary(voltai, "VoltAI Enterprise") {
    Container(web, "Web App", "Next.js/TypeScript", "Dashboards, telas de gestão, relatórios")
    Container(api, "API", "FastAPI/Python", "Regras de negócio, autorização, orquestração de módulos")
    Container(worker, "Workers", "Python + RQ", "Parsing de faturas, inferência de modelos, notificações")
    Container(db, "Banco de dados", "PostgreSQL + TimescaleDB", "Dados transacionais e séries temporais")
    Container(cache, "Cache/Fila", "Redis", "Filas de job e cache de sessão/rate limit")
    Container(storage, "Object Storage", "S3-compatível", "Arquivos (faturas, evidências, exports)")
    Container(connectors, "IoT Connector Hub", "Processos Python isolados por protocolo", "Modbus/MQTT/BACnet/OPC UA; grava em meter_readings")
  }

  Rel(user, web, "HTTPS")
  Rel(web, api, "REST/JSON (OpenAPI)")
  Rel(api, db, "SQL")
  Rel(api, cache, "Enfileira jobs")
  Rel(worker, cache, "Consome jobs")
  Rel(worker, db, "SQL")
  Rel(worker, storage, "Lê/grava arquivos")
  Rel(api, storage, "URLs assinadas de upload/download")
  Rel(connectors, db, "Grava leituras validadas")
  Rel(connectors, api, "Reporta status/saúde da conexão")
```

## 6. Multi-tenancy e isolamento

**Decisão:** isolamento lógico por `organization_id` em todas as tabelas de domínio (não schema
por tenant, não banco por tenant) — custo operacional muito menor para o volume inicial de
clientes enterprise (dezenas a centenas de organizações, não milhares de tenants self-serve).

Regras obrigatórias:
1. Toda tabela de domínio tem `organization_id uuid not null references organizations(id)`.
2. Toda query da camada de acesso a dados passa por um repositório que **injeta** o filtro de
   `organization_id` a partir do contexto de autenticação — nunca a partir de parâmro vindo do
   cliente. Nenhuma rota aceita `organization_id` no corpo/query string para leitura ou escrita
   de dados de negócio; ele vem exclusivamente da sessão autenticada.
3. Row-Level Security (RLS) do PostgreSQL é habilitada como segunda camada de defesa (defesa em
   profundidade), não como único mecanismo.
4. Testes de autorização obrigatórios (ver seção 10 do plano mestre) cobrem explicitamente
   "organização A não pode ler/escrever dados de organização B" para cada endpoint que toca
   dados de negócio.
5. `audit_logs` registra toda leitura sensível e toda escrita, com `organization_id`, `user_id`,
   ação, entidade afetada e timestamp — nunca é possível desabilitar esse log por configuração
   de tenant.

## 7. Arquitetura de IA — "motores" determinísticos + camada de explicação

Cada módulo analítico (Anomaly Detection, Forecast Engine, Efficiency Manager) é um **motor**
com contrato explícito:

```
Entrada (dados brutos/normalizados) → Motor (determinístico, versionado) → Saída estruturada
  (métrica, severidade/intervalo de confiança, premissas, fonte dos dados) → [opcional]
  Camada de explicação textual (template determinístico; LLM só reescreve o texto, nunca
  os números) → Apresentação
```

Regras obrigatórias (derivadas da seção 5 e da seção 12 do prompt mestre):
- Nenhum valor financeiro, nenhuma leitura de consumo e nenhuma tarifa é gerada por um LLM. Todo
  número vem de `meter_readings`, `energy_bills`/`bill_line_items` ou `tariffs`, processado por
  código Python testado.
- Toda saída de um motor inclui: `methodology_version`, `confidence` (quando aplicável),
  `assumptions` (lista) e `data_sources` (ids das linhas usadas).
- A "explicação em linguagem natural" (ex.: o texto de exemplo da seção 5) é produzida por um
  template que recebe os campos já calculados como variáveis. Um LLM pode ser usado apenas para
  fluência de texto a partir desses campos, nunca para decidir o conteúdo; essa camada é
  feature-flagged e pode ser desligada sem afetar nenhum cálculo.
- Cada motor tem versão própria (`methodology_version`) registrada junto ao resultado, para que
  um recálculo futuro com lógica nova não invalide silenciosamente resultados históricos.

Motores da V1: **Anomaly Detection** (regras estatísticas + isolation forest sobre séries
normalizadas por unidade/tipo), **Forecast Engine** (regressão/sazonal — ex.: SARIMA ou
regressão com features de calendário — com intervalo de confiança explícito), **Efficiency
Scoring** (ranking determinístico de oportunidades por impacto financeiro estimado × confiança
× facilidade de implementação).

## 8. IoT & Integration Hub

**Decisão:** arquitetura de conectores independentes, um processo/worker por protocolo
(Modbus TCP, MQTT, BACnet, OPC UA), cada um:
- Implementa uma interface comum (`fetch_readings() -> list[NormalizedReading]`,
  `health_check() -> ConnectorHealth`).
- Grava apenas em `meter_readings`, nunca em tabelas financeiras.
- Tem validação de schema e faixa de valores antes de persistir (leitura fora de faixa física
  plausível é marcada `quality = 'suspect'`, não descartada silenciosamente).
- Roda em rede segmentada (rede dedicada/gateway), nunca com acesso direto de IoT à internet
  pública ou ao banco principal — o conector escreve via API interna autenticada, não via SQL
  direto de uma rede de planta industrial.
- Reporta saúde da conexão (`integrations` + heartbeat) para o Notification Center alertar
  queda de comunicação.

A V1 **não** envia comandos a equipamentos (somente leitura), conforme restrição de segurança do
prompt mestre (seção 9/12).

## 9. Segurança (resumo; detalhado por módulo no backlog)

- Criptografia em trânsito (TLS 1.2+ obrigatório) e em repouso (criptografia nativa do banco/
  object storage + `pgcrypto` para campos sensíveis como credenciais de integração).
- MFA via o provedor OIDC (não implementamos MFA próprio).
- RBAC: `roles` + `permissions` + `memberships` (usuário ↔ organização ↔ papel), avaliado no
  backend em cada endpoint (nunca apenas escondendo botões no frontend).
- Logs de auditoria imutáveis (somente append) para toda ação sensível.
- Backup automatizado do banco (point-in-time recovery) e do object storage (versionamento).
- Gestão de credenciais de integrações IoT/terceiros em cofre (ex.: campo criptografado +
  rotação), nunca em texto puro em `integrations`.
- Política de retenção de dados configurável por organização (requisito de LGPD) e processo de
  exportação/exclusão de dados pessoais sob pedido do titular.

## 10. Feature flags e liberação progressiva

Cada módulo (1–10) tem uma flag própria em `feature_flags` (ou serviço de flags), avaliada por
organização. Isso permite: (a) habilitar módulos conforme o plano contratado do cliente, (b)
liberar fases do roadmap (seção 11 do prompt mestre) sem exigir deploys coordenados de frontend/
backend, (c) desabilitar um módulo problemático em produção sem rollback de deploy.

## 11. Pontos de risco e ambiguidades identificados (requerem decisão do cliente)

1. **Extração de dados de fatura (Bill Intelligence):** o prompt pede "extração automática" de
   PDFs de concessionárias — concessionárias diferentes têm layouts de fatura totalmente
   diferentes. Proposta V1: parser por template cadastrável por concessionária + fila de revisão
   humana obrigatória para faturas sem template reconhecido (nunca aceitar dado extraído sem
   confirmação quando a confiança do parser for baixa). Isso deve ser confirmado com o cliente
   como escopo da V1 (não é OCR genérico "universal" desde o dia 1).
2. **Provedor de identidade:** o prompt pede MFA e OAuth2/OIDC mas não define o provedor. Proposta:
   Auth0/Keycloak (self-hosted) — decisão pendente de aprovação do cliente por custo/operação.
3. **Ajustes climáticos em M&V:** a seção de Measurement & Verification pede ajuste por clima —
   isso requer uma fonte de dados climáticos externa (não listada nas integrações). Precisa de
   decisão: qual fonte, e se faz parte da V1 ou de uma fase posterior.
4. **Modelo de precificação do SaaS** (por unidade consumidora? por usuário? por volume de dados?)
   não está definido no prompt e afeta o modelo de `organizations`/billing — não bloqueia a
   arquitetura dos módulos funcionais, mas deve ser decidido antes da Fase 11 (Relatórios e
   Administração) para o módulo de billing interno, se houver.
5. **Limite de 28 telas:** construímos protótipo navegável das telas mais representativas de
   cada módulo nesta fase (ver `prototype/`), não as 28 completas — confirmar com o cliente que
   isso é aceitável para a aprovação da Fase 1 antes de desenhar as 28 integralmente.
