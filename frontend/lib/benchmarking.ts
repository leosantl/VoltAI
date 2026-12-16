// frontend/lib/benchmarking.ts
import { apiFetch } from "./api";

export interface RankedBenchmarkEntry {
  rank: number; site_id: string; site_name: string; kwh_per_m2: string;
}

export interface BenchmarkGroup {
  site_type: string;
  ranked: RankedBenchmarkEntry[];
}

export interface ExcludedBenchmarkSite {
  site_id: string; site_name: string; reason: string;
}

export function getBenchmarking(): Promise<{ groups: BenchmarkGroup[]; excluded: ExcludedBenchmarkSite[] }> {
  return apiFetch("/benchmarking");
}
