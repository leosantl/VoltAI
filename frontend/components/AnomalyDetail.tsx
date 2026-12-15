// frontend/components/AnomalyDetail.tsx
"use client";
import { useEffect, useState } from "react";
import { getAnomaly, investigateAnomaly, resolveAnomaly, Anomaly } from "../lib/anomalies";

export function AnomalyDetail({ anomalyId }: { anomalyId: string }) {
  const [anomaly, setAnomaly] = useState<Anomaly | null>(null);
  const [causeNote, setCauseNote] = useState("");
  const [resolveError, setResolveError] = useState<string | null>(null);

  useEffect(() => {
    getAnomaly(anomalyId).then(setAnomaly);
  }, [anomalyId]);

  async function handleInvestigate() {
    const updated = await investigateAnomaly(anomalyId);
    setAnomaly(updated);
  }

  async function handleResolve() {
    setResolveError(null);
    if (!causeNote.trim()) {
      setResolveError("Nota de causa é obrigatória para resolver uma anomalia.");
      return;
    }
    try {
      const updated = await resolveAnomaly(anomalyId, causeNote);
      setAnomaly(updated);
    } catch (err) {
      setResolveError((err as Error).message);
    }
  }

  if (!anomaly) return <p>Carregando...</p>;

  return (
    <div>
      <h2>Anomalia — {anomaly.anomaly_type}</h2>
      <dl>
        <dt>Severidade</dt><dd>{anomaly.severity}</dd>
        <dt>Status</dt><dd>{anomaly.status}</dd>
        <dt>Período</dt><dd>{anomaly.period_start} a {anomaly.period_end}</dd>
        <dt>Confiança</dt><dd>{anomaly.confidence}</dd>
        <dt>Impacto financeiro estimado</dt>
        <dd>{anomaly.estimated_impact_amount ?? "Não pôde ser estimado (sem tarifa vigente)"}</dd>
      </dl>

      <h3>Explicação</h3>
      <p>{anomaly.explanation_text}</p>

      <h3>Esperado vs. real</h3>
      <table>
        <thead><tr><th>Período</th><th>Esperado</th><th>Real</th></tr></thead>
        <tbody>
          {anomaly.assumptions.chart_points.map((p, idx) => (
            <tr key={idx}><td>{p.period}</td><td>{p.expected}</td><td>{p.actual}</td></tr>
          ))}
        </tbody>
      </table>

      <h3>Premissas</h3>
      <ul>
        {anomaly.assumptions.notes.map((n, idx) => <li key={idx}>{n}</li>)}
      </ul>

      <h3>Fontes de dados</h3>
      <ul>
        {anomaly.data_source_ids.map((id) => <li key={id}>{id}</li>)}
      </ul>

      <button type="button" onClick={handleInvestigate}>Marcar como investigando</button>

      <div>
        <label htmlFor="cause-note">Nota de causa</label>
        <textarea id="cause-note" aria-label="Nota de causa" value={causeNote}
                  onChange={(e) => setCauseNote(e.target.value)} />
        <button type="button" onClick={handleResolve}>Resolver</button>
        {resolveError && <p role="alert">{resolveError}</p>}
      </div>

      <button type="button" disabled title="Disponível na Fase 8 — Gestão de eficiência (Módulo 5)">
        Criar recomendação (em breve)
      </button>
    </div>
  );
}
