import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import * as orgApi from "../lib/organizations";
import { OrganizationSettings } from "./OrganizationSettings";

afterEach(() => vi.restoreAllMocks());

describe("OrganizationSettings", () => {
  it("loads and saves the timezone", async () => {
    vi.spyOn(orgApi, "getMyOrganization").mockResolvedValue({
      id: "o1", name: "Demo", legal_id: null, sector: null, status: "active",
      timezone: "America/Sao_Paulo", retention_policy: {},
    });
    const patchSpy = vi.spyOn(orgApi, "patchMyOrganization").mockResolvedValue({
      id: "o1", name: "Demo", legal_id: null, sector: null, status: "active",
      timezone: "America/Recife", retention_policy: {},
    });
    render(<OrganizationSettings />);
    await waitFor(() => expect(screen.getByDisplayValue("America/Sao_Paulo")).toBeInTheDocument());
    fireEvent.change(screen.getByLabelText(/fuso horário/i), { target: { value: "America/Recife" } });
    fireEvent.click(screen.getByRole("button", { name: /salvar/i }));
    await waitFor(() => expect(patchSpy).toHaveBeenCalledWith(
      expect.objectContaining({ timezone: "America/Recife" })));
  });
});
