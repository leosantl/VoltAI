// frontend/lib/readings.test.ts
import { describe, it, expect, vi, afterEach } from "vitest";
import * as api from "./api";
import { listReadings, importReadings, getBatch } from "./readings";

afterEach(() => vi.restoreAllMocks());

describe("readings API functions", () => {
  it("listReadings gets /meters/{id}/readings", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue([]);
    await listReadings("m1");
    expect(spy).toHaveBeenCalledWith("/meters/m1/readings");
  });

  it("getBatch gets /ingestion-batches/{id}", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ id: "b1" });
    await getBatch("b1");
    expect(spy).toHaveBeenCalledWith("/ingestion-batches/b1");
  });

  it("importReadings posts multipart form data to /meters/import-readings", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ id: "b1", status: "succeeded" });
    const file = new File(["a,b\n"], "r.csv", { type: "text/csv" });
    await importReadings(file);
    expect(spy).toHaveBeenCalledWith(
      "/meters/import-readings",
      expect.objectContaining({ method: "POST", body: expect.any(FormData) })
    );
  });
});
