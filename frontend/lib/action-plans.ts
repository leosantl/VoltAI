// frontend/lib/action-plans.ts
import { apiFetch } from "./api";

export interface InterventionComparison {
  baseline_consumption_kwh: string;
  post_consumption_kwh: string;
  change_pct: string | null;
  label: string;
}

export interface ActionPlan {
  id: string;
  organization_id: string;
  recommendation_id: string;
  title: string;
  owner_user_id: string;
  due_date: string;
  status: string;
  started_at: string | null;
  completed_at: string | null;
  has_intervention_comparison: boolean;
  intervention_comparison?: InterventionComparison | null;
}

export interface ActionPlanListResult {
  is_empty: boolean;
  action_plans: ActionPlan[];
}

export interface ActionPlanFilters {
  status?: string;
  recommendationId?: string;
}

export interface CreateActionPlanPayload {
  recommendation_id: string;
  title: string;
  owner_user_id: string;
  due_date: string;
}

export function listActionPlans(filters: ActionPlanFilters = {}): Promise<ActionPlanListResult> {
  const params = new URLSearchParams();
  if (filters.status) params.set("status", filters.status);
  if (filters.recommendationId) params.set("recommendation_id", filters.recommendationId);
  const qs = params.toString();
  return apiFetch<ActionPlanListResult>(qs ? `/action-plans?${qs}` : "/action-plans");
}

export function getActionPlan(actionPlanId: string): Promise<ActionPlan> {
  return apiFetch<ActionPlan>(`/action-plans/${actionPlanId}`);
}

export function createActionPlan(payload: CreateActionPlanPayload): Promise<ActionPlan> {
  return apiFetch<ActionPlan>("/action-plans", { method: "POST", json: payload });
}

export function startActionPlan(actionPlanId: string): Promise<ActionPlan> {
  return apiFetch<ActionPlan>(`/action-plans/${actionPlanId}/start`, { method: "POST" });
}

export function completeActionPlan(actionPlanId: string): Promise<ActionPlan> {
  return apiFetch<ActionPlan>(`/action-plans/${actionPlanId}/complete`, { method: "POST" });
}

export function cancelActionPlan(actionPlanId: string): Promise<ActionPlan> {
  return apiFetch<ActionPlan>(`/action-plans/${actionPlanId}/cancel`, { method: "POST" });
}

export interface Notification {
  id: string;
  organization_id: string;
  user_id: string;
  type: string;
  severity: string;
  title: string;
  body: string;
  related_entity_type: string | null;
  related_entity_id: string | null;
  channel: string;
  status: string;
  acknowledged_at: string | null;
}

export interface NotificationListResult {
  is_empty: boolean;
  notifications: Notification[];
}

export function listNotifications(filters: { status?: string } = {}): Promise<NotificationListResult> {
  const params = new URLSearchParams();
  if (filters.status) params.set("status", filters.status);
  const qs = params.toString();
  return apiFetch<NotificationListResult>(qs ? `/notifications?${qs}` : "/notifications");
}

export function acknowledgeNotification(notificationId: string): Promise<Notification> {
  return apiFetch<Notification>(`/notifications/${notificationId}/acknowledge`, { method: "POST" });
}
