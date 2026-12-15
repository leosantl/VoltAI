// frontend/app/anomalies/[id]/page.tsx
import { AnomalyDetail } from "../../../components/AnomalyDetail";

export default function AnomalyDetailPage({ params }: { params: { id: string } }) {
  return (
    <main>
      <h1>Detalhamento da anomalia</h1>
      <AnomalyDetail anomalyId={params.id} />
    </main>
  );
}
