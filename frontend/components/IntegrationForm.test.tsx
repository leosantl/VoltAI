// frontend/components/IntegrationForm.test.tsx
import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import * as integrationsApi from "../lib/integrations";
import { IntegrationForm } from "./IntegrationForm";

afterEach(() => vi.restoreAllMocks());

describe("IntegrationForm", () => {
  it("only offers modbus_tcp and mqtt as type options (ADR-0020's V1 scope boundary)", () => {
    render(<IntegrationForm onCreated={() => {}} />);
    const select = screen.getByLabelText("Tipo de integração") as HTMLSelectElement;
    const values = Array.from(select.options).map((o) => o.value);
    expect(values).toEqual(["modbus_tcp", "mqtt"]);
  });

  it("creates an integration and calls onCreated, always starting inactive/down per the API", async () => {
    const created = {
      id: "i1", organization_id: "o1", type: "modbus_tcp", name: "Gateway Subestação A",
      config: {}, credential_ref: "vault://gw-a", status: "inactive", last_heartbeat_at: null,
      health_status: "down",
    };
    const spy = vi.spyOn(integrationsApi, "createIntegration").mockResolvedValue(created);
    const onCreated = vi.fn();
    render(<IntegrationForm onCreated={onCreated} />);

    fireEvent.change(screen.getByLabelText("Nome"), { target: { value: "Gateway Subestação A" } });
    fireEvent.change(screen.getByLabelText("Referência de credencial"), {
      target: { value: "vault://gw-a" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Cadastrar integração" }));

    await waitFor(() => expect(spy).toHaveBeenCalledWith({
      type: "modbus_tcp", name: "Gateway Subestação A", credential_ref: "vault://gw-a",
    }));
    await waitFor(() => expect(onCreated).toHaveBeenCalledWith(created));
  });

  it("shows the specific backend error, never a generic one, when creation fails", async () => {
    vi.spyOn(integrationsApi, "createIntegration").mockRejectedValue(
      new Error("API request to /integrations failed with 422: unsupported integration type"));
    render(<IntegrationForm onCreated={() => {}} />);

    fireEvent.change(screen.getByLabelText("Nome"), { target: { value: "X" } });
    fireEvent.click(screen.getByRole("button", { name: "Cadastrar integração" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(/unsupported integration type/i);
  });
});
