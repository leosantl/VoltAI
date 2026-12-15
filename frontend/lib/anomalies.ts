// frontend/lib/anomalies.ts
import { apiFetch } from "./api";

export interface AnomalyChartPoint {
  period: string;
  expected: string;
  actual: string;
}

export interface AnomalyAssumptions {
  notes: string[];
  expected_value: string;
  actual_value: string;
  deviation_pct: string;
  chart_points: AnomalyChartPoint[];
  resolution_note?: string;
  resolved_by_user_id?: string;
  resolved_at?: string;
}

export interface Anomaly {
  id: string;
  organization_id: string;
  site_id: string;
  meter_id: string | null;
  detected_at: string;
  period_start: string;
  period_end: string;
  anomaly_type: string;
  severity: string;
  estimated_impact_amount: string | null;
  confidence: string;
  methodology_version: string;
  assumptions: AnomalyAssumptions;
  data_source_ids: string[];
  status: string;
  explanation_text: string;
}

export interface AnomalyListResult {
  is_empty: boolean;
  anomalies: Anomaly[];
}

export interface AnomalyFilters {
  severity?: string;
  siteId?: string;
  status?: string;
}

export function listAnomalies(filters: AnomalyFilters = {}): Promise<AnomalyListResult> {
  const params = new URLSearchParams();
  if (filters.severity) params.set("severity", filters.severity);
  if (filters.siteId) params.set("site_id", filters.siteId);
  if (filters.status) params.set("status", filters.status);
  const qs = params.toString();
  return apiFetch<AnomalyListResult>(qs ? `/anomalies?${qs}` : "/anomalies");
}

export function getAnomaly(anomalyId: string): Promise<Anomaly> {
  return apiFetch<Anomaly>(`/anomalies/${anomalyId}`);
}

export function investigateAnomaly(anomalyId: string): Promise<Anomaly> {
  return apiFetch<Anomaly>(`/anomalies/${anomalyId}/investigate`, { method: "POST" });
}

export function resolveAnomaly(anomalyId: string, causeNote: string): Promise<Anomaly> {
  return apiFetch<Anomaly>(`/anomalies/${anomalyId}/resolve`, {
    method: "POST", json: { cause_note: causeNote },
  });
}
