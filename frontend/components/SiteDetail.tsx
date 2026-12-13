// frontend/components/SiteDetail.tsx
"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { getSite, Site } from "../lib/sites";
import { createUtilityAccount, listUtilityAccounts, listMeters, Meter, UtilityAccount } from "../lib/meters";

export function SiteDetail({ siteId }: { siteId: string }) {
  const [site, setSite] = useState<Site | null>(null);
  const [utilityAccounts, setUtilityAccounts] = useState<UtilityAccount[]>([]);
  const [meters, setMeters] = useState<Meter[]>([]);
  const [providerName, setProviderName] = useState("");
  const [accountNumber, setAccountNumber] = useState("");

  useEffect(() => {
    getSite(siteId).then(setSite);
    listUtilityAccounts(siteId).then(setUtilityAccounts);
    listMeters(siteId).then(setMeters);
  }, [siteId]);

  async function handleCreateUtilityAccount() {
    const ua = await createUtilityAccount({
      site_id: siteId, utility_provider_name: providerName, account_number: accountNumber,
    });
    setUtilityAccounts((prev) => [...prev, ua]);
    setProviderName("");
    setAccountNumber("");
  }

  if (!site) return <p>Carregando...</p>;

  return (
    <div>
      <h2>{site.name}</h2>
      <dl>
        <dt>Tipo</dt><dd>{site.type}</dd>
        <dt>Área (m²)</dt><dd>{site.area_m2}</dd>
        <dt>Status</dt><dd>{site.status}</dd>
      </dl>

      <h3>Contas de concessionária</h3>
      <ul>
        {utilityAccounts.map((ua) => (
          <li key={ua.id}>{ua.utility_provider_name} — {ua.account_number}</li>
        ))}
      </ul>
      <div>
        <label htmlFor="ua-provider">Concessionária</label>
        <input id="ua-provider" aria-label="Concessionária" value={providerName}
               onChange={(e) => setProviderName(e.target.value)} />
        <label htmlFor="ua-account-number">Número da conta</label>
        <input id="ua-account-number" aria-label="Número da conta" value={accountNumber}
               onChange={(e) => setAccountNumber(e.target.value)} />
        <button type="button" onClick={handleCreateUtilityAccount}>
          Nova conta de concessionária
        </button>
      </div>

      <h3>Medidores</h3>
      <ul>
        {meters.map((m) => (
          <li key={m.id}><span>{m.serial_number}</span> ({m.unit}) — {m.status}</li>
        ))}
      </ul>

      <Link href={`/meters/new?site_id=${site.id}`}>Novo medidor</Link>
    </div>
  );
}
