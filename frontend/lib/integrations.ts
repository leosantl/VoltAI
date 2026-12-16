// frontend/lib/integrations.ts
import { apiFetch } from "./api";

// ADR-0020's own V1 scope boundary -- the only two values the backend's CHECK constraint (and
// POST /integrations's own 422 rejection) actually accepts. Kept here, not just on the backend,
// so the create form (Task 22) never even offers bacnet/opc_ua/manufacturer_api/bms/ems as an
// option, rather than letting the user pick one and only then showing a 422.
export const SUPPORTED_INTEGRATION_TYPES = ["modbus_tcp", "mqtt"] as const;
export type IntegrationType = (typeof SUPPORTED_INTEGRATION_TYPES)[number];

export interface Integration {
  id: string;
  organization_id: string;
  type: string;
  name: string;
  config: Record<string, unknown>;
  credential_ref: string | null;
  status: string; // "active" | "inactive" | "error"
  last_heartbeat_at: string | null;
  health_status: string; // "healthy" | "degraded" | "down"
}

export interface IntegrationListResult {
  is_empty: boolean;
  integrations: Integration[];
}

export interface CreateIntegrationPayload {
  type: IntegrationType;
  name: string;
  config?: Record<string, unknown>;
  credential_ref?: string;
}

export interface TestConnectionResult {
  status: string; // "healthy" | "down"
  error_code: string | null; // one of base.py's CONNECTOR_ERROR_CODES, or null when healthy
  message: string;
}

export function listIntegrations(): Promise<IntegrationListResult> {
  return apiFetch<IntegrationListResult>("/integrations");
}

export function getIntegration(id: string): Promise<Integration> {
  return apiFetch<Integration>(`/integrations/${id}`);
}

export function createIntegration(payload: CreateIntegrationPayload): Promise<Integration> {
  return apiFetch<Integration>("/integrations", { method: "POST", json: payload });
}

export function testIntegrationConnection(id: string): Promise<TestConnectionResult> {
  return apiFetch<TestConnectionResult>(`/integrations/${id}/test-connection`, { method: "POST" });
}

export function activateIntegration(id: string): Promise<Integration> {
  return apiFetch<Integration>(`/integrations/${id}/activate`, { method: "PATCH" });
}
