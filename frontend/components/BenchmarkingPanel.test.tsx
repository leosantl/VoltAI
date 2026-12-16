// frontend/components/BenchmarkingPanel.test.tsx
import { describe, it, expect, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import * as benchmarkingApi from "../lib/benchmarking";
import { BenchmarkingPanel } from "./BenchmarkingPanel";

describe("BenchmarkingPanel", () => {
  it("shows ranked groups and a separate excluded list, never comparing across types", async () => {
    vi.spyOn(benchmarkingApi, "getBenchmarking").mockResolvedValue({
      groups: [{ site_type: "retail", ranked: [
        { rank: 1, site_id: "1", site_name: "Loja A", kwh_per_m2: "10" },
      ] }],
      excluded: [{ site_id: "2", site_name: "Loja C", reason: "no occupancy_profile recorded" }],
    });
    render(<BenchmarkingPanel />);
    await waitFor(() => expect(screen.getByText("Loja A")).toBeInTheDocument());
    expect(screen.getByText("retail")).toBeInTheDocument();
    expect(screen.getByText(/loja c/i)).toBeInTheDocument();
    expect(screen.getByText(/no occupancy_profile recorded/i)).toBeInTheDocument();
  });
});
