// frontend/components/SitesList.tsx
"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { listSites, listRegions, Region, Site } from "../lib/sites";

export function SitesList() {
  const [sites, setSites] = useState<Site[]>([]);
  const [regions, setRegions] = useState<Region[]>([]);
  const [regionFilter, setRegionFilter] = useState("");

  useEffect(() => {
    listRegions().then(setRegions);
  }, []);

  useEffect(() => {
    listSites(regionFilter || undefined).then(setSites);
  }, [regionFilter]);

  return (
    <div>
      <Link href="/sites/new">Nova unidade</Link>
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
