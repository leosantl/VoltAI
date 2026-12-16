// frontend/components/MetersStatusList.test.tsx
import { describe, it, expect, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import * as metersApi from "../lib/meters";
import * as readingsApi from "../lib/readings";
import * as integrationsApi from "../lib/integrations";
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
    vi.spyOn(integrationsApi, "listIntegrations").mockResolvedValue({ is_empty: true, integrations: [] });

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
    vi.spyOn(integrationsApi, "listIntegrations").mockResolvedValue({ is_empty: true, integrations: [] });

    render(<MetersStatusList />);

    await waitFor(() => expect(screen.getByText("SN-2")).toBeInTheDocument());
    expect(screen.getByText("sem leituras")).toBeInTheDocument();
  });

  it("shows 'monitoramento manual' for a meter with no integration_id (M8-4's default path)", async () => {
    vi.spyOn(metersApi, "listMeters").mockResolvedValue([
      { id: "m3", organization_id: "o1", site_id: "s1", utility_account_id: null,
        integration_id: null, serial_number: "SN-3", meter_type: "submeter", unit: "kWh",
        status: "active" },
    ]);
    vi.spyOn(readingsApi, "listReadings").mockResolvedValue([]);
    const listIntegrationsSpy = vi.spyOn(integrationsApi, "listIntegrations")
      .mockResolvedValue({ is_empty: true, integrations: [] });

    render(<MetersStatusList />);

    await waitFor(() => expect(screen.getByText("SN-3")).toBeInTheDocument());
    expect(screen.getByText(/monitoramento manual/i)).toBeInTheDocument();
    expect(listIntegrationsSpy).toHaveBeenCalled();
  });

  it("shows the mapped integration's heartbeat and health for a meter with an integration_id", async () => {
    vi.spyOn(metersApi, "listMeters").mockResolvedValue([
      { id: "m4", organization_id: "o1", site_id: "s1", utility_account_id: null,
        integration_id: "i1", serial_number: "SN-4", meter_type: "submeter", unit: "kWh",
        status: "active" },
    ]);
    vi.spyOn(readingsApi, "listReadings").mockResolvedValue([]);
    vi.spyOn(integrationsApi, "listIntegrations").mockResolvedValue({
      is_empty: false,
      integrations: [{
        id: "i1", organization_id: "o1", type: "modbus_tcp", name: "Gateway A", config: {},
        credential_ref: null, status: "active", last_heartbeat_at: "2026-12-15T10:00:00Z",
        health_status: "healthy",
      }],
    });

    render(<MetersStatusList />);

    await waitFor(() => expect(screen.getByText("SN-4")).toBeInTheDocument());
    expect(screen.getByText("healthy")).toBeInTheDocument();
    expect(screen.getByText(/2026-12-15T10:00:00Z/)).toBeInTheDocument();
  });

  it("shows 'aguardando primeira leitura' for a mapped integration that has never heartbeated", async () => {
    vi.spyOn(metersApi, "listMeters").mockResolvedValue([
      { id: "m5", organization_id: "o1", site_id: "s1", utility_account_id: null,
        integration_id: "i2", serial_number: "SN-5", meter_type: "submeter", unit: "kWh",
        status: "active" },
    ]);
    vi.spyOn(readingsApi, "listReadings").mockResolvedValue([]);
    vi.spyOn(integrationsApi, "listIntegrations").mockResolvedValue({
      is_empty: false,
      integrations: [{
        id: "i2", organization_id: "o1", type: "mqtt", name: "Broker Novo", config: {},
        credential_ref: null, status: "active", last_heartbeat_at: null, health_status: "down",
      }],
    });

    render(<MetersStatusList />);

    await waitFor(() => expect(screen.getByText("SN-5")).toBeInTheDocument());
    expect(screen.getByText(/aguardando primeira leitura/i)).toBeInTheDocument();
  });
});
