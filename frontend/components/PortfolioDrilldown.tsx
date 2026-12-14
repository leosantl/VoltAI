// frontend/components/PortfolioDrilldown.tsx
"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { getPortfolio, Portfolio } from "../lib/dashboard";

export function PortfolioDrilldown() {
  const [portfolio, setPortfolio] = useState<Portfolio | null>(null);

  useEffect(() => {
    getPortfolio().then(setPortfolio);
  }, []);

  if (!portfolio) return <p>Carregando...</p>;
  if (portfolio.is_empty) return <p>Nenhuma unidade cadastrada ainda.</p>;

  return (
    <div>
      {portfolio.regions.map((region) => (
        <section key={region.id ?? "sem-regiao"}>
          <h3>{region.name}</h3>
          <ul>
            {region.sites.map((site) => (
              <li key={site.id}>
                <Link href={`/dashboard/${site.id}`}>{site.name}</Link>
                {" — "}
                {site.total_consumption_kwh ?? "Sem dados"} kWh / {site.total_cost_amount ?? "Sem dados"}
              </li>
            ))}
          </ul>
        </section>
      ))}
    </div>
  );
}
