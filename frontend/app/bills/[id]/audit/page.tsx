import { BillAuditDetail } from "../../../../components/BillAuditDetail";

export default function BillAuditPage({ params }: { params: { id: string } }) {
  return (
    <main>
      <BillAuditDetail billId={params.id} />
    </main>
  );
}
