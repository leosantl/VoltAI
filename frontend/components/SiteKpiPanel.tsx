// frontend/components/SiteKpiPanel.tsx
"use client";
import { useEffect, useState } from "react";
import { getSiteKpis, SiteKpis } from "../lib/dashboard";

function displayOrUnavailable(value: string | null): string {
  return value ?? "Não disponível";
}

export function SiteKpiPanel({ siteId }: { siteId: string }) {
  const [kpis, setKpis] = useState<SiteKpis | null>(null);

  useEffect(() => {
    getSiteKpis(siteId).then(setKpis);
  }, [siteId]);

  if (!kpis) return <p>Carregando...</p>;
  if (kpis.is_empty) return <p>Nenhum indicador disponível para este site ainda.</p>;

  return (
    <dl>
      <dt>kWh/m²</dt><dd>{displayOrUnavailable(kpis.kwh_per_m2)}</dd>
      <dt>kWh/ocupante</dt><dd>{displayOrUnavailable(kpis.kwh_per_occupant)}</dd>
      <dt>Custo por kWh</dt><dd>{displayOrUnavailable(kpis.cost_per_kwh)}</dd>
      <dt>Consumo total (kWh)</dt><dd>{kpis.total_consumption_kwh}</dd>
      <dt>Custo total</dt><dd>{kpis.total_cost_amount}</dd>
    </dl>
  );
}
