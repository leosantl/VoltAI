// frontend/app/action-plans/[id]/measurement/page.tsx
import { MeasurementVerification } from "../../../../components/MeasurementVerification";

export default function MeasurementPage({ params }: { params: { id: string } }) {
  return (
    <main>
      <h1>Medição e verificação</h1>
      <MeasurementVerification actionPlanId={params.id} />
    </main>
  );
}
