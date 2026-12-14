// frontend/components/BillReviewForm.test.tsx
import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import * as billsApi from "../lib/bills";
import { BillReviewForm } from "./BillReviewForm";

afterEach(() => vi.restoreAllMocks());

const baseBill = {
  id: "b1", organization_id: "o1", utility_account_id: "ua1", ingestion_batch_id: "batch1",
  reference_month: "2026-01-01", issue_date: "2026-01-10", due_date: null,
  total_amount: "100.00", total_consumption: "10.000", unit: "kWh",
  declared_tariff_modality: "convencional", tariff_id: null, status: "under_review",
  source_file_id: "f1", field_confidence: { total_amount: 0.6, tariff_id: 0.0 },
  confirmed_by_user_id: null, confirmed_at: null, line_items: [],
};

describe("BillReviewForm", () => {
  it("shows the confidence for each field and saves a correction", async () => {
    vi.spyOn(billsApi, "getBill").mockResolvedValue(baseBill);
    const updateSpy = vi.spyOn(billsApi, "updateBill").mockResolvedValue({
      ...baseBill, total_amount: "150.00", field_confidence: { total_amount: 1.0, tariff_id: 0.0 },
    });

    render(<BillReviewForm billId="b1" />);
    expect(await screen.findByText(/confiança: 0.6/)).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("Valor total"), { target: { value: "150.00" } });
    fireEvent.click(screen.getByRole("button", { name: "Salvar correção" }));

    await waitFor(() => expect(updateSpy).toHaveBeenCalledWith("b1", { total_amount: "150.00" }));
    expect(await screen.findByText(/confiança: 1/)).toBeInTheDocument();
  });

  it("shows the server error when confirm is rejected for low-confidence fields", async () => {
    vi.spyOn(billsApi, "getBill").mockResolvedValue(baseBill);
    vi.spyOn(billsApi, "confirmBill").mockRejectedValue(
      new Error("API request to /energy-bills/b1/confirm failed with 409: low confidence fields pending manual review: tariff_id")
    );

    render(<BillReviewForm billId="b1" />);
    await screen.findByText(/confiança: 0.6/);
    fireEvent.click(screen.getByRole("button", { name: "Confirmar fatura" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("tariff_id");
  });
});
