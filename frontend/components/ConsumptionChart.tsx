// frontend/components/ConsumptionChart.tsx
"use client";
import { useEffect, useState } from "react";
import { getConsumptionDashboard, ConsumptionDashboard, PeriodPoint } from "../lib/dashboard";

export function ConsumptionChart({ siteId }: { siteId: string }) {
  const [data, setData] = useState<ConsumptionDashboard | null>(null);
  const [showPrevious, setShowPrevious] = useState(false);

  useEffect(() => {
    getConsumptionDashboard(siteId).then(setData);
  }, [siteId]);

  if (!data) return <p>Carregando...</p>;
  if (data.is_empty) return <p>Nenhum medidor cadastrado para este site ainda.</p>;

  const points: PeriodPoint[] = showPrevious ? data.previous_period : data.current_period;

  return (
    <div>
      <h3>Consumo por período (site)</h3>
      <button type="button" onClick={() => setShowPrevious((prev) => !prev)}>
        {showPrevious ? "Ver período atual" : "Ver período anterior"}
      </button>
      <table>
        <thead><tr><th>Mês</th><th>Consumo (kWh)</th></tr></thead>
        <tbody>
          {points.map((p) => (
            <tr key={p.period}>
              <td>{p.period}</td>
              <td>{p.has_data ? p.consumption_kwh : "Sem dados (gap)"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
