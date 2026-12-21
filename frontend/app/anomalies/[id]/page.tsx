// frontend/app/anomalies/[id]/page.tsx
import { AnomalyDetail } from "../../../components/AnomalyDetail";

export default async function AnomalyDetailPage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = await params;
  return (
    <main>
      <h1>Detalhamento da anomalia</h1>
      <AnomalyDetail anomalyId={id} />
    </main>
  );
}
