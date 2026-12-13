// frontend/components/MeterForm.test.tsx
import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import * as metersApi from "../lib/meters";
import { MeterForm } from "./MeterForm";

afterEach(() => vi.restoreAllMocks());

describe("MeterForm", () => {
  it("submits site_id (pre-filled) and serial_number to createMeter", async () => {
    vi.spyOn(metersApi, "listUtilityAccounts").mockResolvedValue([]);
    const createSpy = vi.spyOn(metersApi, "createMeter").mockResolvedValue({
      id: "m1", organization_id: "o1", site_id: "s1", utility_account_id: null,
      integration_id: null, serial_number: "SN-1", meter_type: "submeter", unit: "kWh",
      status: "active",
    });
    const onCreated = vi.fn();

    render(<MeterForm siteId="s1" onCreated={onCreated} />);
    fireEvent.change(screen.getByLabelText("Número de série"), { target: { value: "SN-1" } });
    fireEvent.click(screen.getByRole("button", { name: "Salvar medidor" }));

    await waitFor(() => expect(createSpy).toHaveBeenCalledWith(
      expect.objectContaining({ site_id: "s1", serial_number: "SN-1" })
    ));
    expect(onCreated).toHaveBeenCalledWith(expect.objectContaining({ id: "m1" }));
  });
});
