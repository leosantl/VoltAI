// frontend/lib/readings.ts
import { apiFetch } from "./api";

export interface Reading {
  id: string;
  ts: string;
  value: string;
  unit: string;
  quality: string;
}

export interface IngestionBatchResult {
  id: string;
  status: string;
  row_count?: number;
  error_count?: number;
  error_summary?: string | null;
  data_source_id?: string;
}

export function listReadings(meterId: string): Promise<Reading[]> {
  return apiFetch<Reading[]>(`/meters/${meterId}/readings`);
}

export function getBatch(batchId: string): Promise<IngestionBatchResult> {
  return apiFetch<IngestionBatchResult>(`/ingestion-batches/${batchId}`);
}

export function importReadings(file: File): Promise<IngestionBatchResult> {
  const formData = new FormData();
  formData.append("file", file);
  return apiFetch<IngestionBatchResult>("/meters/import-readings", {
    method: "POST",
    body: formData,
  });
}
