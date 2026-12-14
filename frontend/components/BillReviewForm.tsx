// frontend/components/BillReviewForm.tsx
"use client";
import { useEffect, useState } from "react";
import { confirmBill, getBill, updateBill, EnergyBill } from "../lib/bills";

export function BillReviewForm({ billId }: { billId: string }) {
  const [bill, setBill] = useState<EnergyBill | null>(null);
  const [totalAmount, setTotalAmount] = useState("");
  const [confirmError, setConfirmError] = useState<string | null>(null);

  useEffect(() => {
    getBill(billId).then((b) => {
      setBill(b);
      setTotalAmount(b.total_amount);
    });
  }, [billId]);

  async function handleSaveCorrection() {
    const updated = await updateBill(billId, { total_amount: totalAmount });
    setBill(updated);
  }

  async function handleConfirm() {
    setConfirmError(null);
    try {
      const updated = await confirmBill(billId);
      setBill(updated);
    } catch (err) {
      setConfirmError((err as Error).message);
    }
  }

  if (!bill) return <p>Carregando...</p>;

  return (
    <div>
      <h2>Revisão da fatura — {bill.reference_month}</h2>
      <dl>
        <dt>Valor total</dt>
        <dd>
          <input aria-label="Valor total" value={totalAmount}
                 onChange={(e) => setTotalAmount(e.target.value)} />
          <span>confiança: {bill.field_confidence.total_amount ?? "—"}</span>
        </dd>
        <dt>Tarifa vigente registrada</dt>
        <dd>
          <span>{bill.tariff_id ?? "nenhuma"}</span>
          <span> confiança: {bill.field_confidence.tariff_id ?? "—"}</span>
        </dd>
        <dt>Consumo total</dt>
        <dd>{bill.total_consumption} {bill.unit}</dd>
        <dt>Status</dt>
        <dd>{bill.status}</dd>
      </dl>
      <button type="button" onClick={handleSaveCorrection}>Salvar correção</button>
      <button type="button" onClick={handleConfirm}>Confirmar fatura</button>
      {confirmError && <p role="alert">{confirmError}</p>}
    </div>
  );
}
