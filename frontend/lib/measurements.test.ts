// frontend/lib/measurements.test.ts
import { describe, it, expect, vi, afterEach } from "vitest";
import * as api from "./api";
import {
  getActionPlanMeasurement, listBaselines, createBaseline,
  listSavingsMeasurements, createSavingsMeasurement,
} from "./measurements";

afterEach(() => vi.restoreAllMocks());

describe("measurements API client", () => {
  it("getActionPlanMeasurement fetches the combined tela-19 view", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({
      action_plan_id: "p1", baseline: null, savings_measurement: null,
    });
    await getActionPlanMeasurement("p1");
    expect(spy).toHaveBeenCalledWith("/action-plans/p1/measurement");
  });

  it("listBaselines fetches the baseline history for a plan", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ is_empty: true, baselines: [] });
    await listBaselines("p1");
    expect(spy).toHaveBeenCalledWith("/action-plans/p1/baselines");
  });

  it("createBaseline POSTs with no body", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ id: "b1" });
    await createBaseline("p1");
    expect(spy).toHaveBeenCalledWith("/action-plans/p1/baselines", { method: "POST" });
  });

  it("listSavingsMeasurements fetches the measurement history for a plan", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({
      is_empty: true, savings_measurements: [],
    });
    await listSavingsMeasurements("p1");
    expect(spy).toHaveBeenCalledWith("/action-plans/p1/savings-measurements");
  });

  it("createSavingsMeasurement POSTs the optional adjustment/evidence payload", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ id: "m1" });
    await createSavingsMeasurement("p1", {
      adjustment_factors: { source: "Teste", factors: { clima_pct: "5.00" } },
      evidence_file_ids: ["f1"],
    });
    expect(spy).toHaveBeenCalledWith("/action-plans/p1/savings-measurements", {
      method: "POST",
      json: {
        adjustment_factors: { source: "Teste", factors: { clima_pct: "5.00" } },
        evidence_file_ids: ["f1"],
      },
    });
  });

  it("createSavingsMeasurement POSTs an empty body when no payload is given", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ id: "m1" });
    await createSavingsMeasurement("p1");
    expect(spy).toHaveBeenCalledWith("/action-plans/p1/savings-measurements", {
      method: "POST", json: {},
    });
  });
});
