// frontend/components/EquipmentConsumptionList.tsx
"use client";
import { useEffect, useState } from "react";
import {
  getEquipmentConsumptionDashboard, EquipmentConsumptionDashboard, PeriodPoint,
} from "../lib/dashboard";

export function EquipmentConsumptionList({ siteId }: { siteId: string }) {
  const [data, setData] = useState<EquipmentConsumptionDashboard | null>(null);
  const [showPrevious, setShowPrevious] = useState(false);

  useEffect(() => {
    getEquipmentConsumptionDashboard(siteId).then(setData);
  }, [siteId]);

  if (!data) return <p>Carregando...</p>;
  if (data.is_empty) return <p>Nenhum medidor de equipamento cadastrado para este site ainda.</p>;

  return (
    <div>
      <h3>Consumo por equipamento</h3>
      <button type="button" onClick={() => setShowPrevious((prev) => !prev)}>
        {showPrevious ? "Ver período atual" : "Ver período anterior"}
      </button>
      {data.equipment.map((eq) => {
        const points: PeriodPoint[] = showPrevious ? eq.previous_period : eq.current_period;
        return (
          <div key={eq.meter_id}>
            <h4>{eq.serial_number}</h4>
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
      })}
    </div>
  );
}
