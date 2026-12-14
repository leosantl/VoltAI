// frontend/app/portfolio/page.test.tsx
import { describe, it, expect, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import * as dashboardApi from "../../lib/dashboard";
import PortfolioPage from "./page";

describe("PortfolioPage", () => {
  it("renders the PortfolioDrilldown (tela 4)", async () => {
    vi.spyOn(dashboardApi, "getPortfolio").mockResolvedValue({ is_empty: true, regions: [] });
    render(<PortfolioPage />);
    expect(await screen.findByText(/nenhuma unidade cadastrada/i)).toBeInTheDocument();
  });
});
