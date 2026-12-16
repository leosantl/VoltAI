// frontend/app/integrations/page.tsx
"use client";
import { useState } from "react";
import { IntegrationForm } from "../../components/IntegrationForm";
import { IntegrationsList } from "../../components/IntegrationsList";

export default function IntegrationsPage() {
  const [refreshKey, setRefreshKey] = useState(0);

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
