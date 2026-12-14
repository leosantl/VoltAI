// frontend/components/ImportBillForm.tsx
"use client";
import { useEffect, useState } from "react";
import { importBill, ImportBillResult } from "../lib/bills";
import { listUtilityAccounts, UtilityAccount } from "../lib/meters";

export function ImportBillForm() {
  const [utilityAccounts, setUtilityAccounts] = useState<UtilityAccount[]>([]);
  const [utilityAccountId, setUtilityAccountId] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [result, setResult] = useState<ImportBillResult | null>(null);

  useEffect(() => {
    listUtilityAccounts().then(setUtilityAccounts);
  }, []);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!file || !utilityAccountId) return;
    const batch = await importBill(utilityAccountId, file);
    setResult(batch);
  }

  return (
    <form onSubmit={handleSubmit}>
      <label htmlFor="bill-utility-account">Conta de concessionária</label>
      <select id="bill-utility-account" aria-label="Conta de concessionária" value={utilityAccountId}
              onChange={(e) => setUtilityAccountId(e.target.value)}>
        <option value="">Selecione...</option>
        {utilityAccounts.map((ua) => (
          <option key={ua.id} value={ua.id}>{ua.utility_provider_name} — {ua.account_number}</option>
        ))}
      </select>

      <label htmlFor="bill-file">Arquivo da fatura</label>
      <input id="bill-file" aria-label="Arquivo da fatura" type="file" accept=".csv"
             onChange={(e) => setFile(e.target.files?.[0] ?? null)} />

      <button type="submit">Importar fatura</button>

      {result && (
        <p>
          {result.status === "failed"
            ? "Importação falhou: nenhuma fatura pôde ser extraída do arquivo."
            : `Importação concluída (status: ${result.status}).`}
        </p>
      )}
    </form>
  );
}
