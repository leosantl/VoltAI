// frontend/components/ReportViewer.test.tsx
import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import * as reportsApi from "../lib/reports";
import { ReportViewer } from "./ReportViewer";

afterEach(() => vi.restoreAllMocks());

describe("ReportViewer", () => {
  it("shows every line with its traceable source", async () => {
    vi.spyOn(reportsApi, "getExecutiveReport").mockResolvedValue({
      lines: [{ label: "Custo -- Loja A", value: "1000.00", unit: "BRL",
                source_table: "energy_bills", source_ids: ["b1"] }],
    });
    render(<ReportViewer reportType="executive" />);
    await waitFor(() => expect(screen.getByText("Custo -- Loja A")).toBeInTheDocument());
    expect(screen.getByText(/energy_bills/)).toBeInTheDocument();
    expect(screen.getByText(/b1/)).toBeInTheDocument();
  });

  it("clicking an export format button calls exportReport", async () => {
    vi.spyOn(reportsApi, "getExecutiveReport").mockResolvedValue({ lines: [] });
    const exportSpy = vi.spyOn(reportsApi, "exportReport").mockResolvedValue({ id: "f1" });
    render(<ReportViewer reportType="executive" />);
    fireEvent.click(screen.getByRole("button", { name: "CSV" }));
    await waitFor(() => expect(exportSpy).toHaveBeenCalledWith("executive", "csv"));
  });
});
