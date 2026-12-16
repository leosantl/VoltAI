// frontend/lib/roles.ts
import { apiFetch } from "./api";

export interface RoleCatalogEntry {
  id: string;
  name: string;
  permissions: string[];
}

export function listRoles(): Promise<RoleCatalogEntry[]> {
  return apiFetch<RoleCatalogEntry[]>("/roles");
}
