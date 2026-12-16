// frontend/app/integrations/page.test.tsx
import { describe, it, expect, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import * as integrationsApi from "../../lib/integrations";
import IntegrationsPage from "./page";

describe("IntegrationsPage", () => {
  it("renders the cadastro form and the list together (tela 23)", async () => {
    vi.spyOn(integrationsApi, "listIntegrations").mockResolvedValue({
      is_empty: true, integrations: [],
    });
    render(<IntegrationsPage />);

    expect(screen.getByRole("button", { name: "Cadastrar integração" })).toBeInTheDocument();
    await waitFor(() => expect(screen.getByText(/nenhuma integração/i)).toBeInTheDocument());
  });

  it("a newly created integration appears in the list without a manual page reload", async () => {
    vi.spyOn(integrationsApi, "listIntegrations")
      .mockResolvedValueOnce({ is_empty: true, integrations: [] })
      .mockResolvedValueOnce({
        is_empty: false,
        integrations: [{
          id: "i1", organization_id: "o1", type: "mqtt", name: "Broker Novo", config: {},
          credential_ref: null, status: "inactive", last_heartbeat_at: null, health_status: "down",
        }],
      });
    vi.spyOn(integrationsApi, "createIntegration").mockResolvedValue({
      id: "i1", organization_id: "o1", type: "mqtt", name: "Broker Novo", config: {},
      credential_ref: null, status: "inactive", last_heartbeat_at: null, health_status: "down",
    });
    render(<IntegrationsPage />);
    await waitFor(() => expect(screen.getByText(/nenhuma integração/i)).toBeInTheDocument());

    const { fireEvent } = await import("@testing-library/react");
    fireEvent.change(screen.getByLabelText("Nome"), { target: { value: "Broker Novo" } });
    fireEvent.click(screen.getByRole("button", { name: "Cadastrar integração" }));

    await waitFor(() => expect(screen.getByText("Broker Novo")).toBeInTheDocument());
  });
});
