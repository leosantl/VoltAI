// frontend/app/action-plans/[id]/measurement/page.tsx
import { MeasurementVerification } from "../../../../components/MeasurementVerification";

export default async function MeasurementPage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = await params;
  return (
    <main>
      <h1>Medição e verificação</h1>
      <MeasurementVerification actionPlanId={id} />
    </main>
  );
}
