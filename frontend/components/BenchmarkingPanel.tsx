// frontend/components/BenchmarkingPanel.tsx
"use client";
import { useEffect, useState } from "react";
import { BenchmarkGroup, ExcludedBenchmarkSite, getBenchmarking } from "../lib/benchmarking";

export function BenchmarkingPanel() {
  const [groups, setGroups] = useState<BenchmarkGroup[] | null>(null);
  const [excluded, setExcluded] = useState<ExcludedBenchmarkSite[]>([]);

  useEffect(() => {
    getBenchmarking().then((r) => { setGroups(r.groups); setExcluded(r.excluded); });
  }, []);

  if (groups === null) return <p>Carregando...</p>;

  return (
    <div>
      <h2>Benchmarking interno</h2>
      <p>Unidades são comparadas apenas dentro do mesmo tipo e com perfil de ocupação registrado
        -- nunca uma unidade de varejo com um hospital sem normalização explícita.</p>
      {groups.map((group) => (
        <section key={group.site_type}>
          <h3>{group.site_type}</h3>
          <ol>
            {group.ranked.map((entry) => (
              <li key={entry.site_id}><span>{entry.site_name}</span> -- {entry.kwh_per_m2} kWh/m²</li>
            ))}
          </ol>
        </section>
      ))}
      {excluded.length > 0 && (
        <section>
          <h3>Não comparáveis</h3>
          <ul>
            {excluded.map((e) => <li key={e.site_id}>{e.site_name}: {e.reason}</li>)}
          </ul>
        </section>
      )}
    </div>
  );
}
