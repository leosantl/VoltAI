// frontend/lib/bills.ts
import { apiFetch } from "./api";

export interface BillLineItem {
  id: string;
  description: string;
  category: string;
  quantity: string;
  unit: string | null;
  unit_price: string;
  amount: string;
}

export interface EnergyBill {
  id: string;
  organization_id: string;
  utility_account_id: string;
  ingestion_batch_id: string;
  reference_month: string;
  issue_date: string;
  due_date: string | null;
  total_amount: string;
  total_consumption: string;
  unit: string;
  declared_tariff_modality: string | null;
  tariff_id: string | null;
  status: string;
  source_file_id: string;
  field_confidence: Record<string, number>;
  confirmed_by_user_id: string | null;
  confirmed_at: string | null;
  line_items: BillLineItem[];
}

export interface ImportBillResult {
  id: string;
  status: string;
  energy_bill_id: string | null;
  error_summary?: string | null;
  bill?: EnergyBill;
}

export interface BillComparisonInconsistency {
  rule: string;
  message: string;
}

export interface BillComparisonPreviousBill {
  id: string;
  reference_month: string;
  total_amount: string;
  total_consumption: string;
}

export interface BillComparison {
  bill_id: string;
  inconsistencies: BillComparisonInconsistency[];
  previous_bills: BillComparisonPreviousBill[];
}

export interface AuditHistoryEntry {
  id: string;
  action: string;
  user_id: string | null;
  before: unknown;
  after: unknown;
  created_at: string;
}

export function listBills(status?: string): Promise<EnergyBill[]> {
  return apiFetch<EnergyBill[]>(status ? `/energy-bills?status=${status}` : "/energy-bills");
}

export function getBill(billId: string): Promise<EnergyBill> {
  return apiFetch<EnergyBill>(`/energy-bills/${billId}`);
}

export function importBill(utilityAccountId: string, file: File): Promise<ImportBillResult> {
  const formData = new FormData();
  formData.append("utility_account_id", utilityAccountId);
  formData.append("file", file);
  return apiFetch<ImportBillResult>("/energy-bills/import", { method: "POST", body: formData });
}

export function updateBill(billId: string, patch: Record<string, unknown>): Promise<EnergyBill> {
  return apiFetch<EnergyBill>(`/energy-bills/${billId}`, { method: "PATCH", json: patch });
}

export function confirmBill(billId: string): Promise<EnergyBill> {
  return apiFetch<EnergyBill>(`/energy-bills/${billId}/confirm`, { method: "POST" });
}

export function getBillComparison(billId: string): Promise<BillComparison> {
  return apiFetch<BillComparison>(`/energy-bills/${billId}/comparison`);
}

export function getBillAuditHistory(billId: string): Promise<AuditHistoryEntry[]> {
  return apiFetch<AuditHistoryEntry[]>(`/energy-bills/${billId}/audit-history`);
}
