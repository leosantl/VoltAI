// frontend/app/sites/new/page.test.tsx
import { describe, it, expect, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import * as sitesApi from "../../../lib/sites";
import NewSitePage from "./page";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn() }),
}));

describe("NewSitePage", () => {
  it("renders the SiteForm (tela 5)", () => {
    vi.spyOn(sitesApi, "listRegions").mockResolvedValue([]);
    render(<NewSitePage />);
    expect(screen.getByRole("button", { name: "Salvar unidade" })).toBeInTheDocument();
  });
});
