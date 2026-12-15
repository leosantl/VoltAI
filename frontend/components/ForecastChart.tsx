// frontend/components/ForecastChart.tsx
"use client";
import { useEffect, useState } from "react";
import { listForecasts, Forecast } from "../lib/forecasts";

const METRIC_LABELS: Record<string, string> = {
  consumption: "consumo", cost: "custo", demand: "demanda de pico",
};

export function ForecastChart({ siteId, metric }: { siteId: string; metric: "consumption" | "cost" | "demand" }) {
  const [forecasts, setForecasts] = useState<Forecast[]>([]);
  const [isEmpty, setIsEmpty] = useState(false);
  const [horizon, setHorizon] = useState<"monthly" | "annual">("monthly");

  useEffect(() => {
    listForecasts({ siteId, metric, horizon }).then((result) => {
      setForecasts(result.forecasts);
      setIsEmpty(result.is_empty);
    });
  }, [siteId, metric, horizon]);

  return (
    <div>
      <h3>Previsão de {METRIC_LABELS[metric]}</h3>
      <select aria-label="Horizonte" value={horizon}
              onChange={(e) => setHorizon(e.target.value as "monthly" | "annual")}>
        <option value="monthly">Mensal</option>
        <option value="annual">Anual</option>
      </select>
      {isEmpty && <p>Previsão não disponível ainda (histórico insuficiente de faturas auditadas).</p>}
      <table>
        <thead>
          <tr><th>Período</th><th>Previsto</th><th>Intervalo de confiança</th></tr>
        </thead>
        <tbody>
          {forecasts.map((f) => (
            <tr key={f.id}>
              <td>{f.period_start} a {f.period_end}</td>
              <td>{f.predicted_value}</td>
              <td>{f.confidence_low} – {f.confidence_high}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
