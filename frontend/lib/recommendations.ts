// frontend/lib/recommendations.ts
import { apiFetch } from "./api";

export type EaseOfImplementation = "easy" | "medium" | "hard";

export interface Recommendation {
  id: string;
  organization_id: string;
  site_id: string;
  anomaly_id: string | null;
  title: string;
  description: string | null;
  estimated_savings_amount: string;
  estimated_savings_kwh: string | null;
  confidence: string;
  priority_score: string;
  status: string;
  owner_user_id: string | null;
}

export interface RecommendationListResult {
  is_empty: boolean;
  recommendations: Recommendation[];
}

export interface RecommendationFilters {
  status?: string;
  siteId?: string;
}

export interface CreateRecommendationPayload {
  title: string;
  description?: string;
  estimated_savings_amount: string;
  estimated_savings_kwh?: string;
  confidence: string;
  ease_of_implementation: EaseOfImplementation;
}

export interface CreateDirectRecommendationPayload extends CreateRecommendationPayload {
  site_id: string;
}

export function listRecommendations(filters: RecommendationFilters = {}): Promise<RecommendationListResult> {
  const params = new URLSearchParams();
  if (filters.status) params.set("status", filters.status);
  if (filters.siteId) params.set("site_id", filters.siteId);
  const qs = params.toString();
  return apiFetch<RecommendationListResult>(qs ? `/recommendations?${qs}` : "/recommendations");
}

export function getRecommendation(recommendationId: string): Promise<Recommendation> {
  return apiFetch<Recommendation>(`/recommendations/${recommendationId}`);
}

export function createRecommendationFromAnomaly(
  anomalyId: string, payload: CreateRecommendationPayload,
): Promise<Recommendation> {
  return apiFetch<Recommendation>(`/anomalies/${anomalyId}/recommendations`, {
    method: "POST", json: payload,
  });
}

export function createRecommendation(payload: CreateDirectRecommendationPayload): Promise<Recommendation> {
  return apiFetch<Recommendation>("/recommendations", { method: "POST", json: payload });
}

export function approveRecommendation(recommendationId: string): Promise<Recommendation> {
  return apiFetch<Recommendation>(`/recommendations/${recommendationId}/approve`, { method: "POST" });
}

export function rejectRecommendation(recommendationId: string): Promise<Recommendation> {
  return apiFetch<Recommendation>(`/recommendations/${recommendationId}/reject`, { method: "POST" });
}
