// frontend/components/MetersStatusList.tsx
"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { listMeters, Meter } from "../lib/meters";
import { listReadings, Reading } from "../lib/readings";

interface MeterRow {
  meter: Meter;
  lastReading: Reading | null;
}

export function MetersStatusList() {
  const [rows, setRows] = useState<MeterRow[]>([]);

  useEffect(() => {
    listMeters().then(async (meters) => {
      const built = await Promise.all(meters.map(async (meter) => {
        const readings = await listReadings(meter.id);
        return { meter, lastReading: readings[0] ?? null };
      }));
      setRows(built);
    });
  }, []);

  return (
    <div>
      <Link href="/readings/import">Importar leituras</Link>
      <table>
        <thead>
          <tr>
            <th>Número de série</th><th>Tipo</th><th>Unidade</th><th>Status</th>
            <th>Última leitura</th>
          </tr>
        </thead>
        <tbody>
          {rows.map(({ meter, lastReading }) => (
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
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
