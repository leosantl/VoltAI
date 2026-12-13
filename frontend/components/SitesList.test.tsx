// frontend/components/SitesList.test.tsx
import { describe, it, expect, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import * as sitesApi from "../lib/sites";
import { SitesList } from "./SitesList";

describe("SitesList", () => {
  it("lists sites from the API and links to tela 5", async () => {
    vi.spyOn(sitesApi, "listSites").mockResolvedValue([
      { id: "s1", organization_id: "o1", region_id: null, name: "Loja Centro", type: "retail",
        address: null, area_m2: "100", authorized_demand_kw: null, status: "active" },
    ]);
    vi.spyOn(sitesApi, "listRegions").mockResolvedValue([]);

    render(<SitesList />);

    await waitFor(() => expect(screen.getByText("Loja Centro")).toBeInTheDocument());
    expect(screen.getByRole("link", { name: "Nova unidade" })).toHaveAttribute("href", "/sites/new");
    expect(screen.getByRole("link", { name: "Loja Centro" })).toHaveAttribute("href", "/sites/s1");
  });
});
