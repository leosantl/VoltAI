// frontend/components/MetersStatusList.tsx
"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { Integration, listIntegrations } from "../lib/integrations";
import { listMeters, Meter } from "../lib/meters";
import { listReadings, Reading } from "../lib/readings";

interface MeterRow {
  meter: Meter;
  lastReading: Reading | null;
  integration: Integration | null; // null both when integration_id is unset AND when the id
                                    // doesn't resolve (M8-4: never assume one exists)
}

export function MetersStatusList() {
  const [rows, setRows] = useState<MeterRow[]>([]);

  useEffect(() => {
    Promise.all([listMeters(), listIntegrations()]).then(async ([meters, integrationsResult]) => {
      const integrationsById = new Map(integrationsResult.integrations.map((i) => [i.id, i]));
      const built = await Promise.all(meters.map(async (meter) => {
        const readings = await listReadings(meter.id);
        const integration = meter.integration_id
          ? integrationsById.get(meter.integration_id) ?? null
          : null;
        return { meter, lastReading: readings[0] ?? null, integration };
      }));
      setRows(built);
    });
  }, []);

  return (
    <div>
      <Link href="/readings/import">Importar leituras</Link>
      {" "}
      <Link href="/integrations">Gerenciar integrações IoT</Link>
      <table>
        <thead>
          <tr>
            <th>Número de série</th><th>Tipo</th><th>Unidade</th><th>Status</th>
            <th>Última leitura</th><th>Heartbeat da integração</th>
          </tr>
        </thead>
        <tbody>
          {rows.map(({ meter, lastReading, integration }) => (
            <tr key={meter.id}>
              <td>{meter.serial_number}</td>
              <td>{meter.meter_type}</td>
              <td>{meter.unit}</td>
              <td>{meter.status}</td>
              <td>
                {lastReading
                  ? `${lastReading.value} ${lastReading.unit} em ${lastReading.ts}`
                  : "sem leituras"}
              </td>
              <td>
                {integration ? (
                  integration.last_heartbeat_at ? (
                    <>
                      <span>{integration.health_status}</span>
                      {" — "}
                      <span>{integration.last_heartbeat_at}</span>
                    </>
                  ) : (
                    "aguardando primeira leitura"
                  )
                ) : (
                  "monitoramento manual (fatura/planilha)"
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
