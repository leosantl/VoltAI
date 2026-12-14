// frontend/components/BillAuditDetail.test.tsx
import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen } from "@testing-library/react";
import * as billsApi from "../lib/bills";
import { BillAuditDetail } from "./BillAuditDetail";

afterEach(() => vi.restoreAllMocks());

const auditedBill = {
  id: "b1", reference_month: "2026-02-01", status: "audited", unit: "kWh",
  total_amount: "100.00", total_consumption: "10", tariff_id: "t1", line_items: [],
} as any;

describe("BillAuditDetail", () => {
  it("shows each inconsistency with the rule it violates and lists previous bills", async () => {
    vi.spyOn(billsApi, "getBill").mockResolvedValue(auditedBill);
    vi.spyOn(billsApi, "getBillComparison").mockResolvedValue({
      bill_id: "b1",
      inconsistencies: [{ rule: "tariff_mismatch", message: "Tarifa aplicada diverge." }],
      previous_bills: [{ id: "b0", reference_month: "2026-01-01", total_amount: "90.00",
                          total_consumption: "9" }],
    });
    vi.spyOn(billsApi, "getBillAuditHistory").mockResolvedValue([
      { id: "a1", action: "create", user_id: "u1", before: null, after: {}, created_at: "2026-02-10T00:00:00Z" },
    ]);

    render(<BillAuditDetail billId="b1" />);

    expect(await screen.findByText(/tariff_mismatch/)).toBeInTheDocument();
    expect(screen.getByText(/Tarifa aplicada diverge\./)).toBeInTheDocument();
    expect(screen.getByText(/2026-01-01/)).toBeInTheDocument();
    expect(screen.getByText(/create/)).toBeInTheDocument();
  });

  it("shows a reassuring message when there are no inconsistencies", async () => {
    vi.spyOn(billsApi, "getBill").mockResolvedValue(auditedBill);
    vi.spyOn(billsApi, "getBillComparison").mockResolvedValue({
      bill_id: "b1", inconsistencies: [], previous_bills: [],
    });
    vi.spyOn(billsApi, "getBillAuditHistory").mockResolvedValue([]);

    render(<BillAuditDetail billId="b1" />);

    expect(await screen.findByText("Nenhuma inconsistência encontrada.")).toBeInTheDocument();
  });
});
