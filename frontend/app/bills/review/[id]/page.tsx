// frontend/app/bills/review/[id]/page.tsx
import { BillReviewForm } from "../../../../components/BillReviewForm";

export default async function BillReviewDetailPage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = await params;
  return (
    <main>
      <BillReviewForm billId={id} />
    </main>
  );
}
