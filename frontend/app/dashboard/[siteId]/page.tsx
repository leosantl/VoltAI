// frontend/app/dashboard/[siteId]/page.tsx
import { ConsumptionChart } from "../../../components/ConsumptionChart";
import { EquipmentConsumptionList } from "../../../components/EquipmentConsumptionList";
import { SiteKpiPanel } from "../../../components/SiteKpiPanel";

export default async function DashboardSitePage({
  params,
}: {
  params: Promise<{ siteId: string }>;
}) {
  const { siteId } = await params;
  return (
    <main>
      <h1>Dashboard de consumo</h1>
      <SiteKpiPanel siteId={siteId} />
      <ConsumptionChart siteId={siteId} />
      <EquipmentConsumptionList siteId={siteId} />
    </main>
  );
}
