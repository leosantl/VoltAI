// frontend/components/BillsReviewQueue.test.tsx
import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen } from "@testing-library/react";
import * as billsApi from "../lib/bills";
import { BillsReviewQueue } from "./BillsReviewQueue";

afterEach(() => vi.restoreAllMocks());

describe("BillsReviewQueue", () => {
  it("lists only bills whose status is not yet audited, with a link to review each one", async () => {
    vi.spyOn(billsApi, "listBills").mockResolvedValue([
      { id: "b1", reference_month: "2026-01-01", status: "under_review" } as any,
      { id: "b2", reference_month: "2026-02-01", status: "imported" } as any,
      { id: "b3", reference_month: "2025-12-01", status: "audited" } as any,
    ]);

    render(<BillsReviewQueue />);

    expect(await screen.findByText("2026-01-01")).toBeInTheDocument();
    expect(screen.getByText("2026-02-01")).toBeInTheDocument();
    expect(screen.queryByText("2025-12-01")).not.toBeInTheDocument();
    expect(screen.getAllByText("Revisar")).toHaveLength(2);
  });
});
