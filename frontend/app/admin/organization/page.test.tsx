import { describe, it, expect, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import * as orgApi from "../../../lib/organizations";
import OrganizationSettingsPage from "./page";

describe("OrganizationSettingsPage", () => {
  it("renders the heading", async () => {
    vi.spyOn(orgApi, "getMyOrganization").mockResolvedValue({
      id: "o1", name: "Demo", legal_id: null, sector: null, status: "active",
      timezone: "America/Sao_Paulo", retention_policy: {},
    });
    render(<OrganizationSettingsPage />);
    expect(screen.getByRole("heading", { name: /configurações da organização/i })).toBeInTheDocument();
  });
});
