// frontend/components/SitesList.tsx
"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { listSites, listRegions, createRegion, Region, Site } from "../lib/sites";

export function SitesList() {
  const [sites, setSites] = useState<Site[]>([]);
  const [regions, setRegions] = useState<Region[]>([]);
  const [regionFilter, setRegionFilter] = useState("");
  const [newRegionName, setNewRegionName] = useState("");

  useEffect(() => {
    listRegions().then(setRegions);
  }, []);

  useEffect(() => {
    listSites(regionFilter || undefined).then(setSites);
  }, [regionFilter]);

  async function handleCreateRegion() {
    const region = await createRegion({ name: newRegionName });
    setRegions((prev) => [...prev, region]);
    setNewRegionName("");
  }

  return (
    <div>
      <Link href="/sites/new">Nova unidade</Link>
      <div>
        <label htmlFor="new-region-name">Nova região</label>
        <input id="new-region-name" aria-label="Nova região" value={newRegionName}
               onChange={(e) => setNewRegionName(e.target.value)} />
        <button type="button" onClick={handleCreateRegion}>Criar região</button>
      </div>
      <select aria-label="Filtrar por região" value={regionFilter}
              onChange={(e) => setRegionFilter(e.target.value)}>
        <option value="">Todas as regiões</option>
        {regions.map((r) => (
          <option key={r.id} value={r.id}>{r.name}</option>
        ))}
      </select>
      <table>
        <tbody>
          {sites.map((site) => (
            <tr key={site.id}>
              <td><Link href={`/sites/${site.id}`}>{site.name}</Link></td>
              <td>{site.type}</td>
              <td>{site.status}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
