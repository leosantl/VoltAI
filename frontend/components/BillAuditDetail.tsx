// frontend/components/BillAuditDetail.tsx
"use client";
import { useEffect, useState } from "react";
import { getBill, getBillAuditHistory, getBillComparison, AuditHistoryEntry, BillComparison,
         EnergyBill } from "../lib/bills";

export function BillAuditDetail({ billId }: { billId: string }) {
  const [bill, setBill] = useState<EnergyBill | null>(null);
  const [comparison, setComparison] = useState<BillComparison | null>(null);
  const [history, setHistory] = useState<AuditHistoryEntry[]>([]);

  useEffect(() => {
    getBill(billId).then(setBill);
    getBillComparison(billId).then(setComparison);
    getBillAuditHistory(billId).then(setHistory);
  }, [billId]);

  if (!bill) return <p>Carregando...</p>;

  return (
    <div>
      <h2>Auditoria da fatura — {bill.reference_month}</h2>
      <p>Status: {bill.status}</p>

      <h3>Inconsistências</h3>
      {comparison && comparison.inconsistencies.length === 0 && (
        <p>Nenhuma inconsistência encontrada.</p>
      )}
      <ul>
        {comparison?.inconsistencies.map((inc, idx) => (
          <li key={idx}><strong>{inc.rule}</strong>: {inc.message}</li>
        ))}
      </ul>

      <h3>Faturas anteriores</h3>
      <ul>
        {comparison?.previous_bills.map((p) => (
          <li key={p.id}>{p.reference_month}: {p.total_amount} ({p.total_consumption} {bill.unit})</li>
        ))}
      </ul>

      <h3>Histórico de auditoria</h3>
      <ul>
        {history.map((h) => (
          <li key={h.id}>{h.action} em {h.created_at}</li>
        ))}
      </ul>
    </div>
  );
}
