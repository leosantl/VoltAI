// frontend/app/bills/review/[id]/page.test.tsx
import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen } from "@testing-library/react";
import * as billsApi from "../../../../lib/bills";
import BillReviewDetailPage from "./page";

afterEach(() => vi.restoreAllMocks());

describe("BillReviewDetailPage", () => {
  it("renders the review form for the given bill id param", async () => {
    vi.spyOn(billsApi, "getBill").mockResolvedValue({
      id: "b1", reference_month: "2026-01-01", status: "under_review",
      field_confidence: { total_amount: 1.0 }, total_amount: "100.00", total_consumption: "10",
      unit: "kWh", tariff_id: null, line_items: [],
    } as any);

    render(await BillReviewDetailPage({ params: Promise.resolve({ id: "b1" }) }));

    expect(await screen.findByText(/Revisão da fatura/)).toBeInTheDocument();
  });
});
