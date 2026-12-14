// frontend/components/ImportBillForm.test.tsx
import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import * as billsApi from "../lib/bills";
import * as metersApi from "../lib/meters";
import { ImportBillForm } from "./ImportBillForm";

afterEach(() => vi.restoreAllMocks());

describe("ImportBillForm", () => {
  it("submits the chosen utility account and file to importBill", async () => {
    vi.spyOn(metersApi, "listUtilityAccounts").mockResolvedValue([
      { id: "ua1", organization_id: "o1", site_id: "s1", utility_provider_name: "Prov",
        account_number: "A1", commodity: "electricity", status: "active" },
    ]);
    const importSpy = vi.spyOn(billsApi, "importBill").mockResolvedValue({
      id: "batch1", status: "imported", energy_bill_id: "bill1",
    });

    render(<ImportBillForm />);
    await screen.findByText("Prov — A1");
    fireEvent.change(screen.getByLabelText("Conta de concessionária"), { target: { value: "ua1" } });

    const file = new File(["x"], "bill.csv", { type: "text/csv" });
    const input = screen.getByLabelText("Arquivo da fatura") as HTMLInputElement;
    fireEvent.change(input, { target: { files: [file] } });
    fireEvent.click(screen.getByRole("button", { name: "Importar fatura" }));

    await waitFor(() => expect(importSpy).toHaveBeenCalledWith("ua1", file));
    expect(await screen.findByText(/status: imported/)).toBeInTheDocument();
  });
});
