// frontend/app/dashboard/[siteId]/page.tsx
import { ConsumptionChart } from "../../../components/ConsumptionChart";
import { EquipmentConsumptionList } from "../../../components/EquipmentConsumptionList";
import { SiteKpiPanel } from "../../../components/SiteKpiPanel";

export default function DashboardSitePage({ params }: { params: { siteId: string } }) {
  return (
    <main>
      <h1>Dashboard de consumo</h1>
      <SiteKpiPanel siteId={params.siteId} />
      <ConsumptionChart siteId={params.siteId} />
      <EquipmentConsumptionList siteId={params.siteId} />
    </main>
  );
}
