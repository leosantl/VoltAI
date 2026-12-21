// frontend/app/dashboard/[siteId]/page.test.tsx
import { describe, it, expect, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import * as dashboardApi from "../../../lib/dashboard";
import DashboardSitePage from "./page";

describe("DashboardSitePage", () => {
  it("renders the consumption chart, equipment list and KPI panel for the given site (tela 12)", async () => {
    vi.spyOn(dashboardApi, "getConsumptionDashboard").mockResolvedValue({
      site_id: "s1", is_empty: true, current_period: [], previous_period: [],
    });
    vi.spyOn(dashboardApi, "getEquipmentConsumptionDashboard").mockResolvedValue({
      site_id: "s1", is_empty: true, equipment: [],
    });
    vi.spyOn(dashboardApi, "getSiteKpis").mockResolvedValue({
      site_id: "s1", is_empty: true, total_consumption_kwh: null, total_cost_amount: null,
      kwh_per_m2: null, kwh_per_occupant: null, cost_per_kwh: null,
    });

    render(await DashboardSitePage({ params: Promise.resolve({ siteId: "s1" }) }));

    expect(await screen.findByText("Nenhum medidor cadastrado para este site ainda.")).toBeInTheDocument();
    expect(screen.getByText(/nenhum medidor de equipamento/i)).toBeInTheDocument();
    expect(screen.getByText("Nenhum indicador disponível para este site ainda.")).toBeInTheDocument();
  });
});
