// frontend/components/AuditedBillsList.test.tsx
import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen } from "@testing-library/react";
import * as billsApi from "../lib/bills";
import { AuditedBillsList } from "./AuditedBillsList";

afterEach(() => vi.restoreAllMocks());

describe("AuditedBillsList", () => {
  it("requests only audited bills and links each to its audit detail page", async () => {
    const spy = vi.spyOn(billsApi, "listBills").mockResolvedValue([
      { id: "b1", reference_month: "2026-01-01", total_amount: "100.00" } as any,
    ]);

    render(<AuditedBillsList />);

    expect(spy).toHaveBeenCalledWith("audited");
    expect(await screen.findByText("2026-01-01")).toBeInTheDocument();
    expect(screen.getByText("Ver auditoria").closest("a")).toHaveAttribute("href", "/bills/b1/audit");
  });
});
