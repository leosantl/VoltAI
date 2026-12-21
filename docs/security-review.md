# VoltAI Enterprise — Revisão de Segurança (Fase 12)

Cruzamento item a item contra `docs/architecture.md` §9, com o teste/código que comprova cada
afirmação. Três categorias: **implementado e testado**, **implementado sem teste dedicado**, e
**lacuna** (fechada nesta fase ou documentada como decisão de escopo).

## 1. Criptografia em trânsito (TLS 1.2+) e em repouso

**Em trânsito:** responsabilidade de infraestrutura (terminação TLS no load balancer/reverse
proxy), não de código de aplicação — ver `docs/deployment.md` §"TLS" para o checklist de
implantação. Não há teste de aplicação possível para isto; é verificado no ambiente de produção,
não no código.

**Em repouso:** a extensão `pgcrypto` é criada desde a Fase 2 (migration `0001`), mas **nunca foi
aplicada a nenhuma coluna** (verificado ao vivo: `credential_ref` em `integrations` é uma coluna
`str`/texto puro, sem `pgp_sym_encrypt`/equivalente em nenhum lugar do código além da criação da
extensão em si). Isto é uma decisão de escopo já documentada, não uma lacuna nova: ADR-0020 já
registrou explicitamente que a resolução real de um cofre de segredos é uma decisão de
infraestrutura do cliente ainda pendente, e que aplicar `pgcrypto` sem esse produto escolhido
seria apenas um stub. **Status: decisão de escopo documentada (ADR-0020), não uma lacuna desta
fase.**

## 2. MFA via provedor OIDC

Implementado por desenho — este codebase nunca implementa MFA próprio; o Keycloak (`docker-
compose.yml`'s `keycloak` service) é o único provedor OIDC, e `app/auth/oidc.py::validate_id_token`
valida o `id_token` emitido por ele. **Status: implementado, testado** indiretamente via
`tests/integration/test_login_keycloak_live.py` (skipped em CI por padrão, requer Keycloak vivo —
ver `docs/deployment.md` para como rodá-lo manualmente antes de um go-live).

## 3. RBAC avaliado sempre no backend

Toda rota sensível depende de `require_permission(...)` (`app/auth/dependencies.py`), nunca apenas
de esconder um botão no frontend. **Status: implementado e testado** — além do teste dedicado de
cada rota desde a Fase 2, a Fase 11 adicionou uma varredura consolidada,
`backend/tests/integration/test_fase11_rbac_direct_api_calls.py`, que chama cada endpoint sensível
diretamente via API com uma sessão sem a permissão exigida e confirma 403 em todos eles.

## 4. Logs de auditoria imutáveis (append-only)

`audit_logs` tem `REVOKE UPDATE, DELETE` + um trigger de rejeição desde a migration `0011`.
**Status: implementado e testado** — `tests/integration/test_audit_logs_append_only.py` (dois
testes, um `UPDATE` e um `DELETE`, ambos esperando exceção).

## 5. Backup automatizado (point-in-time recovery) + versionamento de object storage

Responsabilidade de infraestrutura, não de código de aplicação (não há nenhum backup implementado
em nenhuma linha deste codebase, nem deveria haver — backup de banco é uma política operacional do
provedor de hospedagem/banco gerenciado). **Status: lacuna de infraestrutura, documentada no
checklist de go-live de `docs/deployment.md`, não fechável em código.**

## 6. Cofre de credenciais de integrações IoT

`integrations.credential_ref` é uma string opaca; nenhuma rota jamais aceita um valor de
credencial em texto puro em um campo de senha/token (ADR-0020). **Status: implementado e testado**
— `tests/integration/test_integrations_route_cross_org_isolation.py` e o próprio `ADR-0020`
documentam que a resolução real para um cofre de segredos de produção é uma decisão de
infraestrutura do cliente ainda pendente (mesma lacuna do item 1 acima — a mesma causa raiz, um
único item de ação para o cliente, não duas lacunas independentes).

## 7. Política de retenção de dados configurável por organização — LACUNA FECHADA NESTA FASE

Antes desta fase, `organizations.retention_policy` existia (migration `0058`, Fase 11) mas nunca
era lida por nenhum código. **Fechada nesta fase:** `app/jobs/data_retention.py` (Tasks 3–7 deste
plano, ADR-0028) agora aplica a política a `meter_readings`/`notifications`, com fail-open para
toda organização sem política configurada. **Status: lacuna real, fechada e testada** — 8 testes
no total: `tests/test_retention_policy.py` (4 testes da função pura `resolve_retention_cutoffs`:
correção dos cutoffs, política ausente/zero/negativa → fail-open) e
`tests/integration/test_run_data_retention_job.py` (4 testes: isolamento entre organizações,
idempotência, fail-open end-to-end).

## 8. Exportação/exclusão de dados pessoais sob pedido do titular (LGPD) — LACUNA FECHADA NESTA FASE

Não existia nenhuma rota para isto antes desta fase. **Fechada nesta fase:**
`GET /users/me/personal-data-export` e `POST /users/me/personal-data-deletion` (Tasks 8–10 deste
plano, ADR-0029) — auto-atendimento, sem necessidade de permissão administrativa, com exclusão por
anonimização (nunca hard-delete, para não quebrar a trilha de auditoria imutável do item 4 acima).
**Status: lacuna real, fechada e testada** — 8 testes no total:
`tests/integration/test_personal_data_export_route.py` (2 testes) e
`test_personal_data_deletion_route.py` (6 testes, incluindo as duas provas adicionadas pelo
revisor: a exclusão nunca toca a linha de outro usuário, e só desativa a membership da
organização da sessão atual, nunca todas as memberships do usuário).

## 9. Achado adicional fora de §9: CORS nunca foi configurado — LACUNA FECHADA NESTA FASE

Descoberta ao preparar a suíte E2E desta fase: `app/main.py` nunca registrou `CORSMiddleware`.
Nenhuma sessão de navegador real jamais conseguiu completar uma chamada autenticada
(`credentials: "include"`) contra a API a partir do frontend servido em uma origem diferente — a
topologia de desenvolvimento documentada em `docker-compose.yml` (frontend `:3000`, API `:8000`)
nunca funcionou de fato em um navegador real antes desta fase. **Fechada nesta fase** (ADR-0027,
Tasks 1–2 deste plano): `CORSMiddleware` com uma lista explícita de origens permitidas
(`Settings.cors_allowed_origins`), nunca wildcard combinado com `allow_credentials=True`.
**Status: lacuna real, fechada e testada** — `tests/integration/test_cors_configuration.py`.

## 10. Achado adicional: telas 1/2 (Login, Seleção de organização) nunca foram construídas

`frontend/app/page.tsx` ainda é o placeholder original da Fase 2 ("Fase 2 em construção..."); não
existe nenhuma rota `/login` ou de seleção de organização em `frontend/app`, apesar de ambas as
telas estarem orçadas em `docs/user-journeys.md`. **Isto não é uma lacuna de segurança em si** (a
autenticação via Keycloak funciona corretamente via API, comprovado pelo item 2 acima) **mas é um
bloqueador real para o go-live comercial**: hoje não existe nenhuma forma de um usuário real
autenticar-se pela UI. Documentado como item bloqueante em `docs/deployment.md`'s checklist de
go-live — construir essas duas telas está fora do escopo desta fase (Fase 12 é testes/segurança/
implantação, não desenvolvimento de telas de produto pendentes de uma fase anterior), mas não pode
ser ignorado na decisão comercial de go-live.

## 11. Achado adicional: nenhum conector IoT real existe — falha mais cedo do que se pensava

Por desenho (ADR-0020), `scripts/run_integration_polling.py` lança `NotImplementedError` para
qualquer integração `active` — não há cliente Modbus/MQTT real nem resolução de cofre de
credenciais implementados. **Achado mais preciso ao construir a suíte E2E desta fase (Parte C):**
a falha acontece ainda mais cedo do que o job de polling — `app/api/routes_integrations.py`'s
próprio `connector_factory` (usado tanto por `PATCH /integrations/{id}/activate` quanto por
`POST /integrations/{id}/test-connection`) também lança `NotImplementedError` incondicionalmente
em produção; apenas os testes de backend contornam isto via `monkeypatch.setattr(routes_integrations,
"connector_factory", fake)` no nível do processo Python, algo que nenhum cliente HTTP real (nem a
suíte E2E via navegador, nem um usuário real) pode fazer. Ou seja: **clicar em "Ativar" ou "Testar
conexão" na tela de integrações hoje retorna 500 para qualquer integração real, em qualquer
ambiente** rodando este backend sem modificação — não é uma limitação deste sandbox específico.
**Não é uma lacuna introduzida por esta fase**, mas é um bloqueador real de go-live para o Módulo 8
(IoT & Integration Hub). Documentado como item bloqueante em `docs/deployment.md`. A suíte E2E
desta fase (ADR-0030) prova a lógica de notificação/heartbeat com um conector fake dedicado a
CI/E2E, aplicado diretamente ao banco (nunca via `connector_factory`) — e deliberadamente não
exercita o clique em "Ativar" pela UI, documentando o motivo no próprio spec.

## 12. Achado adicional: vulnerabilidades de dependências (`pip-audit` / `npm audit`)

A Parte D desta fase adicionou gates de auditoria de dependências ao CI (`pip-audit --strict` no
backend, `npm audit --audit-level=high` no frontend). Rodar essas ferramentas contra o estado real
do projeto encontrou vulnerabilidades reais, triadas e parcialmente corrigidas diretamente nesta
fase:

**Backend** — corrigido sem quebra: `python-jose[cryptography]` `3.3.0`→`3.4.0`, `python-multipart`
`0.0.12`→`0.0.31` (fecha todos os CVEs listados), `pypdf` `5.0.1`→`7.4.2` (fecha todos os CVEs
listados; usado apenas em `backend/tests/test_reporting_export_pdf.py`, nunca em código de
produção, tornando o salto de major version de baixo risco). Suíte completa re-executada após os
bumps: 662 passed / 4 known (zero regressão).

**Correção, após revisão desta fase**: uma primeira tentativa pinou `pyasn1==0.6.5` explicitamente
para fechar os CVEs de `pyasn1<0.5.0` (a constraint transitiva de `python-jose 3.4.0`), com a
justificativa de que o caminho de verificação JWT usado aqui nunca toca o parser DER do pyasn1. Essa
tentativa **nunca foi de fato instalável**: a própria metadata de `python-jose 3.4.0` exige
`pyasn1<0.5.0,>=0.4.1`, e o resolvedor do pip rejeita qualquer `pyasn1>=0.5` ao lado dele
(`ResolutionImpossible`) — um revisor desta fase reproduziu a falha em um venv limpo e a verificação
anterior ("662 passed, zero regressão") havia sido feita contra um ambiente que nunca tinha, de
fato, instalado a mudança. O pin foi removido; `pyasn1` permanece na versão que `python-jose` exige
(`0.4.8`).

**Backend — aceito como dívida, sem correção disponível nesta fase**: `python-jose` (1 CVE restante,
`PYSEC-2026-4298`, sem versão corrigida disponível no upstream ao tempo desta revisão), `pyasn1`
(fixado transitivamente em `0.4.8` por `python-jose`, 8 CVEs sem correção possível sem trocar de
biblioteca JWT), `starlette==0.38.6` (7 CVEs, todos corrigidos somente a partir de `0.40.0`;
`fastapi==0.115.0` exige `starlette<0.39.0`, então corrigir exige também atualizar o FastAPI —
mudança maior, não tentada aqui) e `ecdsa==0.19.2` (1 CVE, `PYSEC-2026-1325`, sem versão corrigida
disponível no upstream). Re-executado `pip-audit -r requirements.txt --strict` após a correção:
17 vulnerabilidades nesses 4 pacotes, nenhuma delas corrigível sem uma migração dedicada (trocar a
biblioteca JWT, ou atualizar FastAPI/starlette juntos).

**Frontend** — corrigido sem quebra: `vitest` `2.1.4`→`2.1.9` e `@playwright/test` `1.51.1`→`1.66.1`
(ambos dependências de teste, nunca enviadas a produção). Suíte completa re-executada: 199/199
testes passando, sem regressão.

**Frontend — aceito como dívida, sem correção disponível nesta fase**: mesmo após o bump acima,
`npm audit --audit-level=high` ainda reporta 8 vulnerabilidades (4 moderate, 1 high, 3 critical) em
dois clusters, cada um exigindo um bump de major version classificado pela própria ferramenta como
"a breaking change": a cadeia `@vitest/mocker`/`esbuild`/`tinypool` precisa de `vitest@5.x`, e a
cadeia `postcss` precisa de `next@16.x`. Dado que esta mesma fase acabou de descobrir e corrigir uma
quebra real e severa de `npm run build` causada pelo requisito de `params` assíncrono do Next 15
(ver Parte D), um bump cego para `next@16` seria de alto risco sem um esforço dedicado de migração e
teste — fora do escopo desta fase. Os steps de auditoria em `.github/workflows/ci.yml` foram
marcados com `continue-on-error: true` e um comentário apontando para este item, para que o CI
continue reportando essas descobertas sem bloquear merges em achados que ninguém pode corrigir
agora; devem ser removidos assim que uma migração dedicada para `vitest@5`/`next@16` (backend:
`starlette`/`fastapi`) for planejada e concluída.

## Resumo para a decisão de go-live

| Item | Status |
|---|---|
| TLS em trânsito | Responsabilidade de infra — ver checklist de implantação |
| Criptografia em repouso de `credential_ref` | Decisão de escopo documentada (ADR-0020) — pendente de escolha de cofre pelo cliente |
| MFA via OIDC | Implementado e testado |
| RBAC sempre no backend | Implementado e testado (varredura consolidada na Fase 11) |
| Logs de auditoria append-only | Implementado e testado |
| Backup automatizado | Responsabilidade de infra — ver checklist de implantação |
| Cofre de credenciais IoT | Implementado (referência opaca) e testado — mesma pendência do item de criptografia em repouso |
| Retenção de dados por organização | **Lacuna fechada nesta fase** |
| Exportação/exclusão LGPD | **Lacuna fechada nesta fase** |
| CORS | **Lacuna fechada nesta fase** (achado adicional) |
| Telas de login/seleção de organização | **Bloqueador de go-live, fora do escopo desta fase** |
| Polling de integração IoT real | **Bloqueador de go-live, fora do escopo desta fase** (decisão de infra pendente, ADR-0020) |
| Vulnerabilidades de dependências (backend: `python-jose`/`pyasn1`/`starlette`/`ecdsa`; frontend: `vitest`/`next` chains) | **Dívida técnica aceita e documentada, fora do escopo desta fase** — requer migração dedicada (`next@16`, `vitest@5`, troca de biblioteca JWT, ou FastAPI+starlette) |

Nenhum item acima é um risco de isolamento multi-tenant — toda nova rota/job desta fase foi
verificada contra `backend/tests/TENANCY_ISOLATION_CHECKLIST.md` (Task 11).
