// frontend/app/sites/page.test.tsx
import { describe, it, expect, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import * as sitesApi from "../../lib/sites";
import SitesPage from "./page";

describe("SitesPage", () => {
  it("renders the sites list (tela 6)", async () => {
    vi.spyOn(sitesApi, "listSites").mockResolvedValue([]);
    vi.spyOn(sitesApi, "listRegions").mockResolvedValue([]);
    render(<SitesPage />);
    await waitFor(() => expect(screen.getByRole("link", { name: "Nova unidade" })).toBeInTheDocument());
  });
});
