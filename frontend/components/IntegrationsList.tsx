// frontend/components/IntegrationsList.tsx
"use client";
import { useEffect, useState } from "react";
import {
  activateIntegration, Integration, listIntegrations, testIntegrationConnection,
} from "../lib/integrations";

interface RowState {
  testResult: { status: string; error_code: string | null; message: string } | null;
  activateError: string | null;
}

export function IntegrationsList() {
  const [integrations, setIntegrations] = useState<Integration[] | null>(null);
  const [rowState, setRowState] = useState<Record<string, RowState>>({});

  async function refresh() {
    const result = await listIntegrations();
    setIntegrations(result.integrations);
  }

  useEffect(() => {
    refresh();
  }, []);

  async function handleTestConnection(id: string) {
    const testResult = await testIntegrationConnection(id);
    setRowState((prev) => ({ ...prev, [id]: { ...prev[id], testResult, activateError: null } }));
  }

  async function handleActivate(id: string) {
    try {
      await activateIntegration(id);
      setRowState((prev) => ({
        ...prev, [id]: { ...prev[id], activateError: null },
      }));
    } catch (err) {
      setRowState((prev) => ({
        ...prev, [id]: { ...prev[id], activateError: (err as Error).message },
      }));
    }
    await refresh(); // always refresh -- a failed activate still flips status to 'error' server-side
  }

  if (integrations === null) return <p>Carregando...</p>;
  if (integrations.length === 0) {
    return <p>Nenhuma integração cadastrada ainda. Operação por fatura/planilha continua normal.</p>;
  }

  return (
    <table>
      <thead>
        <tr>
          <th>Nome</th><th>Tipo</th><th>Status</th><th>Saúde</th><th>Último heartbeat</th>
          <th>Teste de conexão</th><th>Ações</th>
        </tr>
      </thead>
      <tbody>
        {integrations.map((integration) => {
          const state = rowState[integration.id];
          return (
            <tr key={integration.id}>
              <td>{integration.name}</td>
              <td>{integration.type}</td>
              <td>{integration.status}</td>
              <td>{integration.health_status}</td>
              <td>{integration.last_heartbeat_at ?? "nunca"}</td>
              <td>
                <button type="button" onClick={() => handleTestConnection(integration.id)}>
                  Testar conexão
                </button>
                {state?.testResult && (
                  state.testResult.status === "healthy" ? (
                    <p>Conexão OK</p>
                  ) : (
                    <p>Erro ({state.testResult.error_code}): {state.testResult.message}</p>
                  )
                )}
              </td>
              <td>
                {state?.activateError && <p role="alert">{state.activateError}</p>}
                {integration.status !== "active" && (
                  <button type="button" onClick={() => handleActivate(integration.id)}>Ativar</button>
                )}
              </td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}
