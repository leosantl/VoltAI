// frontend/app/executive/page.test.tsx
import { describe, it, expect, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import * as dashboardApi from "../../lib/dashboard";
import ExecutivePage from "./page";

describe("ExecutivePage", () => {
  it("renders the ExecutiveDashboard (tela 3)", async () => {
    vi.spyOn(dashboardApi, "getExecutiveDashboard").mockResolvedValue({
      is_empty: true, ranking: [], total_cost_amount: null, total_consumption_kwh: null,
    });
    render(<ExecutivePage />);
    expect(await screen.findByText(/nenhum dado de fatura auditada/i)).toBeInTheDocument();
  });
});
