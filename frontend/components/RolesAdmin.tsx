// frontend/components/RolesAdmin.tsx
"use client";
import { useEffect, useState } from "react";
import { listRoles, RoleCatalogEntry } from "../lib/roles";

export function RolesAdmin() {
  const [roles, setRoles] = useState<RoleCatalogEntry[] | null>(null);

  useEffect(() => { listRoles().then(setRoles); }, []);

  if (roles === null) return <p>Carregando...</p>;

  return (
    <div>
      <p>Catálogo de papéis do sistema (somente leitura -- V1 não cria papéis customizados).</p>
      {roles.map((role) => (
        <section key={role.id}>
          <h3>{role.name}</h3>
          <ul>
            {role.permissions.map((code) => <li key={code}>{code}</li>)}
          </ul>
        </section>
      ))}
    </div>
  );
}
