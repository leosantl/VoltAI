// frontend/components/SiteForm.tsx
"use client";
import { useEffect, useState } from "react";
import { createSite, listRegions, Region, Site } from "../lib/sites";

export function SiteForm({ onCreated }: { onCreated: (site: Site) => void }) {
  const [name, setName] = useState("");
  const [areaM2, setAreaM2] = useState("");
  const [regionId, setRegionId] = useState("");
  const [regions, setRegions] = useState<Region[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    listRegions().then(setRegions);
  }, []);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    const area = Number(areaM2);
    if (!area || area <= 0) {
      setError("Área deve ser maior que zero");
      return;
    }
    setError(null);
    const site = await createSite({
      name,
      area_m2: area,
      ...(regionId ? { region_id: regionId } : {}),
    });
    onCreated(site);
  }

  return (
    <form onSubmit={handleSubmit}>
      <label htmlFor="site-name">Nome</label>
      <input id="site-name" aria-label="Nome" value={name} onChange={(e) => setName(e.target.value)} />

      <label htmlFor="site-area">Área (m²)</label>
      <input id="site-area" aria-label="Área (m²)" value={areaM2}
             onChange={(e) => setAreaM2(e.target.value)} />

      <label htmlFor="site-region">Região</label>
      <select id="site-region" aria-label="Região" value={regionId}
              onChange={(e) => setRegionId(e.target.value)}>
        <option value="">Sem região</option>
        {regions.map((r) => (
          <option key={r.id} value={r.id}>{r.name}</option>
        ))}
      </select>

      {error && <p role="alert">{error}</p>}
      <button type="submit">Salvar unidade</button>
    </form>
  );
}
