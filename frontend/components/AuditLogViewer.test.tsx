import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import * as auditApi from "../lib/audit";
import { AuditLogViewer } from "./AuditLogViewer";

afterEach(() => vi.restoreAllMocks());

describe("AuditLogViewer", () => {
  it("lists audit entries and re-queries when a filter changes", async () => {
    const spy = vi.spyOn(auditApi, "listAuditLogs")
      .mockResolvedValueOnce({ audit_logs: [{ id: "l1", organization_id: "o1", user_id: "u1",
        action: "create", entity_type: "sites", entity_id: "s1", created_at: "2026-01-01T00:00:00Z" }] })
      .mockResolvedValueOnce({ audit_logs: [] });
    render(<AuditLogViewer />);
    await waitFor(() => expect(screen.getByText("sites")).toBeInTheDocument());
    fireEvent.change(screen.getByLabelText(/entidade/i), { target: { value: "meters" } });
    await waitFor(() => expect(spy).toHaveBeenLastCalledWith(
      expect.objectContaining({ entityType: "meters" })));
  });
});
