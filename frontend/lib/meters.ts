// frontend/lib/meters.ts
import { apiFetch } from "./api";

export interface Meter {
  id: string;
  organization_id: string;
  site_id: string;
  utility_account_id: string | null;
  integration_id: string | null;
  serial_number: string;
  meter_type: string;
  unit: string;
  status: string;
}

export interface MeterWritePayload {
  site_id: string;
  serial_number: string;
  utility_account_id?: string;
  meter_type?: string;
  unit?: string;
  status?: string;
}

export interface UtilityAccount {
  id: string;
  organization_id: string;
  site_id: string;
  utility_provider_name: string;
  account_number: string;
  commodity: string;
  status: string;
}

export function listMeters(siteId?: string): Promise<Meter[]> {
  return apiFetch<Meter[]>(siteId ? `/meters?site_id=${siteId}` : "/meters");
}

export function getMeter(id: string): Promise<Meter> {
  return apiFetch<Meter>(`/meters/${id}`);
}

export function createMeter(payload: MeterWritePayload): Promise<Meter> {
  return apiFetch<Meter>("/meters", { method: "POST", json: payload });
}

export function updateMeter(id: string, payload: Partial<MeterWritePayload>): Promise<Meter> {
  return apiFetch<Meter>(`/meters/${id}`, { method: "PATCH", json: payload });
}

export function listUtilityAccounts(siteId?: string): Promise<UtilityAccount[]> {
  return apiFetch<UtilityAccount[]>(siteId ? `/utility-accounts?site_id=${siteId}` : "/utility-accounts");
}

export function createUtilityAccount(payload: {
  site_id: string; utility_provider_name: string; account_number: string; commodity?: string;
}): Promise<UtilityAccount> {
  return apiFetch<UtilityAccount>("/utility-accounts", { method: "POST", json: payload });
}
