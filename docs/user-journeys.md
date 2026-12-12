# VoltAI Enterprise — Jornadas de Usuário (Fase 1)

Papéis principais: **Administrador da Organização**, **Gestor de Unidade**, **Analista de
Faturas (Auditor)**, **Executivo/Diretoria**. Cada jornada referencia as telas da lista de 28 do
prompt mestre pelo número.

## Jornada 1 — Onboarding da organização (Administrador)
1. Admin recebe convite → Login (tela 1) → aceita termos, configura MFA no provedor OIDC.
2. Seleção de organização (tela 2) — só uma organização no convite inicial, segue direto.
3. Configurações da organização (tela 26): define fuso horário, política de retenção, unidades
   padrão (kWh/m²), marca visual (opcional).
4. Cadastro de unidade (tela 5) para cada site; opcionalmente importa via planilha em lote.
5. Cadastro de medidores (tela 7) por site, vinculando a uma `utility_account` quando é medidor
   de faturamento.
6. Gestão de usuários (tela 24) e Gestão de equipes e permissões (tela 25): convida Gestores de
   Unidade e Auditores, atribui papéis.
7. Critério de aceite: ao final, existe ao menos 1 site com ao menos 1 medidor e ao menos 1
   usuário com papel `facility_manager` convidado — só então o Dashboard executivo passa a
   mostrar dados reais em vez de estado vazio.

## Jornada 2 — Importação e auditoria da primeira fatura (Auditor)
1. Login → Seleção de organização → Importação de faturas (tela 9): upload de PDF ou planilha.
2. Sistema cria `ingestion_batch`, enfileira parsing assíncrono; tela mostra estado de
   carregamento com progresso.
3. Revisão de faturas (tela 10): se o parser reconheceu o template da concessionária, os campos
   extraídos aparecem pré-preenchidos com indicação de confiança; campos de baixa confiança são
   marcados para revisão manual obrigatória antes de confirmar.
4. Auditor confirma ou corrige valores → fatura passa a `audited`.
5. Auditoria de faturas (tela 11): sistema compara com faturas anteriores do mesmo
   `utility_account` e com a tarifa vigente, sinalizando inconsistências (ex.: tarifa aplicada
   diverge da tabela cadastrada, valor de demanda contratada excedido sem multa cobrada quando
   deveria haver, etc.).
6. Critério de aceite: nenhuma fatura é usada por outro módulo (anomalias, forecast, M&V)
   enquanto estiver em `imported`/`under_review` — só faturas `audited` entram nos cálculos.

## Jornada 3 — Investigação de uma anomalia (Gestor de Unidade)
1. Gestor recebe notificação (push in-app + e-mail) de uma anomalia crítica → Central de
   notificações (tela 22) ou direto pelo link da notificação.
2. Central de anomalias (tela 13): lista filtrável por severidade/site/status.
3. Detalhamento de anomalia (tela 14): vê o gráfico do período com a faixa esperada vs. real, a
   explicação determinística ("consumo noturno 18% acima do padrão..."), premissas, fontes de
   dados e nível de confiança.
4. Gestor marca como "investigando", registra uma nota, e cria uma Recomendação a partir da
   anomalia (ou vincula a uma existente) → segue para Recomendações de eficiência (tela 17).
5. Critério de aceite: toda anomalia tem um caminho de 1 clique para "criar ação a partir disto";
   nenhuma anomalia pode ser "resolvida" sem nota de causa registrada (auditável).

## Jornada 4 — Da recomendação ao resultado verificado (Gestor de Unidade + Admin)
1. Recomendações de eficiência (tela 17): Gestor prioriza por `priority_score` (impacto ×
   confiança × facilidade), aprova uma.
2. Planos de ação (tela 18): cria plano com responsável e prazo; sistema registra `baseline`
   automaticamente a partir do histórico do site (linha de base energética).
3. Ao concluir a intervenção, Gestor registra no plano a data de conclusão e evidências (fotos/
   laudo) em Medição e verificação (tela 19).
4. Sistema calcula economia **estimada** imediatamente (determinístico, a partir da baseline) e
   marca separadamente quando vira economia **verificada** (após período de comparação pós-
   intervenção, com ajustes quando aplicável).
5. Critério de aceite: o dashboard e os relatórios sempre distinguem visualmente "estimado" de
   "verificado" — nunca somam os dois como se fossem a mesma categoria.

## Jornada 5 — Revisão executiva mensal (Executivo)
1. Login (SSO) → Dashboard executivo (tela 3): ranking de unidades por custo, consumo, desvio vs.
   previsão, e total de economia verificada no período.
2. Portfólio de unidades (tela 4): drill-down por região/site.
3. Relatórios executivos (tela 20): gera relatório do mês (PDF/XLSX), com indicadores
   financeiros e ranking, para apresentação à diretoria.
4. Critério de aceite: todo número do relatório executivo é rastreável até uma linha em
   `energy_bills`, `meter_readings` ou `savings_measurements` — o relatório nunca mostra um
   número que não exista em uma dessas tabelas (ou seja, nenhum número "gerado por IA" sem
   origem auditável).

## Jornada 6 — Integração de um site com IoT (Administrador + Especialista técnico do cliente)
1. Integrações e fontes de dados (tela 23): Admin cadastra uma nova integração (ex.: gateway
   Modbus TCP de uma subestação).
2. Sistema testa a conexão (health check) antes de ativar; se falhar, mostra erro específico
   (timeout, protocolo incompatível, credencial inválida) — nunca um erro genérico.
3. Uma vez `active`, o conector começa a alimentar `meter_readings` para os medidores mapeados;
   Monitoramento de medidores (tela 8) mostra o heartbeat e a última leitura recebida por medidor.
4. Critério de aceite: se o heartbeat de uma integração ficar sem leitura por mais que o
   intervalo esperado, uma notificação `integration_down` é criada automaticamente — a ausência
   de dado é tratada como evento de primeira classe, não como "zero consumo".
