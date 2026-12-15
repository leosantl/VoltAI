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

describe("AnomalyDetail — resolve action", () => {
  it("blocks resolving with a blank cause note and never calls the API", async () => {
    vi.spyOn(anomaliesApi, "getAnomaly").mockResolvedValue(mockAnomaly());
    const resolveSpy = vi.spyOn(anomaliesApi, "resolveAnomaly");

    render(<AnomalyDetail anomalyId="a1" />);
    await waitFor(() => expect(screen.getByText("open")).toBeInTheDocument());

    fireEvent.click(screen.getByRole("button", { name: "Resolver" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(/nota de causa é obrigatória/i);
    expect(resolveSpy).not.toHaveBeenCalled();
  });

  it("resolves with a cause note and re-renders the resolved status", async () => {
    vi.spyOn(anomaliesApi, "getAnomaly").mockResolvedValue(mockAnomaly());
    const resolveSpy = vi.spyOn(anomaliesApi, "resolveAnomaly").mockResolvedValue(
      mockAnomaly({ status: "resolved" })
    );

    render(<AnomalyDetail anomalyId="a1" />);
    await waitFor(() => expect(screen.getByText("open")).toBeInTheDocument());

    fireEvent.change(screen.getByLabelText("Nota de causa"), {
      target: { value: "Vazamento de ar comprimido reparado." },
    });
    fireEvent.click(screen.getByRole("button", { name: "Resolver" }));

    await waitFor(() => expect(resolveSpy).toHaveBeenCalledWith("a1", "Vazamento de ar comprimido reparado."));
    expect(await screen.findByText("resolved")).toBeInTheDocument();
  });
});

describe("AnomalyDetail — recommendation stub (Fase 8 scope boundary)", () => {
  it("renders a permanently disabled 'criar recomendação' button with no API call wired to it", async () => {
    vi.spyOn(anomaliesApi, "getAnomaly").mockResolvedValue(mockAnomaly());
    render(<AnomalyDetail anomalyId="a1" />);
    await waitFor(() => expect(screen.getByText("open")).toBeInTheDocument());

    const button = screen.getByRole("button", { name: /criar recomendação/i });
    expect(button).toBeDisabled();
    expect(button).toHaveAttribute("title", expect.stringMatching(/fase 8/i));
  });
});
