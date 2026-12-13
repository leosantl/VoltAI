// frontend/components/SiteDetail.test.tsx
import { describe, it, expect, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import * as sitesApi from "../lib/sites";
import * as metersApiModule from "../lib/meters";
import { SiteDetail } from "./SiteDetail";

describe("SiteDetail", () => {
  it("shows the site's fields and a link to create a meter pre-filled with this site", async () => {
    vi.spyOn(sitesApi, "getSite").mockResolvedValue({
      id: "s1", organization_id: "o1", region_id: null, name: "Loja Centro", type: "retail",
      address: null, area_m2: "100", authorized_demand_kw: null, status: "active",
    });
    vi.spyOn(metersApiModule, "listUtilityAccounts").mockResolvedValue([]);
    vi.spyOn(metersApiModule, "listMeters").mockResolvedValue([]);

    render(<SiteDetail siteId="s1" />);

    await waitFor(() => expect(screen.getByText("Loja Centro")).toBeInTheDocument());
    expect(screen.getByRole("link", { name: "Novo medidor" })).toHaveAttribute(
      "href", "/meters/new?site_id=s1"
    );
  });

  it("creates a utility account inline via the quick-create widget", async () => {
    const { fireEvent, waitFor } = await import("@testing-library/react");
    const metersApi = await import("../lib/meters");
    vi.spyOn(sitesApi, "getSite").mockResolvedValue({
      id: "s1", organization_id: "o1", region_id: null, name: "Loja Centro", type: "retail",
      address: null, area_m2: "100", authorized_demand_kw: null, status: "active",
    });
    vi.spyOn(metersApi, "listUtilityAccounts").mockResolvedValue([]);
    vi.spyOn(metersApi, "listMeters").mockResolvedValue([]);
    const createSpy = vi.spyOn(metersApi, "createUtilityAccount").mockResolvedValue({
      id: "ua1", organization_id: "o1", site_id: "s1", utility_provider_name: "Light",
      account_number: "1", commodity: "electricity", status: "active",
    });

    render(<SiteDetail siteId="s1" />);
    await waitFor(() => expect(screen.getByText("Loja Centro")).toBeInTheDocument());

    fireEvent.change(screen.getByLabelText("Concessionária"), { target: { value: "Light" } });
    fireEvent.change(screen.getByLabelText("Número da conta"), { target: { value: "1" } });
    fireEvent.click(screen.getByRole("button", { name: "Nova conta de concessionária" }));

    await waitFor(() => expect(createSpy).toHaveBeenCalledWith(
      expect.objectContaining({ site_id: "s1", utility_provider_name: "Light", account_number: "1" })
    ));
  });

  it("lists the site's meters", async () => {
    const { waitFor } = await import("@testing-library/react");
    const metersApi = await import("../lib/meters");
    vi.spyOn(sitesApi, "getSite").mockResolvedValue({
      id: "s1", organization_id: "o1", region_id: null, name: "Loja Centro", type: "retail",
      address: null, area_m2: "100", authorized_demand_kw: null, status: "active",
    });
    vi.spyOn(metersApi, "listUtilityAccounts").mockResolvedValue([]);
    vi.spyOn(metersApi, "listMeters").mockResolvedValue([
      { id: "m1", organization_id: "o1", site_id: "s1", utility_account_id: null,
        integration_id: null, serial_number: "SN-42", meter_type: "submeter", unit: "kWh",
        status: "active" },
    ]);

    render(<SiteDetail siteId="s1" />);
    await waitFor(() => expect(screen.getByText("SN-42")).toBeInTheDocument());
  });
});
