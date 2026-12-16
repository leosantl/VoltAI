"use client";
import { useEffect, useState } from "react";
import {
  FeatureFlagEntry, PlatformOrganization, getFeatureFlagsForOrganization,
  listPlatformOrganizations, setFeatureFlag,
} from "../lib/platform";

export function PlatformAdminPanel() {
  const [orgs, setOrgs] = useState<PlatformOrganization[] | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [flags, setFlags] = useState<FeatureFlagEntry[] | null>(null);
  const [accessDenied, setAccessDenied] = useState(false);

  useEffect(() => {
    listPlatformOrganizations()
      .then((r) => setOrgs(r.organizations))
      .catch(() => setAccessDenied(true));
  }, []);

  async function selectOrg(id: string) {
    setSelected(id);
    const r = await getFeatureFlagsForOrganization(id);
    setFlags(r.flags);
  }

  async function toggleFlag(moduleKey: string, currentlyEnabled: boolean) {
    if (!selected) return;
    await setFeatureFlag({ organizationId: selected, moduleKey, enabled: !currentlyEnabled });
    const r = await getFeatureFlagsForOrganization(selected);
    setFlags(r.flags);
  }

  // Client-side gating here is a UX convenience only -- a clear "access denied" state
  // instead of a crash or a panel that silently does nothing. The real enforcement is
  // server-side: routes_platform.py's require_permission("platform.read"/"platform.manage")
  // rejects these calls with 403 regardless of what this component renders.
  if (accessDenied) {
    return <p>Acesso restrito. Esta área é exclusiva para administradores da plataforma VoltAI.</p>;
  }

  if (orgs === null) return <p>Carregando...</p>;

  return (
    <div>
      <h2>Organizações</h2>
      <ul>
        {orgs.map((org) => (
          <li key={org.id}>
            <button type="button" onClick={() => selectOrg(org.id)}>{org.name}</button>
          </li>
        ))}
      </ul>
      {flags && (
        <div>
          <h2>Funcionalidades habilitadas</h2>
          {flags.map((flag) => (
            <label key={flag.module_key}>
              <input type="checkbox" aria-label={flag.module_key} checked={flag.enabled}
                     onChange={() => toggleFlag(flag.module_key, flag.enabled)} />
              {flag.module_key}
            </label>
          ))}
        </div>
      )}
    </div>
  );
}
