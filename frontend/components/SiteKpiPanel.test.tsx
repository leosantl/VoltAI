// frontend/components/SiteKpiPanel.test.tsx
import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen } from "@testing-library/react";
import * as dashboardApi from "../lib/dashboard";
import { SiteKpiPanel } from "./SiteKpiPanel";

afterEach(() => vi.restoreAllMocks());

describe("SiteKpiPanel", () => {
  it("renders the three M1-5 indicators when available", async () => {
    vi.spyOn(dashboardApi, "getSiteKpis").mockResolvedValue({
      site_id: "s1", is_empty: false, total_consumption_kwh: "1000.000",
      total_cost_amount: "1500.00", kwh_per_m2: "5.00", kwh_per_occupant: "25.00",
      cost_per_kwh: "1.5000",
    });

    render(<SiteKpiPanel siteId="s1" />);

    expect(await screen.findByText("5.00")).toBeInTheDocument();
    expect(screen.getByText("25.00")).toBeInTheDocument();
    expect(screen.getByText("1.5000")).toBeInTheDocument();
  });

  it("shows 'Não disponível' instead of a blank or a zero when kwh_per_occupant is null", async () => {
    vi.spyOn(dashboardApi, "getSiteKpis").mockResolvedValue({
      site_id: "s1", is_empty: false, total_consumption_kwh: "1000.000",
      total_cost_amount: "1500.00", kwh_per_m2: "5.00", kwh_per_occupant: null,
      cost_per_kwh: "1.5000",
    });

    render(<SiteKpiPanel siteId="s1" />);

    await screen.findByText("5.00");
    expect(screen.getByText("Não disponível")).toBeInTheDocument();
  });
});
