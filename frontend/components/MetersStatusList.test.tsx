// frontend/components/MetersStatusList.test.tsx
import { describe, it, expect, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import * as metersApi from "../lib/meters";
import * as readingsApi from "../lib/readings";
import { MetersStatusList } from "./MetersStatusList";

describe("MetersStatusList", () => {
  it("shows each meter's last known reading, never a live heartbeat", async () => {
    vi.spyOn(metersApi, "listMeters").mockResolvedValue([
      { id: "m1", organization_id: "o1", site_id: "s1", utility_account_id: null,
        integration_id: null, serial_number: "SN-1", meter_type: "submeter", unit: "kWh",
        status: "active" },
    ]);
    vi.spyOn(readingsApi, "listReadings").mockResolvedValue([
      { id: "r1", ts: "2026-01-02T00:00:00", value: "42.000", unit: "kWh", quality: "good" },
    ]);

    render(<MetersStatusList />);

    await waitFor(() => expect(screen.getByText("SN-1")).toBeInTheDocument());
    expect(screen.getByText(/42.000/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Importar leituras" })).toHaveAttribute(
      "href", "/readings/import"
    );
  });

  it("shows a placeholder when a meter has no readings yet", async () => {
    vi.spyOn(metersApi, "listMeters").mockResolvedValue([
      { id: "m2", organization_id: "o1", site_id: "s1", utility_account_id: null,
        integration_id: null, serial_number: "SN-2", meter_type: "submeter", unit: "kWh",
        status: "active" },
    ]);
    vi.spyOn(readingsApi, "listReadings").mockResolvedValue([]);

    render(<MetersStatusList />);

    await waitFor(() => expect(screen.getByText("SN-2")).toBeInTheDocument());
    expect(screen.getByText("sem leituras")).toBeInTheDocument();
  });
});
