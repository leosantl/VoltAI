// frontend/components/AnomalyDetail.test.tsx
import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import * as anomaliesApi from "../lib/anomalies";
import { AnomalyDetail } from "./AnomalyDetail";

afterEach(() => vi.restoreAllMocks());

function mockAnomaly(overrides: Partial<anomaliesApi.Anomaly> = {}): anomaliesApi.Anomaly {
  return {
    id: "a1", organization_id: "o1", site_id: "s1", meter_id: "m1",
    detected_at: "2026-01-10T00:00:00Z", period_start: "2026-01-10", period_end: "2026-01-10",
    anomaly_type: "spike", severity: "high", estimated_impact_amount: "165.00",
    confidence: "0.75", methodology_version: "spike.v1",
    assumptions: {
      notes: ["baseline = média dos 7 dias anteriores"],
      expected_value: "100.000", actual_value: "250.000", deviation_pct: "150.00",
      chart_points: [
        { period: "baseline (2026-01-01 a 2026-01-09)", expected: "100.000", actual: "100.000" },
        { period: "2026-01-10", expected: "100.000", actual: "250.000" },
      ],
    },
    data_source_ids: ["r1", "r2"], status: "open",
    explanation_text: "Pico de consumo identificado em 2026-01-10: 150.00% acima do padrão esperado (severidade high). Impacto financeiro estimado: R$ 165.00.",
    ...overrides,
  };
}

describe("AnomalyDetail", () => {
  it("renders severity, status, period, confidence, impact, explanation, chart, notes and sources", async () => {
    vi.spyOn(anomaliesApi, "getAnomaly").mockResolvedValue(mockAnomaly());

    render(<AnomalyDetail anomalyId="a1" />);

    await waitFor(() => expect(screen.getByText("high")).toBeInTheDocument());
    expect(screen.getByText("open")).toBeInTheDocument();
    expect(screen.getByText("0.75")).toBeInTheDocument();
    expect(screen.getByText("165.00")).toBeInTheDocument();
    expect(screen.getByText(/pico de consumo identificado/i)).toBeInTheDocument();
    expect(screen.getByText("baseline (2026-01-01 a 2026-01-09)")).toBeInTheDocument();
    expect(screen.getByText("baseline = média dos 7 dias anteriores")).toBeInTheDocument();
    expect(screen.getByText("r1")).toBeInTheDocument();
    expect(screen.getByText("r2")).toBeInTheDocument();
  });

  it("shows the explicit unavailable-impact message, never a fabricated R$ 0,00", async () => {
    vi.spyOn(anomaliesApi, "getAnomaly").mockResolvedValue(
      mockAnomaly({ estimated_impact_amount: null })
    );
    render(<AnomalyDetail anomalyId="a1" />);
    expect(await screen.findByText(/não pôde ser estimado/i)).toBeInTheDocument();
  });
});

import { fireEvent } from "@testing-library/react";

describe("AnomalyDetail — investigate action", () => {
  it("marks the anomaly as investigating and re-renders its new status", async () => {
    vi.spyOn(anomaliesApi, "getAnomaly").mockResolvedValue(mockAnomaly({ status: "open" }));
    const investigateSpy = vi.spyOn(anomaliesApi, "investigateAnomaly").mockResolvedValue(
      mockAnomaly({ status: "investigating" })
    );

    render(<AnomalyDetail anomalyId="a1" />);
    await waitFor(() => expect(screen.getByText("open")).toBeInTheDocument());

    fireEvent.click(screen.getByRole("button", { name: "Marcar como investigando" }));

    await waitFor(() => expect(investigateSpy).toHaveBeenCalledWith("a1"));
    expect(await screen.findByText("investigating")).toBeInTheDocument();
  });
});
