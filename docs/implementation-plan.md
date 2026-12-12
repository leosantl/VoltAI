# VoltAI Enterprise — Plano de Implementação (Fase 1)

As 12 fases do prompt mestre, com entregável verificável e dependências. Cada fase é liberada
por feature flag (seção 10 da arquitetura) e só avança após os critérios de aceite do backlog
daquela fase estarem com teste automatizado passando.

| Fase | Nome | Entregável verificável | Depende de |
|---|---|---|---|
| 1 | Arquitetura e planejamento | Este conjunto de documentos aprovado pelo cliente | — |
| 2 | Identidade, usuários e multi-tenancy | M0-1 a M0-4; login funcional; teste de isolamento entre organizações passando | Fase 1 |
| 3 | Organizações, unidades e medidores | M1-1 a M1-3; telas 5–8 funcionais com dados reais (sem IoT ainda) | Fase 2 |
| 4 | Importação e auditoria de faturas | M2-1 a M2-4; telas 9–11 | Fase 3 |
| 5 | Dashboard e monitoramento | M1-4, M1-5, M7-1; telas 3, 4, 12 com dados vindos de faturas auditadas | Fase 4 |
| 6 | Detecção de anomalias | M3-1 a M3-4; telas 13–14 | Fase 5 |
| 7 | Previsões e IA | M4-1 a M4-3; telas 15–16 | Fase 5 |
| 8 | Gestão de eficiência | M5-1 a M5-3; telas 17–18 | Fase 6 |
| 9 | Medição e verificação | M6-1 a M6-3; tela 19 | Fase 8 |
| 10 | Integrações IoT | M8-1 a M8-4; telas 8 (completa), 23 | Fase 3 (pode rodar em paralelo às fases 5–9) |
| 11 | Relatórios e administração | M7-2, M7-3, M9-1, M9-2, M10-1 a M10-4; telas 20–22, 24–28 | Fases 5–10 (o que já existir) |
| 12 | Testes, segurança e implantação comercial | Suíte E2E completa, revisão de segurança (seção 9), pipeline CI/CD, documentação de implantação | Todas |

## Critério de avanço entre fases

Uma fase só é considerada "pronta para a próxima" quando:
1. Todos os critérios de aceite do backlog daquela fase têm teste automatizado passando em CI.
2. Nenhum teste de autorização multi-tenant falha (verificado a cada fase, não só na Fase 2 —
   toda fase nova adiciona pelo menos um teste desse tipo para suas próprias tabelas).
3. A tela correspondente, quando existir, não tem nenhum botão sem comportamento funcional
   (regra do prompt mestre, seção 7).
4. Decisões técnicas relevantes da fase estão documentadas em `docs/decisions/ADR-XXXX.md`.

## Marcos de aprovação do cliente

- **Fim da Fase 1 (agora):** aprovação da arquitetura, modelo de dados, jornadas, backlog e
  protótipo navegável — pré-requisito para iniciar qualquer código de produção.
- **Fim da Fase 4:** demo com uma organização real importando e auditando uma fatura real.
- **Fim da Fase 9:** demo completa do ciclo anomalia → recomendação → plano → economia
  verificada.
- **Fim da Fase 12:** relatório de segurança e plano de evolução entregues para decisão de go-
  live comercial.
