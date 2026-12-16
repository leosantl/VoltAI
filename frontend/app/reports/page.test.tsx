// frontend/app/reports/page.test.tsx
import { describe, it, expect, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import * as reportsApi from "../../lib/reports";
import ReportsPage from "./page";

describe("ReportsPage", () => {
  it("renders the heading", async () => {
    vi.spyOn(reportsApi, "getExecutiveReport").mockResolvedValue({ lines: [] });
    render(<ReportsPage />);
    expect(screen.getByRole("heading", { name: /relatórios executivos/i })).toBeInTheDocument();
  });
});
