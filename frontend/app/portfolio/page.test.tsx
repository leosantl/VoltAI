// frontend/app/portfolio/page.test.tsx
import { describe, it, expect, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import * as dashboardApi from "../../lib/dashboard";
import * as benchmarkingApi from "../../lib/benchmarking";
import PortfolioPage from "./page";

describe("PortfolioPage", () => {
  it("renders the PortfolioDrilldown (tela 4)", async () => {
    vi.spyOn(dashboardApi, "getPortfolio").mockResolvedValue({ is_empty: true, regions: [] });
    vi.spyOn(benchmarkingApi, "getBenchmarking").mockResolvedValue({ groups: [], excluded: [] });
    render(<PortfolioPage />);
    expect(await screen.findByText(/nenhuma unidade cadastrada/i)).toBeInTheDocument();
  });

  it("also renders the benchmarking panel (M7-3 has no dedicated tela -- Assumption 2)", async () => {
    vi.spyOn(dashboardApi, "getPortfolio").mockResolvedValue({ is_empty: true, regions: [] });
    vi.spyOn(benchmarkingApi, "getBenchmarking").mockResolvedValue({ groups: [], excluded: [] });
    render(<PortfolioPage />);
    expect(await screen.findByText(/benchmarking interno/i)).toBeInTheDocument();
  });
});
