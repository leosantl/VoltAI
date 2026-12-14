// frontend/app/bills/review/page.tsx
import { BillsReviewQueue } from "../../../components/BillsReviewQueue";

export default function BillsReviewPage() {
  return (
    <main>
      <h1>Fila de revisão de faturas</h1>
      <BillsReviewQueue />
    </main>
  );
}
