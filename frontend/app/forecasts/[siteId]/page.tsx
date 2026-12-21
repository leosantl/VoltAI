// frontend/app/forecasts/[siteId]/page.tsx
import { ForecastChart } from "../../../components/ForecastChart";

export default async function ForecastsSitePage({
  params,
}: {
  params: Promise<{ siteId: string }>;
}) {
  const { siteId } = await params;
  return (
    <main>
      <h1>Previsões</h1>
      <ForecastChart siteId={siteId} metric="consumption" />
      <ForecastChart siteId={siteId} metric="cost" />
      <ForecastChart siteId={siteId} metric="demand" />
    </main>
  );
}
