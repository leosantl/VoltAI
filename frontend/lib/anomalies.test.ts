// frontend/lib/anomalies.test.ts
import { describe, it, expect, vi, afterEach } from "vitest";
import * as api from "./api";
import { listAnomalies, getAnomaly, investigateAnomaly, resolveAnomaly } from "./anomalies";

afterEach(() => vi.restoreAllMocks());

describe("anomalies API client", () => {
  it("listAnomalies fetches with no query string when no filters are given", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ is_empty: true, anomalies: [] });
    await listAnomalies();
    expect(spy).toHaveBeenCalledWith("/anomalies");
  });

  it("listAnomalies appends only the filters that are provided", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ is_empty: true, anomalies: [] });
    await listAnomalies({ severity: "high", status: "open" });
    expect(spy).toHaveBeenCalledWith("/anomalies?severity=high&status=open");
  });

  it("getAnomaly fetches a single anomaly by id", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ id: "a1" });
    await getAnomaly("a1");
    expect(spy).toHaveBeenCalledWith("/anomalies/a1");
  });

  it("investigateAnomaly POSTs to the investigate sub-route", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ id: "a1", status: "investigating" });
    await investigateAnomaly("a1");
    expect(spy).toHaveBeenCalledWith("/anomalies/a1/investigate", { method: "POST" });
  });

  it("resolveAnomaly POSTs the cause note to the resolve sub-route", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ id: "a1", status: "resolved" });
    await resolveAnomaly("a1", "Vazamento reparado");
    expect(spy).toHaveBeenCalledWith("/anomalies/a1/resolve", {
      method: "POST", json: { cause_note: "Vazamento reparado" },
    });
  });
});
