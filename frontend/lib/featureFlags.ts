// frontend/lib/featureFlags.ts
import { apiFetch } from "./api";

export function getMyFeatureFlags(): Promise<{ flags: Record<string, boolean> }> {
  return apiFetch("/feature-flags/me");
}
