// frontend/app/bills/import/page.test.tsx
import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen } from "@testing-library/react";
import * as metersApi from "../../../lib/meters";
import ImportBillPage from "./page";

afterEach(() => vi.restoreAllMocks());

describe("ImportBillPage", () => {
  it("renders the heading and the import form", async () => {
    vi.spyOn(metersApi, "listUtilityAccounts").mockResolvedValue([]);
    render(<ImportBillPage />);
    expect(screen.getByText("Importação de faturas")).toBeInTheDocument();
    expect(await screen.findByLabelText("Arquivo da fatura")).toBeInTheDocument();
  });
});
