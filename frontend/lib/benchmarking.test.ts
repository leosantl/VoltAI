// frontend/lib/benchmarking.test.ts
import { describe, it, expect, vi, afterEach } from "vitest";
import * as api from "./api";
import { getBenchmarking } from "./benchmarking";

afterEach(() => vi.restoreAllMocks());

describe("benchmarking lib", () => {
  it("getBenchmarking calls GET /benchmarking", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ groups: [], excluded: [] });
    await getBenchmarking();
    expect(spy).toHaveBeenCalledWith("/benchmarking");
  });
});
