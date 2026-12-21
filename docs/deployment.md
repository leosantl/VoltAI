# VoltAI Enterprise — Guia de Implantação

## 1. Topologia de produção

Cinco processos (mesma topologia de `docker-compose.yml`, adaptada para produção):
PostgreSQL 16, Redis 7, Keycloak (ou outro IdP OIDC equivalente), a API (`uvicorn`, sem
`--reload`), e o frontend Next.js **como build de produção** (`frontend/Dockerfile.prod` — nunca
o `frontend/Dockerfile` padrão, que roda `next dev` e nunca foi feito para produção). Um reverse
proxy (nginx/ALB/etc.) termina TLS e serve ambos sob um único domínio — se o frontend e a API
ficarem sob o mesmo domínio, a configuração de CORS (§5 abaixo) não chega a ser exercida pelo
navegador; se ficarem em domínios diferentes, configure `VOLTAI_CORS_ALLOWED_ORIGINS` com a origem
real do frontend.

## 2. Variáveis de ambiente (backend)

| Variável | Obrigatória | Exemplo em produção |
|---|---|---|
| `VOLTAI_DATABASE_URL` | sim | `postgresql+asyncpg://voltai_app:***@db-host:5432/voltai` |
| `VOLTAI_REDIS_URL` | sim | `redis://redis-host:6379/0` |
| `VOLTAI_SESSION_SECRET` | sim | gerar com `python -c "import secrets; print(secrets.token_urlsafe(32))"` — nunca o valor de desenvolvimento |
| `VOLTAI_SESSION_TTL_SECONDS` | não | `28800` (padrão, 8h) |
| `VOLTAI_KEYCLOAK_ISSUER` | sim | `https://auth.voltai.example.com/realms/voltai` |
| `VOLTAI_KEYCLOAK_CLIENT_ID` | sim | `voltai-api` |
| `VOLTAI_KEYCLOAK_CLIENT_SECRET` | sim | segredo real do client Keycloak, nunca o valor de dev |
| `VOLTAI_CORS_ALLOWED_ORIGINS` | sim | `https://app.voltai.example.com` (ADR-0027 — nunca `*`) |
| `VOLTAI_ENVIRONMENT` | não | `production` |
| `VOLTAI_FILE_STORAGE_DIR` | sim se usando `LocalFileStorage` (ADR-0006) | um volume persistente, nunca o filesystem efêmero do container |
| `VOLTAI_BILL_REVIEW_CONFIDENCE_THRESHOLD` | não | `0.8` (padrão) |

Variável de ambiente do frontend: `NEXT_PUBLIC_API_BASE_URL` (lida em tempo de **build**, já que é
`NEXT_PUBLIC_`) — aponte para a URL pública real da API antes de rodar `npm run build`.

## 3. Banco de dados: ordem de provisionamento

1. Crie o banco e os dois papéis de aplicação **antes** da primeira migration: `voltai_app`
   (least-privilege, `NOBYPASSRLS` — migration `0007`) e `voltai_platform` (`BYPASSRLS`, usado
   apenas por `routes_platform.py` — migration `0059`, ADR-0023). As migrations criam os papéis
   via `CREATE ROLE`; a URL de conexão da aplicação (`VOLTAI_DATABASE_URL`) deve autenticar como o
   usuário administrador apenas para rodar `alembic upgrade head` uma vez — a aplicação em si nunca
   roda com esse usuário (ver os três engines de `app/db.py`: `engine`/`app_engine`/
   `platform_engine`).
2. `CREATE EXTENSION IF NOT EXISTS pgcrypto;` (migration `0001` tenta criar automaticamente, mas
   alguns provedores gerenciados exigem que uma extensão seja habilitada por um usuário com
   privilégio de superusuário antes — confirme com seu provedor).
3. `alembic upgrade head` (roda todas as migrations, incluindo cada `ENABLE ROW LEVEL SECURITY`
   — verificado automaticamente por `backend/tests/test_migrations_rls_coverage.py` em CI, nunca
   pule esse teste antes de um deploy).
4. `python scripts/seed.py` — cria o catálogo de permissões, os papéis de sistema, a organização
   "VoltAI Demo Org" (**remova-a antes do go-live comercial real** — ela existe apenas para
   demonstração/QA) e a organização "VoltAI Platform" (mantenha — é onde reside o papel
   `platform_admin`, ADR-0023). **Nunca rode `seed_e2e_org` (incluída em `seed_all`) em
   produção** — ela cria um usuário Keycloak-dependente (`e2e@voltai.local`) que só existe no
   realm de desenvolvimento/CI; crie um realm de produção sem esse usuário.

## 4. Jobs em segundo plano (scheduling)

Nenhum destes jobs roda sozinho — cada um é um script de linha de comando que precisa ser
agendado pela infraestrutura (cron, um scheduler gerenciado, etc.). Nenhum deles existe hoje como
tarefa agendada dentro do próprio código:

| Script | Frequência sugerida | O que faz |
|---|---|---|
| `scripts/run_action_plan_overdue_check.py` | diária | M5-2: marca planos vencidos, notifica o responsável |
| `scripts/run_anomaly_detection.py` | diária | M3: detecta anomalias de consumo |
| `scripts/run_forecast_generation.py` | diária/semanal | M4: gera previsões |
| `scripts/run_savings_verification_check.py` | diária | M6: transiciona medições de `estimated` para `verified` |
| `scripts/run_notification_escalation.py` | a cada hora | M9-2: escalona notificações críticas não confirmadas após 4h |
| `scripts/run_integration_polling.py` | a cada 5–15 min | M8-3: **não funciona contra uma integração `active` real hoje** — ver §6 abaixo |
| `scripts/run_data_retention.py` | diária | **Novo nesta fase** (ADR-0028) — aplica `organizations.retention_policy` |

`worker.py` (RQ worker) consome a fila `default` para qualquer trabalho assíncrono enfileirado via
`rq` — nenhum dos jobs acima está atualmente enfileirado neles mesmos; são scripts standalone.

`scripts/run_integration_polling_for_e2e.py` e `scripts/check_rls_coverage.py` são ferramentas
de CI/E2E e verificação de migrations, respectivamente — nunca agende nenhum dos dois em produção.

## 5. TLS e CORS

TLS é terminado no reverse proxy/load balancer, nunca no processo `uvicorn` diretamente em
produção. Configure `VOLTAI_CORS_ALLOWED_ORIGINS` com a origem pública real do frontend (ADR-0027)
— nunca `*` (o próprio navegador rejeitaria essa combinação com `credentials: include` de qualquer
forma). Se frontend e API ficarem atrás do mesmo domínio via proxy reverso, CORS não é exercido,
mas configure a variável mesmo assim (ela é inofensiva nesse caso).

## 6. Itens bloqueantes conhecidos antes do go-live comercial

Ver `docs/security-review.md` para a análise completa. Resumo executivo dos itens que
**bloqueiam** (não apenas "seria bom ter") um go-live comercial real:

1. **Não existe tela de login/seleção de organização** (telas 1/2 nunca foram construídas — ver
   `docs/security-review.md` §10). Hoje, a única forma de autenticar é via chamada direta à API
   (`POST /auth/session` com um `id_token` já obtido do IdP) — não há nenhum caminho de UI para um
   usuário real fazer login. **Ação necessária antes do go-live:** construir as duas telas (fluxo
   de redirecionamento OIDC real, não um formulário de senha próprio).
2. **O polling de integrações IoT reais não funciona** — nem o job (`scripts/run_integration_polling.py`,
   que lança `NotImplementedError` para qualquer integração `active`), nem os próprios endpoints
   `PATCH /integrations/{id}/activate` e `POST /integrations/{id}/test-connection` em
   `app/api/routes_integrations.py` (ADR-0020, achado refinado na Parte C desta fase — ver
   `docs/security-review.md` §11). **Ação necessária antes de habilitar o Módulo 8 para um cliente
   real:** escolher e contratar um produto de cofre de segredos (para resolver `credential_ref` a
   uma credencial real) e implementar um cliente Modbus/MQTT real — ambas decisões de
   infraestrutura do cliente, deliberadamente não tomadas unilateralmente por este time (mesmo
   raciocínio de ADR-0017/ADR-0018/ADR-0020). Até lá, mantenha o Módulo 8 desabilitado via
   `feature_flags` (ADR-0022) para qualquer cliente cujo contrato não dependa dele.
3. **Vulnerabilidades de dependências não corrigíveis sem uma migração dedicada** (ver
   `docs/security-review.md` §12): backend `starlette`/`ecdsa` (bloqueados por teto de versão do
   FastAPI / ausência de fix upstream), frontend cadeias `vitest@5`/`next@16` (bumps de major
   version classificados como "breaking" pela própria ferramenta de auditoria). Não bloqueiam o
   go-live por si só, mas devem ser revisitados em um esforço dedicado de upgrade antes de um
   próximo ciclo de auditoria de segurança externa.

Nenhum outro item de `docs/security-review.md` bloqueia o go-live — os demais são, ou já
implementados e testados, ou responsabilidades de infraestrutura padrão (backup, TLS) que qualquer
provedor de hospedagem respeitável já oferece, documentadas aqui apenas para o checklist abaixo.

## 7. Checklist de go-live

- [ ] Banco provisionado com os dois papéis de aplicação (`voltai_app`, `voltai_platform`) e
      `pgcrypto` habilitado, **antes** de rodar migrations (§3).
- [ ] `alembic upgrade head` executado e `pytest tests/test_migrations_rls_coverage.py` passando
      (prova automatizada de que toda tabela multi-tenant tem RLS habilitado).
- [ ] `scripts/seed.py` executado; "VoltAI Demo Org" removida do banco de produção real (ou nunca
      semeada — crie um realm Keycloak de produção sem o usuário de demo e sem o usuário E2E).
- [ ] `VOLTAI_SESSION_SECRET`, `VOLTAI_KEYCLOAK_CLIENT_SECRET` definidos com valores reais gerados
      para produção — nunca os valores de desenvolvimento deste repositório.
- [ ] `VOLTAI_CORS_ALLOWED_ORIGINS` aponta para a origem pública real do frontend (nunca `*`).
- [ ] TLS terminado no proxy/load balancer para ambos os domínios públicos (frontend e, se
      exposta diretamente, a API).
- [ ] Backup automatizado (PITR) do banco e versionamento do object storage configurados no
      provedor de hospedagem (fora do escopo de código deste repositório).
- [ ] Jobs agendados (cron ou equivalente) para cada script listado em §4, na frequência sugerida.
- [ ] CI verde na branch de release: `test`, `frontend-test` e `e2e-test` (inclui os audits de
      dependência e a suíte E2E completa) — ver `.github/workflows/ci.yml`. Os steps de audit de
      dependência rodam com `continue-on-error: true` para os achados documentados em
      `docs/security-review.md` §12 — revise manualmente o log desses steps a cada release, não
      apenas o status verde do job.
- [ ] **Bloqueador:** telas de login/seleção de organização construídas (§6, item 1) antes de
      liberar acesso a qualquer usuário real fora da equipe técnica.
- [ ] **Bloqueador condicional:** se o Módulo 8 (IoT & Integration Hub) for parte do contrato do
      cliente, cofre de segredos e cliente Modbus/MQTT real escolhidos e implementados antes de
      ativar qualquer integração real (§6, item 2) — caso contrário, mantenha o Módulo 8 desabilitado
      via `feature_flags` (ADR-0022) para esse cliente.
- [ ] Vulnerabilidades de dependência documentadas em `docs/security-review.md` §12 revisitadas em
      um esforço dedicado (não bloqueante, mas não deve ser esquecido indefinidamente).
