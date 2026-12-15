// frontend/components/ActionPlanTracker.test.tsx
import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import * as actionPlansApi from "../lib/action-plans";
import { ActionPlanTracker } from "./ActionPlanTracker";

afterEach(() => vi.restoreAllMocks());

const PLANNED_PLAN = {
  id: "p1", organization_id: "o1", recommendation_id: "r1", title: "Trocar lampadas",
  owner_user_id: "u1", due_date: "2027-06-01", status: "planned", started_at: null,
  completed_at: null, has_intervention_comparison: false,
};

describe("ActionPlanTracker", () => {
  it("lists action plans with their due date and status", async () => {
    vi.spyOn(actionPlansApi, "listActionPlans").mockResolvedValue({
      is_empty: false, action_plans: [PLANNED_PLAN],
    });
    render(<ActionPlanTracker />);
    await waitFor(() => expect(screen.getByText("Trocar lampadas")).toBeInTheDocument());
    expect(screen.getByText("2027-06-01")).toBeInTheDocument();
    expect(screen.getByText("planned")).toBeInTheDocument();
  });

  it("shows an empty-state message when there are no action plans yet", async () => {
    vi.spyOn(actionPlansApi, "listActionPlans").mockResolvedValue({ is_empty: true, action_plans: [] });
    render(<ActionPlanTracker />);
    expect(await screen.findByText(/nenhum plano de ação/i)).toBeInTheDocument();
  });

  it("starting a planned plan calls the API and refreshes the row", async () => {
    vi.spyOn(actionPlansApi, "listActionPlans").mockResolvedValue({
      is_empty: false, action_plans: [PLANNED_PLAN],
    });
    const startSpy = vi.spyOn(actionPlansApi, "startActionPlan")
      .mockResolvedValue({ ...PLANNED_PLAN, status: "in_progress", started_at: "2026-12-15T00:00:00Z" });

    render(<ActionPlanTracker />);
    await waitFor(() => expect(screen.getByText("Trocar lampadas")).toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: /iniciar/i }));

    await waitFor(() => expect(startSpy).toHaveBeenCalledWith("p1"));
    expect(await screen.findByText("in_progress")).toBeInTheDocument();
  });

  it("completing an in-progress plan calls the API and refreshes the row", async () => {
    const inProgressPlan = { ...PLANNED_PLAN, status: "in_progress", started_at: "2026-12-01T00:00:00Z" };
    vi.spyOn(actionPlansApi, "listActionPlans").mockResolvedValue({
      is_empty: false, action_plans: [inProgressPlan],
    });
    const completeSpy = vi.spyOn(actionPlansApi, "completeActionPlan")
      .mockResolvedValue({ ...inProgressPlan, status: "completed", completed_at: "2026-12-15T00:00:00Z" });

    render(<ActionPlanTracker />);
    await waitFor(() => expect(screen.getByText("Trocar lampadas")).toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: /concluir/i }));

    await waitFor(() => expect(completeSpy).toHaveBeenCalledWith("p1"));
    expect(await screen.findByText("completed")).toBeInTheDocument();
  });

  it("cancelling a planned plan calls the API and refreshes the row", async () => {
    vi.spyOn(actionPlansApi, "listActionPlans").mockResolvedValue({
      is_empty: false, action_plans: [PLANNED_PLAN],
    });
    const cancelSpy = vi.spyOn(actionPlansApi, "cancelActionPlan")
      .mockResolvedValue({ ...PLANNED_PLAN, status: "cancelled" });

    render(<ActionPlanTracker />);
    await waitFor(() => expect(screen.getByText("Trocar lampadas")).toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: /cancelar/i }));

    await waitFor(() => expect(cancelSpy).toHaveBeenCalledWith("p1"));
    expect(await screen.findByText("cancelled")).toBeInTheDocument();
  });

  it("shows no status-transition buttons for a completed plan", async () => {
    const completedPlan = { ...PLANNED_PLAN, status: "completed", has_intervention_comparison: true };
    vi.spyOn(actionPlansApi, "listActionPlans").mockResolvedValue({
      is_empty: false, action_plans: [completedPlan],
    });
    render(<ActionPlanTracker />);
    await waitFor(() => expect(screen.getByText("Trocar lampadas")).toBeInTheDocument());
    expect(screen.queryByRole("button", { name: /iniciar/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /concluir/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /cancelar/i })).not.toBeInTheDocument();
  });

  it("flags an overdue plan's due date and still offers all legal transitions", async () => {
    const overduePlan = { ...PLANNED_PLAN, status: "overdue" };
    vi.spyOn(actionPlansApi, "listActionPlans").mockResolvedValue({
      is_empty: false, action_plans: [overduePlan],
    });
    render(<ActionPlanTracker />);
    await waitFor(() => expect(screen.getByText("Trocar lampadas")).toBeInTheDocument());
    expect(screen.getByText(/atrasado/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /iniciar/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /concluir/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /cancelar/i })).toBeInTheDocument();
  });

  it("shows the estimated-not-confirmed comparison once a plan is completed", async () => {
    const completedPlan = {
      ...PLANNED_PLAN, status: "completed", has_intervention_comparison: true,
      intervention_comparison: {
        baseline_consumption_kwh: "3000.000", post_consumption_kwh: "2400.000",
        change_pct: "-20.00", label: "estimado, não confirmado",
      },
    };
    vi.spyOn(actionPlansApi, "listActionPlans").mockResolvedValue({
      is_empty: false, action_plans: [completedPlan],
    });
    render(<ActionPlanTracker />);
    expect(await screen.findByText(/estimado, não confirmado/i)).toBeInTheDocument();
    expect(screen.getByText(/-20.00/)).toBeInTheDocument();
  });

  it("shows a message when a completed plan has no comparison data available yet", async () => {
    const completedPlan = {
      ...PLANNED_PLAN, status: "completed", has_intervention_comparison: true,
      intervention_comparison: null,
    };
    vi.spyOn(actionPlansApi, "listActionPlans").mockResolvedValue({
      is_empty: false, action_plans: [completedPlan],
    });
    render(<ActionPlanTracker />);
    await waitFor(() => expect(screen.getByText("Trocar lampadas")).toBeInTheDocument());
    expect(screen.getByText(/sem dados suficientes/i)).toBeInTheDocument();
  });

  it("shows an error message when a status transition fails", async () => {
    vi.spyOn(actionPlansApi, "listActionPlans").mockResolvedValue({
      is_empty: false, action_plans: [PLANNED_PLAN],
    });
    vi.spyOn(actionPlansApi, "startActionPlan")
      .mockRejectedValue(new Error("cannot start a plan in status 'cancelled'"));

    render(<ActionPlanTracker />);
    await waitFor(() => expect(screen.getByText("Trocar lampadas")).toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: /iniciar/i }));

    expect(await screen.findByRole("alert")).toHaveTextContent(/cannot start a plan/i);
  });

  it("links to the tela-19 measurement page for a completed plan", async () => {
    vi.spyOn(actionPlansApi, "listActionPlans").mockResolvedValue({
      is_empty: false,
      action_plans: [{ ...PLANNED_PLAN, status: "completed", has_intervention_comparison: true }],
    });
    render(<ActionPlanTracker />);
    await waitFor(() => expect(screen.getByText("Trocar lampadas")).toBeInTheDocument());
    const link = screen.getByRole("link", { name: /medição e verificação/i });
    expect(link).toHaveAttribute("href", "/action-plans/p1/measurement");
  });

  it("does not link to tela 19 for a plan that is not completed yet", async () => {
    vi.spyOn(actionPlansApi, "listActionPlans").mockResolvedValue({
      is_empty: false, action_plans: [PLANNED_PLAN],
    });
    render(<ActionPlanTracker />);
    await waitFor(() => expect(screen.getByText("Trocar lampadas")).toBeInTheDocument());
    expect(screen.queryByRole("link", { name: /medição e verificação/i })).not.toBeInTheDocument();
  });
});
