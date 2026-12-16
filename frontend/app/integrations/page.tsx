// frontend/app/integrations/page.tsx
"use client";
import { useEffect, useState } from "react";
import { getMyFeatureFlags } from "../../lib/featureFlags";
import { IntegrationForm } from "../../components/IntegrationForm";
import { IntegrationsList } from "../../components/IntegrationsList";

export default function IntegrationsPage() {
  const [refreshKey, setRefreshKey] = useState(0);
  const [enabled, setEnabled] = useState<boolean | null>(null);

  useEffect(() => {
    getMyFeatureFlags().then((r) => setEnabled(r.flags.m8_iot_integration_hub ?? true));
  }, []);

  if (enabled === null) return <main><p>Carregando...</p></main>;
  if (!enabled) {
    return (
      <main>
        <h1>Integrações e fontes de dados</h1>
        <p>Módulo desabilitado para esta organização. Fale com o administrador da VoltAI.</p>
      </main>
    );
  }

  return (
    <main>
      <h1>Integrações e fontes de dados</h1>
      <p>
        Nenhuma tela deste sistema exige uma integração cadastrada aqui -- consumo, faturas e
        painéis continuam funcionando normalmente a partir de fatura/planilha quando esta lista
        está vazia (M8-4).
      </p>

      <h2>Nova integração</h2>
      <IntegrationForm onCreated={() => setRefreshKey((k) => k + 1)} />

      <h2>Integrações cadastradas</h2>
      <IntegrationsList key={refreshKey} />
    </main>
  );
}
