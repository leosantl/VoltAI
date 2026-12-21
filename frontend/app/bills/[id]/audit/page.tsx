import { BillAuditDetail } from "../../../../components/BillAuditDetail";

export default async function BillAuditPage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = await params;
  return (
    <main>
      <BillAuditDetail billId={id} />
    </main>
  );
}
