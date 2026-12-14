// frontend/components/EquipmentConsumptionList.test.tsx
import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";
import * as dashboardApi from "../lib/dashboard";
import { EquipmentConsumptionList } from "./EquipmentConsumptionList";

afterEach(() => vi.restoreAllMocks());

describe("EquipmentConsumptionList", () => {
  it("renders one section per equipment meter, with a gap shown visibly", async () => {
    vi.spyOn(dashboardApi, "getEquipmentConsumptionDashboard").mockResolvedValue({
      site_id: "s1", is_empty: false,
      equipment: [{
        meter_id: "m1", serial_number: "EQ-001",
        current_period: [
          { period: "2026-01", consumption_kwh: "100.000", has_data: true },
          { period: "2026-02", consumption_kwh: null, has_data: false },
        ],
        previous_period: [{ period: "2025-01", consumption_kwh: "90.000", has_data: true }],
      }],
    });

    render(<EquipmentConsumptionList siteId="s1" />);

    expect(await screen.findByText("EQ-001")).toBeInTheDocument();
    expect(screen.getByText("100.000")).toBeInTheDocument();
    expect(screen.getByText("Sem dados (gap)")).toBeInTheDocument();
  });

  it("shows an empty-state message when the site has no equipment meters", async () => {
    vi.spyOn(dashboardApi, "getEquipmentConsumptionDashboard").mockResolvedValue({
      site_id: "s1", is_empty: true, equipment: [],
    });

    render(<EquipmentConsumptionList siteId="s1" />);

    expect(await screen.findByText(/nenhum medidor de equipamento/i)).toBeInTheDocument();
  });
});
