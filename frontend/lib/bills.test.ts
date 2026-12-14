// frontend/lib/bills.test.ts
import { describe, it, expect, vi, afterEach } from "vitest";
import * as api from "./api";
import { importBill, listBills, getBill, updateBill, confirmBill, getBillComparison,
         getBillAuditHistory } from "./bills";

afterEach(() => vi.restoreAllMocks());

describe("bills API client", () => {
  it("listBills appends a status query param only when provided", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue([]);
    await listBills();
    expect(spy).toHaveBeenCalledWith("/energy-bills");
    await listBills("audited");
    expect(spy).toHaveBeenCalledWith("/energy-bills?status=audited");
  });

  it("getBill fetches a single bill by id", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ id: "b1" });
    await getBill("b1");
    expect(spy).toHaveBeenCalledWith("/energy-bills/b1");
  });

  it("importBill posts multipart form data with utility_account_id and file", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ id: "batch1", status: "imported" });
    const file = new File(["x"], "bill.csv", { type: "text/csv" });
    await importBill("ua1", file);
    expect(spy).toHaveBeenCalledWith("/energy-bills/import", expect.objectContaining({
      method: "POST",
    }));
    const body = spy.mock.calls[0][1]?.body as FormData;
    expect(body.get("utility_account_id")).toBe("ua1");
    expect(body.get("file")).toBe(file);
  });

  it("updateBill PATCHes the given fields", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ id: "b1" });
    await updateBill("b1", { total_amount: "150.00" });
    expect(spy).toHaveBeenCalledWith("/energy-bills/b1", {
      method: "PATCH", json: { total_amount: "150.00" },
    });
  });

  it("confirmBill POSTs to the confirm sub-route", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ id: "b1", status: "audited" });
    await confirmBill("b1");
    expect(spy).toHaveBeenCalledWith("/energy-bills/b1/confirm", { method: "POST" });
  });

  it("getBillComparison and getBillAuditHistory fetch their sub-routes", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({});
    await getBillComparison("b1");
    expect(spy).toHaveBeenCalledWith("/energy-bills/b1/comparison");
    await getBillAuditHistory("b1");
    expect(spy).toHaveBeenCalledWith("/energy-bills/b1/audit-history");
  });
});
