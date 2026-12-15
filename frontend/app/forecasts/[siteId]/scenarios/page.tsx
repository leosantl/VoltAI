// frontend/app/forecasts/[siteId]/scenarios/page.tsx
import { ScenarioSimulator } from "../../../../components/ScenarioSimulator";

export default function ForecastScenariosPage({ params }: { params: { siteId: string } }) {
  return (
    <main>
      <h1>Simulação de cenários</h1>
      <ScenarioSimulator siteId={params.siteId} />
    </main>
  );
}
