// frontend/components/ScenarioSimulator.tsx
"use client";
import { useEffect, useState } from "react";
import { listForecasts, simulateScenario, Forecast } from "../lib/forecasts";

export function ScenarioSimulator({ siteId }: { siteId: string }) {
  const [reductionPct, setReductionPct] = useState("15");
  const [metric, setMetric] = useState<"consumption" | "cost">("consumption");
  const [baseForecasts, setBaseForecasts] = useState<Forecast[]>([]);
  const [scenarioForecasts, setScenarioForecasts] = useState<Forecast[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    listForecasts({ siteId, metric, horizon: "monthly" }).then((result) => {
      setBaseForecasts(result.forecasts);
    });
  }, [siteId, metric]);

  async function handleSimulate() {
    setError(null);
    setLoading(true);
    try {
      const result = await simulateScenario({ siteId, metric, horizon: "monthly", reductionPct });
      setScenarioForecasts(result.forecasts);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setLoading(false);
    }
  }

  return (
    <div>
      <h2>Simulador de redução de consumo noturno</h2>
      <label htmlFor="scenario-metric">Métrica</label>
      <select id="scenario-metric" value={metric}
              onChange={(e) => setMetric(e.target.value as "consumption" | "cost")}>
        <option value="consumption">Consumo</option>
        <option value="cost">Custo</option>
      </select>
      <label htmlFor="scenario-reduction">Reduzir consumo noturno em (%)</label>
      <input id="scenario-reduction" type="number" min="0" max="100" value={reductionPct}
             onChange={(e) => setReductionPct(e.target.value)} />
      <button type="button" onClick={handleSimulate} disabled={loading}>
        {loading ? "Simulando..." : "Simular"}
      </button>
      {error && <p role="alert">{error}</p>}

      {scenarioForecasts.length > 0 && (
        <div>
          <h3>Comparação: previsão base vs. cenário</h3>
          <table>
            <thead><tr><th>Período</th><th>Base</th><th>Cenário</th></tr></thead>
            <tbody>
              {scenarioForecasts.map((s) => {
                const base = baseForecasts.find((b) => b.period_start === s.period_start);
                return (
                  <tr key={s.id}>
                    <td>{s.period_start} a {s.period_end}</td>
                    <td>{base ? `${base.predicted_value} (${base.confidence_low}–${base.confidence_high})` : "—"}</td>
                    <td>{s.predicted_value} ({s.confidence_low}–{s.confidence_high})</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
