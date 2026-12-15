// frontend/components/ForecastChart.test.tsx
import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import * as forecastsApi from "../lib/forecasts";
import { ForecastChart } from "./ForecastChart";

afterEach(() => vi.restoreAllMocks());

describe("ForecastChart", () => {
  it("always renders both confidence bounds alongside the predicted value, never just the point estimate", async () => {
    vi.spyOn(forecastsApi, "listForecasts").mockResolvedValue({
      is_empty: false,
      forecasts: [{
        id: "f1", organization_id: "o1", site_id: "s1", metric: "consumption", horizon: "monthly",
        period_start: "2026-07-01", period_end: "2026-07-31", predicted_value: "1200.000",
        confidence_low: "1100.000", confidence_high: "1300.000",
        methodology_version: "linear_seasonal.v1", scenario_id: null,
        generated_at: "2026-06-01T00:00:00Z",
      }],
    });

    render(<ForecastChart siteId="s1" metric="consumption" />);

    await waitFor(() => expect(screen.getByText("1200.000")).toBeInTheDocument());
    expect(screen.getByText(/1100\.000/)).toBeInTheDocument();
    expect(screen.getByText(/1300\.000/)).toBeInTheDocument();
  });

  it("shows an empty-state message when no forecast is available yet", async () => {
    vi.spyOn(forecastsApi, "listForecasts").mockResolvedValue({ is_empty: true, forecasts: [] });
    render(<ForecastChart siteId="s1" metric="consumption" />);
    expect(await screen.findByText(/previsão não disponível/i)).toBeInTheDocument();
  });

  it("re-fetches with the chosen horizon", async () => {
    const spy = vi.spyOn(forecastsApi, "listForecasts").mockResolvedValue({ is_empty: true, forecasts: [] });
    render(<ForecastChart siteId="s1" metric="consumption" />);
    await waitFor(() => expect(spy).toHaveBeenCalledWith({ siteId: "s1", metric: "consumption", horizon: "monthly" }));
  });
});
