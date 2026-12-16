import { describe, it, expect, vi, afterEach } from "vitest";
import * as api from "./api";
import { listAuditLogs } from "./audit";

afterEach(() => vi.restoreAllMocks());

describe("audit lib", () => {
  it("listAuditLogs builds a query string from the given filters", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ audit_logs: [] });
    await listAuditLogs({ entityType: "sites", start: "2026-01-01" });
    expect(spy).toHaveBeenCalledWith("/audit-logs?entity_type=sites&start=2026-01-01");
  });

  it("listAuditLogs with no filters calls the bare endpoint", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ audit_logs: [] });
    await listAuditLogs({});
    expect(spy).toHaveBeenCalledWith("/audit-logs");
  });
});
