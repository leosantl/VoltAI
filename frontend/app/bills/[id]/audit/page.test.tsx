import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen } from "@testing-library/react";
import * as billsApi from "../../../../lib/bills";
import BillAuditPage from "./page";

afterEach(() => vi.restoreAllMocks());

describe("BillAuditPage", () => {
  it("renders the audit detail for the given bill id param", async () => {
    vi.spyOn(billsApi, "getBill").mockResolvedValue({
      id: "b1", reference_month: "2026-02-01", status: "audited", unit: "kWh",
    } as any);
    vi.spyOn(billsApi, "getBillComparison").mockResolvedValue({
      bill_id: "b1", inconsistencies: [], previous_bills: [],
    });
    vi.spyOn(billsApi, "getBillAuditHistory").mockResolvedValue([]);

    render(await BillAuditPage({ params: Promise.resolve({ id: "b1" }) }));

    expect(await screen.findByText(/Auditoria da fatura/)).toBeInTheDocument();
  });
});
