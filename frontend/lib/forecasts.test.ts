// frontend/lib/forecasts.test.ts
import { describe, it, expect, vi, afterEach } from "vitest";
import * as api from "./api";
import { listForecasts, simulateScenario } from "./forecasts";

afterEach(() => vi.restoreAllMocks());

describe("forecasts API client", () => {
  it("listForecasts fetches with no query string when no filters are given", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ is_empty: true, forecasts: [] });
    await listForecasts();
    expect(spy).toHaveBeenCalledWith("/forecasts");
  });

  it("listForecasts appends only the filters that are provided", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ is_empty: true, forecasts: [] });
    await listForecasts({ siteId: "s1", metric: "consumption", horizon: "monthly" });
    expect(spy).toHaveBeenCalledWith("/forecasts?site_id=s1&metric=consumption&horizon=monthly");
  });

  it("simulateScenario POSTs the adjustment request to the simulate sub-route", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ scenario_id: "sc1", forecasts: [] });
    await simulateScenario({ siteId: "s1", metric: "consumption", horizon: "monthly", reductionPct: "15" });
    expect(spy).toHaveBeenCalledWith("/forecasts/simulate", {
      method: "POST",
      json: {
        site_id: "s1", metric: "consumption", horizon: "monthly",
        adjustment_type: "night_consumption_reduction", reduction_pct: "15",
      },
    });
  });
});
