// frontend/app/forecasts/[siteId]/scenarios/page.tsx
import { ScenarioSimulator } from "../../../../components/ScenarioSimulator";

export default async function ForecastScenariosPage({
  params,
}: {
  params: Promise<{ siteId: string }>;
}) {
  const { siteId } = await params;
  return (
    <main>
      <h1>Simulação de cenários</h1>
      <ScenarioSimulator siteId={siteId} />
    </main>
  );
}
