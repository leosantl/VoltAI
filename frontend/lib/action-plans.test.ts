// frontend/lib/action-plans.test.ts
import { describe, it, expect, vi, afterEach } from "vitest";
import * as api from "./api";
import {
  listActionPlans, getActionPlan, createActionPlan, startActionPlan, completeActionPlan,
  cancelActionPlan, listNotifications, acknowledgeNotification,
} from "./action-plans";

afterEach(() => vi.restoreAllMocks());

describe("action-plans API client", () => {
  it("listActionPlans fetches with no query string when no filters are given", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ is_empty: true, action_plans: [] });
    await listActionPlans();
    expect(spy).toHaveBeenCalledWith("/action-plans");
  });

  it("listActionPlans appends the status filter when given", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ is_empty: true, action_plans: [] });
    await listActionPlans({ status: "overdue" });
    expect(spy).toHaveBeenCalledWith("/action-plans?status=overdue");
  });

  it("getActionPlan fetches a single plan by id", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ id: "p1" });
    await getActionPlan("p1");
    expect(spy).toHaveBeenCalledWith("/action-plans/p1");
  });

  it("createActionPlan POSTs the creation payload", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ id: "p1" });
    await createActionPlan({
      recommendation_id: "r1", title: "Plano", owner_user_id: "u1", due_date: "2027-01-01",
    });
    expect(spy).toHaveBeenCalledWith("/action-plans", {
      method: "POST",
      json: { recommendation_id: "r1", title: "Plano", owner_user_id: "u1", due_date: "2027-01-01" },
    });
  });

  it("startActionPlan/completeActionPlan/cancelActionPlan POST to their own sub-routes", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ id: "p1" });
    await startActionPlan("p1");
    await completeActionPlan("p1");
    await cancelActionPlan("p1");
    expect(spy).toHaveBeenNthCalledWith(1, "/action-plans/p1/start", { method: "POST" });
    expect(spy).toHaveBeenNthCalledWith(2, "/action-plans/p1/complete", { method: "POST" });
    expect(spy).toHaveBeenNthCalledWith(3, "/action-plans/p1/cancel", { method: "POST" });
  });

  it("listNotifications fetches with no query string when no filters are given", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ is_empty: true, notifications: [] });
    await listNotifications();
    expect(spy).toHaveBeenCalledWith("/notifications");
  });

  it("acknowledgeNotification POSTs to the acknowledge sub-route", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ id: "n1", status: "acknowledged" });
    await acknowledgeNotification("n1");
    expect(spy).toHaveBeenCalledWith("/notifications/n1/acknowledge", { method: "POST" });
  });
});
