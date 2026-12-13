// frontend/components/SiteDetail.test.tsx
import { describe, it, expect, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import * as sitesApi from "../lib/sites";
import { SiteDetail } from "./SiteDetail";

describe("SiteDetail", () => {
  it("shows the site's fields and a link to create a meter pre-filled with this site", async () => {
    vi.spyOn(sitesApi, "getSite").mockResolvedValue({
      id: "s1", organization_id: "o1", region_id: null, name: "Loja Centro", type: "retail",
      address: null, area_m2: "100", authorized_demand_kw: null, status: "active",
    });

    render(<SiteDetail siteId="s1" />);

    await waitFor(() => expect(screen.getByText("Loja Centro")).toBeInTheDocument());
    expect(screen.getByRole("link", { name: "Novo medidor" })).toHaveAttribute(
      "href", "/meters/new?site_id=s1"
    );
  });
});
