// frontend/components/MeasurementVerification.tsx
"use client";
import { useEffect, useState } from "react";
import {
  ActionPlanMeasurementView, createBaseline, createSavingsMeasurement,
  getActionPlanMeasurement,
} from "../lib/measurements";

const ESTIMATED_LABEL = "estimado, não confirmado"; // reused verbatim from Fase 8/ADR-0016

export function MeasurementVerification({ actionPlanId }: { actionPlanId: string }) {
  const [view, setView] = useState<ActionPlanMeasurementView | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function refresh() {
    setView(await getActionPlanMeasurement(actionPlanId));
  }

  useEffect(() => {
    refresh();
  }, [actionPlanId]);

  async function handleCreateBaseline() {
    setError(null);
    try {
      await createBaseline(actionPlanId);
      await refresh();
    } catch (err) {
      setError((err as Error).message);
    }
  }

  async function handleCreateMeasurement() {
    setError(null);
    try {
      await createSavingsMeasurement(actionPlanId);
      await refresh();
    } catch (err) {
      setError((err as Error).message);
    }
  }

  if (view === null) return <p>Carregando...</p>;

  const { baseline, savings_measurement: measurement } = view;

  return (
    <div>
      {error && <p role="alert">{error}</p>}

      <section>
        <h2>Linha de base</h2>
        {baseline ? (
          <dl>
            <dt>Método</dt><dd>{baseline.method}</dd>
            <dt>Período</dt><dd>{baseline.period_start} a {baseline.period_end}</dd>
            <dt>Consumo da linha de base</dt>
            <dd>{baseline.baseline_consumption} <span>{baseline.unit}</span></dd>
          </dl>
        ) : (
          <p>Nenhuma baseline registrada para este plano ainda.</p>
        )}
        <button type="button" onClick={handleCreateBaseline}>Registrar nova baseline</button>
      </section>

      <section>
        <h2>Ajuste</h2>
        <p>{measurement ? measurement.adjustment_label : "não ajustado"}</p>
        {measurement?.adjusted_baseline_consumption && (
          <p>Consumo da linha de base ajustado: {measurement.adjusted_baseline_consumption}</p>
        )}
      </section>

      <section>
        <h2>Economia</h2>
        {measurement ? (
          <div>
            <article>
              <h3>Estimada ({ESTIMATED_LABEL})</h3>
              <p>{measurement.estimated_savings}</p>
            </article>
            {measurement.savings_type === "verified" ? (
              <article>
                <h3>Verificada</h3>
                <p>{measurement.verified_savings}</p>
              </article>
            ) : (
              <article>
                <p>Disponível após o processo de verificação (M6-3)</p>
              </article>
            )}
          </div>
        ) : (
          <p>Nenhuma medição registrada para este plano ainda.</p>
        )}
        <button type="button" onClick={handleCreateMeasurement}>Registrar medição</button>
      </section>
    </div>
  );
}
