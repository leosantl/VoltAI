// frontend/lib/reports.test.ts
import { describe, it, expect, vi, afterEach } from "vitest";
import * as api from "./api";
import { getExecutiveReport, exportReport } from "./reports";

afterEach(() => vi.restoreAllMocks());

describe("reports lib", () => {
  it("getExecutiveReport calls GET /reports/executive", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ lines: [] });
    await getExecutiveReport();
    expect(spy).toHaveBeenCalledWith("/reports/executive");
  });

  it("exportReport posts to the export endpoint with the given format", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ id: "f1" });
    await exportReport("executive", "xlsx");
    expect(spy).toHaveBeenCalledWith("/reports/executive/export?format=xlsx", { method: "POST" });
  });
});
