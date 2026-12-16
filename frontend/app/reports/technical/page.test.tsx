// frontend/app/reports/technical/page.test.tsx
import { describe, it, expect, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import * as reportsApi from "../../../lib/reports";
import TechnicalReportPage from "./page";

describe("TechnicalReportPage", () => {
  it("renders the heading", async () => {
    vi.spyOn(reportsApi, "getTechnicalReport").mockResolvedValue({ lines: [] });
    render(<TechnicalReportPage />);
    expect(screen.getByRole("heading", { name: /relatório técnico.*auditoria/i })).toBeInTheDocument();
  });
});
