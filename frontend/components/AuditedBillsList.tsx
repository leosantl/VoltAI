// frontend/components/AuditedBillsList.tsx
"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { listBills, EnergyBill } from "../lib/bills";

export function AuditedBillsList() {
  const [bills, setBills] = useState<EnergyBill[]>([]);

  useEffect(() => {
    listBills("audited").then(setBills);
  }, []);

  return (
    <table>
      <thead><tr><th>Referência</th><th>Valor total</th><th>Ação</th></tr></thead>
      <tbody>
        {bills.map((b) => (
          <tr key={b.id}>
            <td>{b.reference_month}</td>
            <td>{b.total_amount}</td>
            <td><Link href={`/bills/${b.id}/audit`}>Ver auditoria</Link></td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
