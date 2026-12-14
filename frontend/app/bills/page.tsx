// frontend/app/bills/page.tsx
import { AuditedBillsList } from "../../components/AuditedBillsList";

export default function BillsPage() {
  return (
    <main>
      <h1>Faturas auditadas</h1>
      <AuditedBillsList />
    </main>
  );
}
