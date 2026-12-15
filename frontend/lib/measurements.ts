// frontend/lib/measurements.ts
import { apiFetch } from "./api";

export interface Baseline {
  id: string;
  organization_id: string;
  site_id: string;
  action_plan_id: string;
  method: string;
  period_start: string;
  period_end: string;
  baseline_consumption: string;
  unit: string;
  computed_at: string;
  created_at: string;
}

export interface BaselineListResult {
  is_empty: boolean;
  baselines: Baseline[];
}

export interface SavingsMeasurement {
  id: string;
  organization_id: string;
  action_plan_id: string;
  baseline_id: string;
  method: string;
  period_start: string;
  period_end: string;
  baseline_consumption: string;
  adjusted_baseline_consumption: string | null;
  adjustment_label: string; // "ajustado" | "não ajustado"
  actual_consumption: string;
  estimated_savings: string;
  verified_savings: string | null;
  savings_type: "estimated" | "verified";
  adjustment_factors: Record<string, unknown>;
  evidence_file_ids: string[];
  created_at: string;
  updated_at: string;
}

export interface SavingsMeasurementListResult {
  is_empty: boolean;
  savings_measurements: SavingsMeasurement[];
}

export interface ActionPlanMeasurementView {
  action_plan_id: string;
  baseline: Baseline | null;
  savings_measurement: SavingsMeasurement | null;
}

export interface AdjustmentFactorsPayload {
  source: string;
  factors: Record<string, string>;
}

export interface CreateSavingsMeasurementPayload {
  adjustment_factors?: AdjustmentFactorsPayload;
  evidence_file_ids?: string[];
}

export function getActionPlanMeasurement(actionPlanId: string): Promise<ActionPlanMeasurementView> {
  return apiFetch<ActionPlanMeasurementView>(`/action-plans/${actionPlanId}/measurement`);
}

export function listBaselines(actionPlanId: string): Promise<BaselineListResult> {
  return apiFetch<BaselineListResult>(`/action-plans/${actionPlanId}/baselines`);
}

export function createBaseline(actionPlanId: string): Promise<Baseline> {
  return apiFetch<Baseline>(`/action-plans/${actionPlanId}/baselines`, { method: "POST" });
}

export function listSavingsMeasurements(actionPlanId: string): Promise<SavingsMeasurementListResult> {
  return apiFetch<SavingsMeasurementListResult>(`/action-plans/${actionPlanId}/savings-measurements`);
}

export function createSavingsMeasurement(
  actionPlanId: string, payload: CreateSavingsMeasurementPayload = {},
): Promise<SavingsMeasurement> {
  return apiFetch<SavingsMeasurement>(`/action-plans/${actionPlanId}/savings-measurements`, {
    method: "POST", json: payload,
  });
}
