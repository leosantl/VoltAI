// frontend/components/ConsumptionChart.test.tsx
import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";
import * as dashboardApi from "../lib/dashboard";
import { ConsumptionChart } from "./ConsumptionChart";

afterEach(() => vi.restoreAllMocks());

describe("ConsumptionChart", () => {
  it("shows a visible gap label for a month with has_data=false, never a zero", async () => {
    vi.spyOn(dashboardApi, "getConsumptionDashboard").mockResolvedValue({
      site_id: "s1", is_empty: false,
      current_period: [
        { period: "2026-01", consumption_kwh: "500.000", has_data: true },
        { period: "2026-02", consumption_kwh: null, has_data: false },
      ],
      previous_period: [
        { period: "2025-11", consumption_kwh: "400.000", has_data: true },
        { period: "2025-12", consumption_kwh: "450.000", has_data: true },
      ],
    });

    render(<ConsumptionChart siteId="s1" />);

    expect(await screen.findByText("500.000")).toBeInTheDocument();
    expect(screen.getByText("Sem dados (gap)")).toBeInTheDocument();
    expect(screen.queryByText("0")).not.toBeInTheDocument();
  });

  it("shows an empty-state message instead of a chart when is_empty is true", async () => {
    vi.spyOn(dashboardApi, "getConsumptionDashboard").mockResolvedValue({
      site_id: "s1", is_empty: true, current_period: [], previous_period: [],
    });

    render(<ConsumptionChart siteId="s1" />);

    expect(await screen.findByText(/nenhum medidor cadastrado/i)).toBeInTheDocument();
  });
});

describe("ConsumptionChart período anterior toggle", () => {
  it("switches the displayed table to the real previous-period values on click", async () => {
    vi.spyOn(dashboardApi, "getConsumptionDashboard").mockResolvedValue({
      site_id: "s1", is_empty: false,
      current_period: [{ period: "2026-01", consumption_kwh: "500.000", has_data: true }],
      previous_period: [{ period: "2025-01", consumption_kwh: "300.000", has_data: true }],
    });

    render(<ConsumptionChart siteId="s1" />);
    await screen.findByText("500.000");

    fireEvent.click(screen.getByText("Ver período anterior"));

    expect(await screen.findByText("300.000")).toBeInTheDocument();
    expect(screen.queryByText("500.000")).not.toBeInTheDocument();
    expect(screen.getByText("Ver período atual")).toBeInTheDocument();
  });
});
