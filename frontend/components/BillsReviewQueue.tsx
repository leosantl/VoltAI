// frontend/components/BillsReviewQueue.tsx
"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { listBills, EnergyBill } from "../lib/bills";

export function BillsReviewQueue() {
  const [bills, setBills] = useState<EnergyBill[]>([]);

  useEffect(() => {
    listBills().then((all) => setBills(all.filter((b) => b.status !== "audited")));
  }, []);

  return (
    <table>
      <thead><tr><th>Referência</th><th>Status</th><th>Ação</th></tr></thead>
      <tbody>
        {bills.map((b) => (
          <tr key={b.id}>
            <td>{b.reference_month}</td>
            <td>{b.status}</td>
            <td><Link href={`/bills/review/${b.id}`}>Revisar</Link></td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
