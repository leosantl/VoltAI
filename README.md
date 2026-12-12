# VoltAI Enterprise

Plataforma corporativa de inteligência, monitoramento, auditoria e gestão energética
(Energy Intelligence & Management, SaaS B2B).

**Status atual: Fase 1 — Arquitetura e planejamento, aguardando aprovação.** Nenhum código de
produção (backend/frontend reais) foi escrito ainda, conforme a seção 14 do prompt mestre do
produto.

## O que está neste repositório

- [`docs/architecture.md`](docs/architecture.md) — decisões de arquitetura, stack, diagramas
  C4, multi-tenancy, arquitetura de IA determinística, IoT, segurança, riscos e ambiguidades
  identificados.
- [`docs/data-model.md`](docs/data-model.md) — ERD (Mermaid) e dicionário de dados completo das
  24 entidades mínimas exigidas, isolamento multi-tenant no banco.
- [`docs/user-journeys.md`](docs/user-journeys.md) — 6 jornadas ponta a ponta cobrindo os 4
  papéis principais e os 10 módulos.
- [`docs/backlog.md`](docs/backlog.md) — backlog por módulo (0–10) com histórias e critérios de
  aceite verificáveis.
- [`docs/implementation-plan.md`](docs/implementation-plan.md) — as 12 fases do roadmap com
  entregáveis, dependências e marcos de aprovação do cliente.

## Protótipo navegável

Um protótipo clicável (HTML/CSS/JS) das telas mais representativas de cada módulo — login,
seleção de organização, dashboard executivo, portfólio de unidades, central de anomalias e
detalhamento, auditoria de faturas, recomendações de eficiência e relatórios executivos — foi
publicado separadamente como artifact (ver link enviado na conversa). Ele usa dados de exemplo
claramente identificados como ilustrativos, apenas para validar fluxo e identidade visual; não é
código de produção.

## Próximos passos

Aguardando aprovação do cliente sobre:
1. Arquitetura e stack (seção 11 de `docs/architecture.md`).
2. Modelo de dados (seção 5 de `docs/data-model.md`).
3. Escopo exato da V1 de Bill Intelligence (parser por template + revisão humana).
4. Provedor de identidade (OIDC) a ser usado.
5. Se o protótipo cobrindo as telas mais representativas é suficiente para aprovar a Fase 1,
   ou se o cliente quer as 28 telas desenhadas integralmente antes de aprovar.

Após aprovação, a implementação segue o plano de fases em
[`docs/implementation-plan.md`](docs/implementation-plan.md), com `/turbocharge:plan` para
quebrar cada fase em tarefas e `/turbocharge:build` para a execução com TDD.
