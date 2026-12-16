import { apiFetch } from "./api";

export interface PlatformOrganization {
  id: string; name: string; status: string; is_platform: boolean;
}

export function listPlatformOrganizations(): Promise<{ organizations: PlatformOrganization[] }> {
  return apiFetch("/platform/organizations");
}

export interface FeatureFlagEntry {
  module_key: string;
  enabled: boolean;
}

export function getFeatureFlagsForOrganization(organizationId: string): Promise<{ flags: FeatureFlagEntry[] }> {
  return apiFetch(`/platform/feature-flags?organization_id=${organizationId}`);
}

export function setFeatureFlag(
  opts: { organizationId: string; moduleKey: string; enabled: boolean },
): Promise<{ organization_id: string; module_key: string; enabled: boolean }> {
  return apiFetch("/platform/feature-flags", {
    method: "PATCH",
    json: { organization_id: opts.organizationId, module_key: opts.moduleKey, enabled: opts.enabled },
  });
}
