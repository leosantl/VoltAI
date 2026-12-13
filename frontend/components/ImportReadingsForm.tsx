// frontend/components/ImportReadingsForm.tsx
"use client";
import { useState } from "react";
import { importReadings, IngestionBatchResult } from "../lib/readings";

export function ImportReadingsForm() {
  const [file, setFile] = useState<File | null>(null);
  const [result, setResult] = useState<IngestionBatchResult | null>(null);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!file) return;
    const batch = await importReadings(file);
    setResult(batch);
  }

  return (
    <form onSubmit={handleSubmit}>
      <label htmlFor="readings-file">Arquivo de leituras</label>
      <input id="readings-file" aria-label="Arquivo de leituras" type="file" accept=".csv"
             onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
      <button type="submit">Importar</button>
      {result && (
        <p>
          {result.status === "succeeded" && "Importação concluída. "}
          {result.status === "partially_failed" && "Importação concluída com erros. "}
          {result.status === "failed" && "Importação falhou. "}
          {result.row_count ?? 0} linha(s) importada(s), {result.error_count ?? 0} erro(s).
        </p>
      )}
    </form>
  );
}
