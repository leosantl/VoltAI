// frontend/app/forecasts/[siteId]/page.tsx
import { ForecastChart } from "../../../components/ForecastChart";

export default function ForecastsSitePage({ params }: { params: { siteId: string } }) {
  return (
    <main>
      <h1>Previsões</h1>
      <ForecastChart siteId={params.siteId} metric="consumption" />
      <ForecastChart siteId={params.siteId} metric="cost" />
      <ForecastChart siteId={params.siteId} metric="demand" />
    </main>
  );
}
