// frontend/components/ExecutiveDashboard.test.tsx
import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen } from "@testing-library/react";
import * as dashboardApi from "../lib/dashboard";
import { ExecutiveDashboard } from "./ExecutiveDashboard";

afterEach(() => vi.restoreAllMocks());

describe("ExecutiveDashboard", () => {
  it("renders the cost ranking and the organization-wide financial totals", async () => {
    vi.spyOn(dashboardApi, "getExecutiveDashboard").mockResolvedValue({
      is_empty: false,
      ranking: [
        { rank: 1, site_id: "s2", site_name: "Loja Grande", total_cost_amount: "3000.00",
          total_consumption_kwh: "1800.000", cost_per_kwh: "1.6667" },
        { rank: 2, site_id: "s1", site_name: "Loja Pequena", total_cost_amount: "900.00",
          total_consumption_kwh: "500.000", cost_per_kwh: "1.8000" },
      ],
      total_cost_amount: "3900.00", total_consumption_kwh: "2300.000",
    });

    render(<ExecutiveDashboard />);

    const rows = await screen.findAllByRole("row");
    expect(rows[1]).toHaveTextContent("1");
    expect(rows[1]).toHaveTextContent("Loja Grande");
    expect(screen.getByText("3900.00")).toBeInTheDocument();
  });

  it("shows an empty-state message when there is no audited data yet", async () => {
    vi.spyOn(dashboardApi, "getExecutiveDashboard").mockResolvedValue({
      is_empty: true, ranking: [], total_cost_amount: null, total_consumption_kwh: null,
    });

    render(<ExecutiveDashboard />);

    expect(await screen.findByText(/nenhum dado de fatura auditada/i)).toBeInTheDocument();
  });
});
