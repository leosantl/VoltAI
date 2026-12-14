// frontend/app/bills/review/[id]/page.tsx
import { BillReviewForm } from "../../../../components/BillReviewForm";

export default function BillReviewDetailPage({ params }: { params: { id: string } }) {
  return (
    <main>
      <BillReviewForm billId={params.id} />
    </main>
  );
}
