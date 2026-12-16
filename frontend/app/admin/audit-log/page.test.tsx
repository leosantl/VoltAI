import { describe, it, expect, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import * as auditApi from "../../../lib/audit";
import AuditLogPage from "./page";

describe("AuditLogPage", () => {
  it("renders the heading", async () => {
    vi.spyOn(auditApi, "listAuditLogs").mockResolvedValue({ audit_logs: [] });
    render(<AuditLogPage />);
    expect(screen.getByRole("heading", { name: /auditoria e histórico de atividades/i })).toBeInTheDocument();
  });
});
