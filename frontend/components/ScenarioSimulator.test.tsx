// frontend/components/ScenarioSimulator.test.tsx
import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import * as forecastsApi from "../lib/forecasts";
import { ScenarioSimulator } from "./ScenarioSimulator";

afterEach(() => vi.restoreAllMocks());

function baseForecast() {
  return {
    id: "base1", organization_id: "o1", site_id: "s1", metric: "consumption" as const,
    horizon: "monthly" as const, period_start: "2026-07-01", period_end: "2026-07-31",
    predicted_value: "1000.000", confidence_low: "900.000", confidence_high: "1100.000",
    methodology_version: "linear_seasonal.v1", scenario_id: null, generated_at: "2026-06-01T00:00:00Z",
  };
}

function scenarioForecast() {
  return {
    id: "scn1", organization_id: "o1", site_id: "s1", metric: "consumption" as const,
    horizon: "monthly" as const, period_start: "2026-07-01", period_end: "2026-07-31",
    predicted_value: "850.000", confidence_low: "780.000", confidence_high: "920.000",
    methodology_version: "night_consumption_reduction.v1", scenario_id: "sc1",
    generated_at: "2026-06-01T00:00:00Z",
  };
}

describe("ScenarioSimulator", () => {
  it("runs a simulation and renders the scenario forecast alongside the base forecast, bounds included", async () => {
    vi.spyOn(forecastsApi, "listForecasts").mockResolvedValue({ is_empty: false, forecasts: [baseForecast()] });
    vi.spyOn(forecastsApi, "simulateScenario").mockResolvedValue({
      scenario_id: "sc1", forecasts: [scenarioForecast()],
    });

    render(<ScenarioSimulator siteId="s1" />);
    fireEvent.change(screen.getByLabelText(/reduzir consumo noturno/i), { target: { value: "15" } });
    fireEvent.click(screen.getByRole("button", { name: /simular/i }));

    await waitFor(() => expect(screen.getByText(/850\.000/)).toBeInTheDocument());
    expect(screen.getByText(/780\.000/)).toBeInTheDocument();
    expect(screen.getByText(/920\.000/)).toBeInTheDocument();
    expect(screen.getByText(/1000\.000/)).toBeInTheDocument();
    expect(screen.getByText(/900\.000/)).toBeInTheDocument();
    expect(screen.getByText(/1100\.000/)).toBeInTheDocument();
  });

  it("shows the API error message when the simulation is rejected", async () => {
    vi.spyOn(forecastsApi, "listForecasts").mockResolvedValue({ is_empty: true, forecasts: [] });
    vi.spyOn(forecastsApi, "simulateScenario").mockRejectedValue(new Error("API request failed with 422"));

    render(<ScenarioSimulator siteId="s1" />);
    fireEvent.click(screen.getByRole("button", { name: /simular/i }));

    expect(await screen.findByRole("alert")).toHaveTextContent(/422/);
  });
});
