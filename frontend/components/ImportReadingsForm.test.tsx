// frontend/components/ImportReadingsForm.test.tsx
import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import * as readingsApi from "../lib/readings";
import { ImportReadingsForm } from "./ImportReadingsForm";

afterEach(() => vi.restoreAllMocks());

describe("ImportReadingsForm", () => {
  it("submits the chosen file to importReadings and shows the batch summary", async () => {
    const importSpy = vi.spyOn(readingsApi, "importReadings").mockResolvedValue({
      id: "b1", status: "partially_failed", row_count: 1, error_count: 1,
    });

    render(<ImportReadingsForm />);
    const file = new File(["meter_serial_number,ts,value,unit,reading_type\n"], "r.csv",
                           { type: "text/csv" });
    const input = screen.getByLabelText("Arquivo de leituras") as HTMLInputElement;
    fireEvent.change(input, { target: { files: [file] } });
    fireEvent.click(screen.getByRole("button", { name: "Importar" }));

    await waitFor(() => expect(importSpy).toHaveBeenCalledWith(file));
    expect(await screen.findByText(/1 linha\(s\) importada\(s\)/)).toBeInTheDocument();
    expect(screen.getByText(/1 erro\(s\)/)).toBeInTheDocument();
  });
});
