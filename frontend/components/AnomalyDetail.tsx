// frontend/components/AnomalyDetail.tsx
"use client";
import { useEffect, useState } from "react";
import { getAnomaly, investigateAnomaly, resolveAnomaly, Anomaly } from "../lib/anomalies";
import {
  createRecommendationFromAnomaly, EaseOfImplementation,
} from "../lib/recommendations";

export function AnomalyDetail({ anomalyId }: { anomalyId: string }) {
  const [anomaly, setAnomaly] = useState<Anomaly | null>(null);
  const [causeNote, setCauseNote] = useState("");
  const [resolveError, setResolveError] = useState<string | null>(null);

  const [showRecoForm, setShowRecoForm] = useState(false);
  const [recoTitle, setRecoTitle] = useState("");
  const [recoSavings, setRecoSavings] = useState("");
  const [recoConfidence, setRecoConfidence] = useState("0.7500");
  const [recoEase, setRecoEase] = useState<EaseOfImplementation>("medium");
  const [recoCreated, setRecoCreated] = useState(false);
  const [recoError, setRecoError] = useState<string | null>(null);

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

  async function handleCreateRecommendation() {
    setRecoError(null);
    if (!recoTitle.trim() || !recoSavings.trim()) {
      setRecoError("Título e economia estimada são obrigatórios.");
      return;
    }
    try {
      await createRecommendationFromAnomaly(anomalyId, {
        title: recoTitle, estimated_savings_amount: recoSavings,
        confidence: recoConfidence, ease_of_implementation: recoEase,
      });
      setRecoCreated(true);
      setShowRecoForm(false);
    } catch (err) {
      setRecoError((err as Error).message);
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

      <div>
        <button type="button" onClick={() => setShowRecoForm((v) => !v)}>
          Criar recomendação
        </button>
        {recoCreated && <p>Recomendação criada com sucesso.</p>}
        {showRecoForm && (
          <div>
            <label htmlFor="reco-title">Título da recomendação</label>
            <input id="reco-title" aria-label="Título da recomendação" value={recoTitle}
                   onChange={(e) => setRecoTitle(e.target.value)} />

            <label htmlFor="reco-savings">Economia estimada (R$)</label>
            <input id="reco-savings" aria-label="Economia estimada (R$)" value={recoSavings}
                   onChange={(e) => setRecoSavings(e.target.value)} />

            <label htmlFor="reco-confidence">Confiança</label>
            <input id="reco-confidence" aria-label="Confiança" value={recoConfidence}
                   onChange={(e) => setRecoConfidence(e.target.value)} />

            <label htmlFor="reco-ease">Facilidade de implementação</label>
            <select id="reco-ease" aria-label="Facilidade de implementação" value={recoEase}
                    onChange={(e) => setRecoEase(e.target.value as EaseOfImplementation)}>
              <option value="easy">Fácil</option>
              <option value="medium">Média</option>
              <option value="hard">Difícil</option>
            </select>

            <button type="button" onClick={handleCreateRecommendation}>
              Salvar recomendação
            </button>
            {recoError && <p role="alert">{recoError}</p>}
          </div>
        )}
      </div>
    </div>
  );
}
