// frontend/components/AnomalyCentral.test.tsx
import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import * as anomaliesApi from "../lib/anomalies";
import { AnomalyCentral } from "./AnomalyCentral";

afterEach(() => vi.restoreAllMocks());

describe("AnomalyCentral", () => {
  it("lists anomalies and links each one to its detail page (tela 14)", async () => {
    vi.spyOn(anomaliesApi, "listAnomalies").mockResolvedValue({
      is_empty: false,
      anomalies: [
        { id: "a1", organization_id: "o1", site_id: "s1", meter_id: null,
          detected_at: "2026-01-10T00:00:00Z", period_start: "2026-01-10", period_end: "2026-01-10",
          anomaly_type: "spike", severity: "high", estimated_impact_amount: "165.00",
          confidence: "0.75", methodology_version: "spike.v1",
          assumptions: { notes: [], expected_value: "100", actual_value: "250",
                         deviation_pct: "150.00", chart_points: [] },
          data_source_ids: [], status: "open", explanation_text: "Pico de consumo..." },
      ],
    });

    render(<AnomalyCentral />);

    await waitFor(() => expect(screen.getByText("spike")).toBeInTheDocument());
    expect(screen.getByRole("link", { name: "spike" })).toHaveAttribute("href", "/anomalies/a1");
  });

  it("shows an empty-state message when there are no anomalies yet", async () => {
    vi.spyOn(anomaliesApi, "listAnomalies").mockResolvedValue({ is_empty: true, anomalies: [] });
    render(<AnomalyCentral />);
    expect(await screen.findByText(/nenhuma anomalia detectada/i)).toBeInTheDocument();
  });

  it("re-fetches with the chosen severity filter", async () => {
    const spy = vi.spyOn(anomaliesApi, "listAnomalies").mockResolvedValue({ is_empty: true, anomalies: [] });
    render(<AnomalyCentral />);
    await waitFor(() => expect(spy).toHaveBeenCalledWith({ severity: undefined, status: undefined }));

    fireEvent.change(screen.getByLabelText("Filtrar por severidade"), { target: { value: "critical" } });

    await waitFor(() => expect(spy).toHaveBeenCalledWith({ severity: "critical", status: undefined }));
  });
});
