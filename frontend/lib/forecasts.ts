// frontend/lib/forecasts.ts
import { apiFetch } from "./api";

export interface Forecast {
  id: string;
  organization_id: string;
  site_id: string;
  metric: "consumption" | "cost" | "demand";
  horizon: "monthly" | "annual";
  period_start: string;
  period_end: string;
  predicted_value: string;
  confidence_low: string;
  confidence_high: string;
  methodology_version: string;
  scenario_id: string | null;
  generated_at: string;
}

export interface ForecastListResult {
  is_empty: boolean;
  forecasts: Forecast[];
}

export interface ForecastFilters {
  siteId?: string;
  metric?: string;
  horizon?: string;
  scenarioId?: string;
}

export interface SimulateScenarioRequest {
  siteId: string;
  metric: "consumption" | "cost";
  horizon: "monthly" | "annual";
  reductionPct: string;
}

export interface SimulateScenarioResult {
  scenario_id: string;
  forecasts: Forecast[];
}

export function listForecasts(filters: ForecastFilters = {}): Promise<ForecastListResult> {
  const params = new URLSearchParams();
  if (filters.siteId) params.set("site_id", filters.siteId);
  if (filters.metric) params.set("metric", filters.metric);
  if (filters.horizon) params.set("horizon", filters.horizon);
  if (filters.scenarioId) params.set("scenario_id", filters.scenarioId);
  const qs = params.toString();
  return apiFetch<ForecastListResult>(qs ? `/forecasts?${qs}` : "/forecasts");
}

export function simulateScenario(request: SimulateScenarioRequest): Promise<SimulateScenarioResult> {
  return apiFetch<SimulateScenarioResult>("/forecasts/simulate", {
    method: "POST",
    json: {
      site_id: request.siteId, metric: request.metric, horizon: request.horizon,
      adjustment_type: "night_consumption_reduction", reduction_pct: request.reductionPct,
    },
  });
}
