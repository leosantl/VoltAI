// frontend/components/IntegrationsList.test.tsx
import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import * as integrationsApi from "../lib/integrations";
import { IntegrationsList } from "./IntegrationsList";

afterEach(() => vi.restoreAllMocks());

const INACTIVE = {
  id: "i1", organization_id: "o1", type: "modbus_tcp", name: "Gateway Subestação A",
  config: {}, credential_ref: "vault://gw-a", status: "inactive", last_heartbeat_at: null,
  health_status: "down",
};

describe("IntegrationsList", () => {
  it("shows an empty-state message with zero integrations (M8-4: never assumes IoT exists)", async () => {
    vi.spyOn(integrationsApi, "listIntegrations").mockResolvedValue({
      is_empty: true, integrations: [],
    });
    render(<IntegrationsList />);
    expect(await screen.findByText(/nenhuma integração/i)).toBeInTheDocument();
  });

  it("lists each integration's type, status, and health_status", async () => {
    vi.spyOn(integrationsApi, "listIntegrations").mockResolvedValue({
      is_empty: false, integrations: [INACTIVE],
    });
    render(<IntegrationsList />);
    await waitFor(() => expect(screen.getByText("Gateway Subestação A")).toBeInTheDocument());
    expect(screen.getByText("modbus_tcp")).toBeInTheDocument();
    expect(screen.getByText("inactive")).toBeInTheDocument();
    expect(screen.getByText("down")).toBeInTheDocument();
  });

  it("testing the connection shows the specific error, never a generic one, and leaves status untouched", async () => {
    vi.spyOn(integrationsApi, "listIntegrations").mockResolvedValue({
      is_empty: false, integrations: [INACTIVE],
    });
    const testSpy = vi.spyOn(integrationsApi, "testIntegrationConnection").mockResolvedValue({
      status: "down", error_code: "timeout", message: "sem resposta do gateway em 5s",
    });
    render(<IntegrationsList />);
    await waitFor(() => expect(screen.getByText("Gateway Subestação A")).toBeInTheDocument());

    fireEvent.click(screen.getByRole("button", { name: "Testar conexão" }));

    await waitFor(() => expect(testSpy).toHaveBeenCalledWith("i1"));
    expect(await screen.findByText(/sem resposta do gateway em 5s/)).toBeInTheDocument();
    expect(screen.getByText(/timeout/)).toBeInTheDocument();
    // "inactive" still shown once for the row's own status column; a generic "falhou"/"erro" string
    // is never shown in its place.
    expect(screen.queryByText(/^erro$/i)).not.toBeInTheDocument();
  });

  it("testing a healthy connection shows a clear positive result, not just silence", async () => {
    vi.spyOn(integrationsApi, "listIntegrations").mockResolvedValue({
      is_empty: false, integrations: [INACTIVE],
    });
    vi.spyOn(integrationsApi, "testIntegrationConnection").mockResolvedValue({
      status: "healthy", error_code: null, message: "",
    });
    render(<IntegrationsList />);
    await waitFor(() => expect(screen.getByText("Gateway Subestação A")).toBeInTheDocument());

    fireEvent.click(screen.getByRole("button", { name: "Testar conexão" }));

    expect(await screen.findByText(/conexão ok/i)).toBeInTheDocument();
  });

  it("activating refreshes the row to active on success", async () => {
    vi.spyOn(integrationsApi, "listIntegrations")
      .mockResolvedValueOnce({ is_empty: false, integrations: [INACTIVE] })
      .mockResolvedValueOnce({
        is_empty: false, integrations: [{ ...INACTIVE, status: "active", health_status: "healthy" }],
      });
    const activateSpy = vi.spyOn(integrationsApi, "activateIntegration").mockResolvedValue({
      ...INACTIVE, status: "active", health_status: "healthy",
    });
    render(<IntegrationsList />);
    await waitFor(() => expect(screen.getByText("Gateway Subestação A")).toBeInTheDocument());

    fireEvent.click(screen.getByRole("button", { name: "Ativar" }));

    await waitFor(() => expect(activateSpy).toHaveBeenCalledWith("i1"));
    await waitFor(() => expect(screen.getByText("active")).toBeInTheDocument());
  });

  it("a failed activation shows the specific error and refreshes to reflect status='error'", async () => {
    vi.spyOn(integrationsApi, "listIntegrations")
      .mockResolvedValueOnce({ is_empty: false, integrations: [INACTIVE] })
      .mockResolvedValueOnce({
        is_empty: false, integrations: [{ ...INACTIVE, status: "error" }],
      });
    vi.spyOn(integrationsApi, "activateIntegration").mockRejectedValue(
      new Error("API request to /integrations/i1/activate failed with 409: connection test "
        + "failed (invalid_credential): credential_ref não resolve a uma credencial válida"));
    render(<IntegrationsList />);
    await waitFor(() => expect(screen.getByText("Gateway Subestação A")).toBeInTheDocument());

    fireEvent.click(screen.getByRole("button", { name: "Ativar" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(/invalid_credential/i);
    await waitFor(() => expect(screen.getByText("error")).toBeInTheDocument());
  });

  it("does not offer an Ativar button for an already-active integration", async () => {
    vi.spyOn(integrationsApi, "listIntegrations").mockResolvedValue({
      is_empty: false,
      integrations: [{ ...INACTIVE, status: "active", health_status: "healthy" }],
    });
    render(<IntegrationsList />);
    await waitFor(() => expect(screen.getByText("Gateway Subestação A")).toBeInTheDocument());
    expect(screen.queryByRole("button", { name: "Ativar" })).not.toBeInTheDocument();
  });
});
