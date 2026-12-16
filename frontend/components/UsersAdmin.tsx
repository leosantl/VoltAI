// frontend/components/UsersAdmin.tsx
"use client";
import { useEffect, useState } from "react";
import { listMemberships, MembershipRow, patchMembership } from "../lib/memberships";

export function UsersAdmin() {
  const [rows, setRows] = useState<MembershipRow[] | null>(null);

  async function refresh() {
    setRows(await listMemberships());
  }

  useEffect(() => { refresh(); }, []);

  async function handleDeactivate(id: string) {
    await patchMembership(id, { status: "removed" });
    await refresh();
  }

  if (rows === null) return <p>Carregando...</p>;

  return (
    <table>
      <thead><tr><th>E-mail</th><th>Nome</th><th>Papel</th><th>Status</th><th>Ações</th></tr></thead>
      <tbody>
        {rows.map((row) => (
          <tr key={row.id}>
            <td>{row.user_email}</td>
            <td>{row.user_full_name ?? "-"}</td>
            <td>{row.role_name}</td>
            <td>{row.status}</td>
            <td>
              {row.status !== "removed" && (
                <button type="button" onClick={() => handleDeactivate(row.id)}>Desativar</button>
              )}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
