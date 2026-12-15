// frontend/app/action-plans/page.test.tsx
import { describe, it, expect, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import * as actionPlansApi from "../../lib/action-plans";
import ActionPlansPage from "./page";

describe("ActionPlansPage", () => {
  it("renders the ActionPlanTracker component (tela 18)", async () => {
    vi.spyOn(actionPlansApi, "listActionPlans").mockResolvedValue({ is_empty: true, action_plans: [] });
    render(<ActionPlansPage />);
    expect(await screen.findByText(/nenhum plano de ação/i)).toBeInTheDocument();
  });
});
