// frontend/components/AnomalyCentral.tsx
"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { listAnomalies, Anomaly } from "../lib/anomalies";

export function AnomalyCentral() {
  const [anomalies, setAnomalies] = useState<Anomaly[]>([]);
  const [isEmpty, setIsEmpty] = useState(false);
  const [severity, setSeverity] = useState("");
  const [status, setStatus] = useState("");

  useEffect(() => {
    listAnomalies({ severity: severity || undefined, status: status || undefined }).then((result) => {
      setAnomalies(result.anomalies);
      setIsEmpty(result.is_empty);
    });
  }, [severity, status]);

  return (
    <div>
      <h2>Central de anomalias</h2>
      <select aria-label="Filtrar por severidade" value={severity}
              onChange={(e) => setSeverity(e.target.value)}>
        <option value="">Todas as severidades</option>
        <option value="low">Baixa</option>
        <option value="medium">Média</option>
        <option value="high">Alta</option>
        <option value="critical">Crítica</option>
      </select>
      <select aria-label="Filtrar por status" value={status}
              onChange={(e) => setStatus(e.target.value)}>
        <option value="">Todos os status</option>
        <option value="open">Aberta</option>
        <option value="investigating">Investigando</option>
        <option value="resolved">Resolvida</option>
        <option value="dismissed">Descartada</option>
      </select>
      {isEmpty && <p>Nenhuma anomalia detectada ainda.</p>}
      <table>
        <tbody>
          {anomalies.map((a) => (
            <tr key={a.id}>
              <td><Link href={`/anomalies/${a.id}`}>{a.anomaly_type}</Link></td>
              <td>{a.severity}</td>
              <td>{a.status}</td>
              <td>{a.period_start} a {a.period_end}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
