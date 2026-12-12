# VoltAI Enterprise — Backlog por Módulo e Critérios de Aceite (Fase 1)

Convenção: cada história tem um ID (`M<módulo>-<seq>`), e critérios de aceite verificáveis. Isto
é o backlog de referência para o planejamento detalhado (`/turbocharge:plan`) de cada fase —
não é, em si, a quebra em tarefas de 2–5 minutos.

## Módulo 0 — Fundação (pré-requisito de todos os outros)
- **M0-1** Esqueleto do monólito modular (FastAPI + Next.js + Postgres + Redis em Docker
  Compose). Aceite: `docker compose up` sobe os 5 containers e um health-check `/healthz`
  responde 200 autenticado e 401 sem sessão.
- **M0-2** Modelo `organizations`, `users`, `memberships`, `roles`, `permissions`,
  `role_permissions` com migrations. Aceite: criar organização + usuário + papel via seed, login
  funcional, RBAC nega endpoint sem permissão com 403 (não 404, não 500).
- **M0-3** Middleware de contexto multi-tenant (injeção de `organization_id`, RLS). Aceite:
  teste automatizado prova que um usuário da organização A recebe 403/404 ao tentar ler/escrever
  um recurso da organização B, para cada entidade de domínio listada no modelo de dados.
- **M0-4** `audit_logs` como interceptor transversal. Aceite: qualquer escrita em entidade de
  domínio gera uma linha de auditoria com before/after; tentativa de UPDATE/DELETE direto em
  `audit_logs` é rejeitada pela policy do banco.

## Módulo 1 — Energy Monitor
- **M1-1** Cadastro de `regions` e `sites`. Aceite: CRUD completo com validação (área > 0,
  demanda autorizada > 0 quando informada); tela 5 e 6.
- **M1-2** Cadastro de `meters` vinculados a site/utility_account. Aceite: tela 7; medidor sem
  site é rejeitado na API, não só no formulário.
- **M1-3** Ingestão manual de leituras (upload de planilha) além de via IoT. Aceite: leituras
  importadas aparecem em `meter_readings` com `data_source_id` apontando para o batch.
- **M1-4** Dashboard de consumo por site/região/equipamento com comparação de períodos. Aceite:
  tela 12; todo gráfico tem toggle "período anterior" calculado sobre dados reais, nunca
  interpolado quando faltam leituras (mostra gap visível).
- **M1-5** Indicadores de desempenho energético (ex.: kWh/m², kWh/ocupante) e análise de custo
  por site. Aceite: fórmulas documentadas em `docs/decisions/` e cobertas por teste unitário.

## Módulo 2 — Bill Intelligence
- **M2-1** Upload de fatura PDF/planilha com criação de `ingestion_batch`. Aceite: tela 9;
  arquivo original preservado em `files`, nunca descartado após parse.
- **M2-2** Parser por template de concessionária + fila de revisão para baixa confiança. Aceite:
  nenhuma fatura entra em `audited` sem confirmação humana quando `confidence < limiar`
  configurado.
- **M2-3** Comparação de faturas (mesmo `utility_account`, períodos distintos) e detecção de
  inconsistência tarifária. Aceite: tela 11; cada inconsistência aponta a regra violada (ex.:
  "tarifa aplicada ≠ tarifa cadastrada vigente na data de emissão").
- **M2-4** Histórico de auditoria por fatura (quem revisou, o que mudou). Aceite: rastreável via
  `audit_logs`, exibido na tela 11.

## Módulo 3 — AI Anomaly Detection
- **M3-1** Motor de detecção (picos, consumo noturno fora de padrão, mudança brusca, desvio
  entre unidades comparáveis) com `methodology_version`. Aceite: saída sempre com `confidence`,
  `assumptions`, `data_source_ids`; testado contra casos sintéticos conhecidos (precisão/recall
  minimamente aceitável documentado).
- **M3-2** Classificação de severidade e estimativa de impacto financeiro determinística (usa
  tarifa vigente do site, não um valor fixo). Aceite: impacto recalculável e auditável linha a
  linha.
- **M3-3** Central de anomalias com filtros (tela 13) e Detalhamento (tela 14) com gráfico
  esperado-vs-real. Aceite: toda anomalia exibida tem link para "criar recomendação".
- **M3-4** Explicação textual determinística (template) a partir dos campos calculados; camada
  LLM de fluência é opcional e feature-flagged. Aceite: desligar a flag não altera nenhum número
  exibido, só a formatação da frase.

## Módulo 4 — Forecast Engine
- **M4-1** Motor de previsão de consumo/custo (mensal/anual) com intervalo de confiança. Aceite:
  tela 15; intervalo nunca omitido na UI.
- **M4-2** Simulação de cenários (ex.: "e se a unidade X reduzir consumo noturno em 15%?").
  Aceite: tela 16; cenário é um registro próprio (`scenario_id`), não sobrescreve a previsão
  base.
- **M4-3** Estimativa de demanda de pico. Aceite: usado por Energy Monitor e por alertas de
  ultrapassagem de demanda contratada.

## Módulo 5 — Efficiency Manager
- **M5-1** Identificação/priorização de oportunidades (`priority_score` determinístico). Aceite:
  tela 17; fórmula do score documentada e testada.
- **M5-2** Planos de ação com responsável e prazo, estados (`planned→in_progress→completed/
  overdue/cancelled`). Aceite: tela 18; plano vencido sem atualização gera notificação
  automática.
- **M5-3** Registro de intervenção e comparação antes/depois (liga-se à baseline do M&V).
  Aceite: comparação só é exibida como "verificada" após processo do Módulo 6.

## Módulo 6 — Measurement & Verification
- **M6-1** Criação de linha de base energética por site (IPMVP). Aceite: baseline versionada,
  nunca sobrescrita silenciosamente — nova baseline cria novo registro, mantém histórico.
- **M6-2** Ajustes por clima/produção/ocupação quando aplicável, com fatores explícitos e fonte
  documentada. Aceite: ajuste é opcional por `action_plan`; quando ausente, sistema rotula o
  resultado como "não ajustado" em vez de assumir ajuste neutro silenciosamente.
- **M6-3** Cálculo de economia estimada vs. verificada, com evidências anexadas. Aceite: tela 19;
  UI nunca mistura as duas categorias num único número agregado sem indicar a composição.

## Módulo 7 — Executive Intelligence
- **M7-1** Dashboard executivo com ranking de unidades e indicadores financeiros. Aceite: tela 3.
- **M7-2** Relatórios gerenciais/técnicos/auditoria com export PDF/XLSX/CSV. Aceite: telas 20–21;
  todo número exportado é rastreável a uma linha de origem (ver Jornada 5, critério de aceite).
- **M7-3** Comparação de desempenho entre unidades (benchmarking interno). Aceite: compara apenas
  unidades com `type` e perfil de ocupação compatíveis, nunca uma loja com um hospital sem
  normalização explícita.

## Módulo 8 — IoT & Integration Hub
- **M8-1** Interface comum de conector + implementação de referência Modbus TCP e MQTT.
  Aceite: health check, validação de faixa de valor, marcação `quality='suspect'` para fora de
  faixa.
- **M8-2** Cadastro de integrações (tela 23) com teste de conexão antes de ativar, credenciais
  em cofre (nunca texto puro). Aceite: erro de conexão é específico (timeout/auth/protocolo).
- **M8-3** Monitoramento de medidores com heartbeat (tela 8) e notificação de queda de
  comunicação. Aceite: ver Jornada 6, critério de aceite.
- **M8-4** Operação sem sensores (faturas/planilhas) como caminho padrão quando não há
  integração. Aceite: nenhuma tela do sistema assume que IoT existe; toda feature de consumo
  funciona só com dados de fatura.

## Módulo 9 — Notification Center
- **M9-1** Alertas internos + e-mail, preferências por usuário (tela 22). Aceite: usuário pode
  silenciar severidade `low` mas nunca `critical` por engano sem confirmação explícita.
- **M9-2** Atribuição de responsável e confirmação de recebimento. Aceite: notificação crítica
  sem confirmação em N horas escala automaticamente para o responsável hierárquico superior.

## Módulo 10 — Administration & Security
- **M10-1** Cadastro de organização, usuários, hierarquia de unidades, papéis/permissões (telas
  24–26). Aceite: todo endpoint sensível checa permissão no backend; teste cobre tentativa via
  chamada direta à API (não só via UI).
- **M10-2** Auditoria e histórico de atividades (tela 27). Aceite: busca por usuário/entidade/
  período, somente leitura.
- **M10-3** Administração global da VoltAI (tela 28) — visão cross-organization restrita a papel
  de plataforma (não um papel de cliente). Aceite: nenhum papel de organização cliente consegue
  ver dados de outra organização a partir desta tela.
- **M10-4** Gestão de funcionalidades habilitadas (feature flags por organização). Aceite:
  desabilitar um módulo esconde a navegação e bloqueia os endpoints correspondentes (defesa em
  profundidade, não só UI).

## Fora do escopo explícito da V1 (confirmar com cliente antes de priorizar)
- Controle remoto de equipamentos (proibido pelo prompt mestre na V1).
- OCR genérico "universal" de qualquer layout de fatura sem template cadastrado.
- Ajuste climático automático sem fonte de dados externa contratada/definida.
