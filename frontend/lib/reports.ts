// frontend/lib/reports.ts
import { apiFetch } from "./api";

export interface ReportLine {
  label: string; value: string; unit: string; source_table: string; source_ids: string[];
}

export function getExecutiveReport(): Promise<{ lines: ReportLine[] }> {
  return apiFetch("/reports/executive");
}

export function getTechnicalReport(): Promise<{ lines: ReportLine[] }> {
  return apiFetch("/reports/technical");
}

export type ReportType = "executive" | "technical";
export type ExportFormat = "csv" | "xlsx" | "pdf";

export function exportReport(reportType: ReportType, format: ExportFormat): Promise<{ id: string }> {
  return apiFetch(`/reports/${reportType}/export?format=${format}`, { method: "POST" });
}

export function downloadUrlForExport(fileId: string): string {
  return `/reports/exports/${fileId}/download`;
}
