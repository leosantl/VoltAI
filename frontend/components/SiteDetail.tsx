// frontend/components/SiteDetail.tsx
"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { getSite, Site } from "../lib/sites";

export function SiteDetail({ siteId }: { siteId: string }) {
  const [site, setSite] = useState<Site | null>(null);

  useEffect(() => {
    getSite(siteId).then(setSite);
  }, [siteId]);

  if (!site) return <p>Carregando...</p>;

  return (
    <div>
      <h2>{site.name}</h2>
      <dl>
        <dt>Tipo</dt><dd>{site.type}</dd>
        <dt>Área (m²)</dt><dd>{site.area_m2}</dd>
        <dt>Status</dt><dd>{site.status}</dd>
      </dl>
      <Link href={`/meters/new?site_id=${site.id}`}>Novo medidor</Link>
    </div>
  );
}
