import { apiFetch } from "./api";

export interface Organization {
  id: string; name: string; legal_id: string | null; sector: string | null; status: string;
  timezone: string; retention_policy: Record<string, unknown>;
}

export function getMyOrganization(): Promise<Organization> {
  return apiFetch<Organization>("/organizations/me");
}

export function patchMyOrganization(
  opts: { timezone?: string; retentionPolicy?: Record<string, unknown> },
): Promise<Organization> {
  const json: Record<string, unknown> = {};
  if (opts.timezone !== undefined) json.timezone = opts.timezone;
  if (opts.retentionPolicy !== undefined) json.retention_policy = opts.retentionPolicy;
  return apiFetch<Organization>("/organizations/me", { method: "PATCH", json });
}
