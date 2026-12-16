// frontend/components/IntegrationForm.tsx
"use client";
import { useState } from "react";
import {
  createIntegration, Integration, IntegrationType, SUPPORTED_INTEGRATION_TYPES,
} from "../lib/integrations";

export function IntegrationForm({ onCreated }: { onCreated: (integration: Integration) => void }) {
  const [type, setType] = useState<IntegrationType>(SUPPORTED_INTEGRATION_TYPES[0]);
  const [name, setName] = useState("");
  const [credentialRef, setCredentialRef] = useState("");
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    try {
      const integration = await createIntegration({
        type, name, ...(credentialRef ? { credential_ref: credentialRef } : {}),
      });
      onCreated(integration);
      setName("");
      setCredentialRef("");
    } catch (err) {
      setError((err as Error).message);
    }
  }

  return (
    <form onSubmit={handleSubmit}>
      {error && <p role="alert">{error}</p>}

      <label htmlFor="integration-type">Tipo de integração</label>
      <select id="integration-type" aria-label="Tipo de integração" value={type}
              onChange={(e) => setType(e.target.value as IntegrationType)}>
        {SUPPORTED_INTEGRATION_TYPES.map((t) => <option key={t} value={t}>{t}</option>)}
      </select>

      <label htmlFor="integration-name">Nome</label>
      <input id="integration-name" aria-label="Nome" value={name}
             onChange={(e) => setName(e.target.value)} />

      <label htmlFor="integration-credential-ref">Referência de credencial</label>
      <input id="integration-credential-ref" aria-label="Referência de credencial"
             value={credentialRef} onChange={(e) => setCredentialRef(e.target.value)}
             placeholder="ex.: vault://gateway-a (nunca a senha/token em si)" />
      <p>
        Este campo guarda apenas uma referência a um cofre de segredos -- nunca a credencial em
        texto puro (ADR-0020). A resolução real de um cofre fica fora do escopo desta versão.
      </p>

      <button type="submit">Cadastrar integração</button>
    </form>
  );
}
