"use client";
import { useEffect, useState } from "react";
import { getMyOrganization, Organization, patchMyOrganization } from "../lib/organizations";

export function OrganizationSettings() {
  const [org, setOrg] = useState<Organization | null>(null);
  const [timezone, setTimezone] = useState("");

  useEffect(() => {
    getMyOrganization().then((o) => { setOrg(o); setTimezone(o.timezone); });
  }, []);

  async function handleSave() {
    const updated = await patchMyOrganization({ timezone });
    setOrg(updated);
  }

  if (org === null) return <p>Carregando...</p>;

  return (
    <div>
      <label>
        Fuso horário
        <input aria-label="Fuso horário" value={timezone} onChange={(e) => setTimezone(e.target.value)} />
      </label>
      <button type="button" onClick={handleSave}>Salvar</button>
    </div>
  );
}
