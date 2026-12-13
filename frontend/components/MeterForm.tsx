// frontend/components/MeterForm.tsx
"use client";
import { useEffect, useState } from "react";
import { createMeter, listUtilityAccounts, Meter, UtilityAccount } from "../lib/meters";

export function MeterForm({ siteId, onCreated }: { siteId: string; onCreated: (meter: Meter) => void }) {
  const [serialNumber, setSerialNumber] = useState("");
  const [utilityAccountId, setUtilityAccountId] = useState("");
  const [meterType, setMeterType] = useState("submeter");
  const [unit, setUnit] = useState("kWh");
  const [utilityAccounts, setUtilityAccounts] = useState<UtilityAccount[]>([]);

  useEffect(() => {
    listUtilityAccounts(siteId).then(setUtilityAccounts);
  }, [siteId]);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    const meter = await createMeter({
      site_id: siteId,
      serial_number: serialNumber,
      meter_type: meterType,
      unit,
      ...(utilityAccountId ? { utility_account_id: utilityAccountId } : {}),
    });
    onCreated(meter);
  }

  return (
    <form onSubmit={handleSubmit}>
      <label htmlFor="meter-serial">Número de série</label>
      <input id="meter-serial" aria-label="Número de série" value={serialNumber}
             onChange={(e) => setSerialNumber(e.target.value)} />

      <label htmlFor="meter-type">Tipo de medidor</label>
      <select id="meter-type" aria-label="Tipo de medidor" value={meterType}
              onChange={(e) => setMeterType(e.target.value)}>
        <option value="utility_billing">Faturamento</option>
        <option value="submeter">Submedidor</option>
        <option value="equipment">Equipamento</option>
      </select>

      <label htmlFor="meter-unit">Unidade</label>
      <select id="meter-unit" aria-label="Unidade" value={unit} onChange={(e) => setUnit(e.target.value)}>
        <option value="kWh">kWh</option>
        <option value="kW">kW</option>
        <option value="m3">m³</option>
      </select>

      <label htmlFor="meter-utility-account">Conta de concessionária</label>
      <select id="meter-utility-account" aria-label="Conta de concessionária" value={utilityAccountId}
              onChange={(e) => setUtilityAccountId(e.target.value)}>
        <option value="">Nenhuma (submedidor)</option>
        {utilityAccounts.map((ua) => (
          <option key={ua.id} value={ua.id}>{ua.utility_provider_name} — {ua.account_number}</option>
        ))}
      </select>

      <button type="submit">Salvar medidor</button>
    </form>
  );
}
