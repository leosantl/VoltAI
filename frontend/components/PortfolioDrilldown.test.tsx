// frontend/components/PortfolioDrilldown.test.tsx
import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen } from "@testing-library/react";
import * as dashboardApi from "../lib/dashboard";
import { PortfolioDrilldown } from "./PortfolioDrilldown";

afterEach(() => vi.restoreAllMocks());

describe("PortfolioDrilldown", () => {
  it("renders each region with its sites, linking each site to its dashboard page", async () => {
    vi.spyOn(dashboardApi, "getPortfolio").mockResolvedValue({
      is_empty: false,
      regions: [{
        id: "r1", name: "Sudeste",
        sites: [{ id: "s1", name: "Loja Centro", type: "retail",
                  total_consumption_kwh: "1000.000", total_cost_amount: "1500.00" }],
      }],
    });

    render(<PortfolioDrilldown />);

    expect(await screen.findByText("Sudeste")).toBeInTheDocument();
    const link = screen.getByText("Loja Centro").closest("a");
    expect(link).toHaveAttribute("href", "/dashboard/s1");
  });

  it("shows an empty-state message when the organization has no sites yet", async () => {
    vi.spyOn(dashboardApi, "getPortfolio").mockResolvedValue({ is_empty: true, regions: [] });

    render(<PortfolioDrilldown />);

    expect(await screen.findByText(/nenhuma unidade cadastrada/i)).toBeInTheDocument();
  });
});
