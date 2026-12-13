// frontend/lib/sites.test.ts
import { describe, it, expect, vi, afterEach } from "vitest";
import * as api from "./api";
import { listSites, getSite, createSite, updateSite, listRegions, createRegion } from "./sites";

afterEach(() => vi.restoreAllMocks());

describe("sites API functions", () => {
  it("createSite posts to /sites", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ id: "1" });
    await createSite({ name: "A", area_m2: 10 });
    expect(spy).toHaveBeenCalledWith("/sites", { method: "POST", json: { name: "A", area_m2: 10 } });
  });

  it("listSites gets /sites with optional region filter", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue([]);
    await listSites("region-1");
    expect(spy).toHaveBeenCalledWith("/sites?region_id=region-1");
  });

  it("getSite gets /sites/{id}", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ id: "1" });
    await getSite("1");
    expect(spy).toHaveBeenCalledWith("/sites/1");
  });

  it("updateSite patches /sites/{id}", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ id: "1" });
    await updateSite("1", { status: "inactive" });
    expect(spy).toHaveBeenCalledWith("/sites/1", { method: "PATCH", json: { status: "inactive" } });
  });

  it("listRegions gets /regions", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue([]);
    await listRegions();
    expect(spy).toHaveBeenCalledWith("/regions");
  });

  it("createRegion posts to /regions", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ id: "r1" });
    await createRegion({ name: "North" });
    expect(spy).toHaveBeenCalledWith("/regions", { method: "POST", json: { name: "North" } });
  });
});
