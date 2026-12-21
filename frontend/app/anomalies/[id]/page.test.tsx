// frontend/app/anomalies/[id]/page.test.tsx
import { describe, it, expect, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import * as anomaliesApi from "../../../lib/anomalies";
import AnomalyDetailPage from "./page";

describe("AnomalyDetailPage", () => {
  it("renders the AnomalyDetail component (tela 14) for the given id", async () => {
    vi.spyOn(anomaliesApi, "getAnomaly").mockResolvedValue({
      id: "a1", organization_id: "o1", site_id: "s1", meter_id: null,
      detected_at: "2026-01-10T00:00:00Z", period_start: "2026-01-10", period_end: "2026-01-10",
      anomaly_type: "spike", severity: "high", estimated_impact_amount: null,
      confidence: "0.75", methodology_version: "spike.v1",
      assumptions: { notes: [], expected_value: "100", actual_value: "250",
                     deviation_pct: "150.00", chart_points: [] },
      data_source_ids: [], status: "open", explanation_text: "Pico de consumo...",
    });

    render(await AnomalyDetailPage({ params: Promise.resolve({ id: "a1" }) }));

    expect(await screen.findByText(/anomalia — spike/i)).toBeInTheDocument();
    expect(anomaliesApi.getAnomaly).toHaveBeenCalledWith("a1");
  });
});
