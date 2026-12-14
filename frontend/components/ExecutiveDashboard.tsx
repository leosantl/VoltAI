// frontend/components/ExecutiveDashboard.tsx
"use client";
import { useEffect, useState } from "react";
import { getExecutiveDashboard, ExecutiveDashboard as ExecutiveDashboardData } from "../lib/dashboard";

export function ExecutiveDashboard() {
  const [data, setData] = useState<ExecutiveDashboardData | null>(null);

  useEffect(() => {
    getExecutiveDashboard().then(setData);
  }, []);

  if (!data) return <p>Carregando...</p>;
  if (data.is_empty) return <p>Nenhum dado de fatura auditada disponível ainda.</p>;

  return (
    <div>
      <h2>Ranking de unidades por custo</h2>
      <table>
        <thead><tr><th>#</th><th>Unidade</th><th>Custo total</th><th>Consumo (kWh)</th></tr></thead>
        <tbody>
          {data.ranking.map((r) => (
            <tr key={r.site_id}>
              <td>{r.rank}</td><td>{r.site_name}</td>
              <td>{r.total_cost_amount}</td><td>{r.total_consumption_kwh}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p>Custo total da organização: <strong>{data.total_cost_amount}</strong></p>
      <p>Consumo total da organização: <strong>{data.total_consumption_kwh}</strong></p>
    </div>
  );
}
