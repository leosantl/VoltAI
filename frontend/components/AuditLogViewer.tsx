"use client";
import { useEffect, useState } from "react";
import { AuditLogEntry, listAuditLogs } from "../lib/audit";

export function AuditLogViewer() {
  const [entityType, setEntityType] = useState("");
  const [entries, setEntries] = useState<AuditLogEntry[] | null>(null);

  useEffect(() => {
    listAuditLogs({ entityType: entityType || undefined }).then((r) => setEntries(r.audit_logs));
  }, [entityType]);

  return (
    <div>
      <label>
        Entidade
        <input aria-label="Entidade" value={entityType} onChange={(e) => setEntityType(e.target.value)} />
      </label>
      {entries === null ? (
        <p>Carregando...</p>
      ) : entries.length === 0 ? (
        <p>Nenhum registro de auditoria encontrado.</p>
      ) : (
        <table>
          <thead><tr><th>Quando</th><th>Ação</th><th>Entidade</th><th>Id da entidade</th></tr></thead>
          <tbody>
            {entries.map((e) => (
              <tr key={e.id}>
                <td>{e.created_at}</td><td>{e.action}</td><td>{e.entity_type}</td><td>{e.entity_id}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}
