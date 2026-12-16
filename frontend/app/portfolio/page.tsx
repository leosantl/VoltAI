// frontend/app/portfolio/page.tsx
import { BenchmarkingPanel } from "../../components/BenchmarkingPanel";
import { PortfolioDrilldown } from "../../components/PortfolioDrilldown";

export default function PortfolioPage() {
  return (
    <main>
      <h1>Portfólio de unidades</h1>
      <PortfolioDrilldown />
      <BenchmarkingPanel />
    </main>
  );
}
