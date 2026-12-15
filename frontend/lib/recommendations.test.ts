// frontend/lib/recommendations.test.ts
import { describe, it, expect, vi, afterEach } from "vitest";
import * as api from "./api";
import {
  listRecommendations, getRecommendation, createRecommendationFromAnomaly,
  createRecommendation, approveRecommendation, rejectRecommendation,
} from "./recommendations";

afterEach(() => vi.restoreAllMocks());

describe("recommendations API client", () => {
  it("listRecommendations fetches with no query string when no filters are given", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ is_empty: true, recommendations: [] });
    await listRecommendations();
    expect(spy).toHaveBeenCalledWith("/recommendations");
  });

  it("listRecommendations appends only the filters that are provided", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ is_empty: true, recommendations: [] });
    await listRecommendations({ status: "approved" });
    expect(spy).toHaveBeenCalledWith("/recommendations?status=approved");
  });

  it("getRecommendation fetches a single recommendation by id", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ id: "r1" });
    await getRecommendation("r1");
    expect(spy).toHaveBeenCalledWith("/recommendations/r1");
  });

  it("createRecommendationFromAnomaly POSTs to the anomaly sub-route", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ id: "r1" });
    await createRecommendationFromAnomaly("a1", {
      title: "Teste", estimated_savings_amount: "100.00", confidence: "0.8",
      ease_of_implementation: "easy",
    });
    expect(spy).toHaveBeenCalledWith("/anomalies/a1/recommendations", {
      method: "POST",
      json: { title: "Teste", estimated_savings_amount: "100.00", confidence: "0.8",
              ease_of_implementation: "easy" },
    });
  });

  it("createRecommendation POSTs to the direct-creation route with a site_id", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ id: "r1" });
    await createRecommendation({
      site_id: "s1", title: "Teste", estimated_savings_amount: "100.00", confidence: "0.8",
      ease_of_implementation: "medium",
    });
    expect(spy).toHaveBeenCalledWith("/recommendations", {
      method: "POST",
      json: { site_id: "s1", title: "Teste", estimated_savings_amount: "100.00",
              confidence: "0.8", ease_of_implementation: "medium" },
    });
  });

  it("approveRecommendation POSTs to the approve sub-route", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ id: "r1", status: "approved" });
    await approveRecommendation("r1");
    expect(spy).toHaveBeenCalledWith("/recommendations/r1/approve", { method: "POST" });
  });

  it("rejectRecommendation POSTs to the reject sub-route", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ id: "r1", status: "rejected" });
    await rejectRecommendation("r1");
    expect(spy).toHaveBeenCalledWith("/recommendations/r1/reject", { method: "POST" });
  });
});
