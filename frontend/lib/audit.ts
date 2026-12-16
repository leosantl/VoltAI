import { apiFetch } from "./api";

export interface AuditLogEntry {
  id: string; organization_id: string | null; user_id: string | null; action: string;
  entity_type: string; entity_id: string; created_at: string;
}

export interface AuditLogFilters {
  userId?: string;
  entityType?: string;
  entityId?: string;
  start?: string;
  end?: string;
}

export function listAuditLogs(filters: AuditLogFilters): Promise<{ audit_logs: AuditLogEntry[] }> {
  const params = new URLSearchParams();
  if (filters.userId) params.set("user_id", filters.userId);
  if (filters.entityType) params.set("entity_type", filters.entityType);
  if (filters.entityId) params.set("entity_id", filters.entityId);
  if (filters.start) params.set("start", filters.start);
  if (filters.end) params.set("end", filters.end);
  const query = params.toString();
  return apiFetch(`/audit-logs${query ? `?${query}` : ""}`);
}
