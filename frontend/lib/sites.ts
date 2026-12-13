// frontend/lib/sites.ts
import { apiFetch } from "./api";

export interface Site {
  id: string;
  organization_id: string;
  region_id: string | null;
  name: string;
  type: string;
  address: string | null;
  area_m2: string;
  authorized_demand_kw: string | null;
  status: string;
}

export interface SiteWritePayload {
  name: string;
  area_m2: number;
  region_id?: string;
  type?: string;
  address?: string;
  authorized_demand_kw?: number;
  status?: string;
}

export interface Region {
  id: string;
  organization_id: string;
  name: string;
  parent_region_id: string | null;
}

export function listSites(regionId?: string): Promise<Site[]> {
  return apiFetch<Site[]>(regionId ? `/sites?region_id=${regionId}` : "/sites");
}

export function getSite(id: string): Promise<Site> {
  return apiFetch<Site>(`/sites/${id}`);
}

export function createSite(payload: SiteWritePayload): Promise<Site> {
  return apiFetch<Site>("/sites", { method: "POST", json: payload });
}

export function updateSite(id: string, payload: Partial<SiteWritePayload>): Promise<Site> {
  return apiFetch<Site>(`/sites/${id}`, { method: "PATCH", json: payload });
}

export function listRegions(): Promise<Region[]> {
  return apiFetch<Region[]>("/regions");
}

export function createRegion(payload: { name: string; parent_region_id?: string }): Promise<Region> {
  return apiFetch<Region>("/regions", { method: "POST", json: payload });
}
