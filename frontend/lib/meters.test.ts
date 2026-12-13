// frontend/lib/meters.test.ts
import { describe, it, expect, vi, afterEach } from "vitest";
import * as api from "./api";
import {
  listMeters, getMeter, createMeter, updateMeter, listUtilityAccounts, createUtilityAccount,
} from "./meters";

afterEach(() => vi.restoreAllMocks());

describe("meters API functions", () => {
  it("createMeter posts to /meters", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ id: "m1" });
    await createMeter({ site_id: "s1", serial_number: "SN-1" });
    expect(spy).toHaveBeenCalledWith(
      "/meters", { method: "POST", json: { site_id: "s1", serial_number: "SN-1" } }
    );
  });

  it("listMeters gets /meters with optional site filter", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue([]);
    await listMeters("s1");
    expect(spy).toHaveBeenCalledWith("/meters?site_id=s1");
  });

  it("getMeter gets /meters/{id}", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ id: "m1" });
    await getMeter("m1");
    expect(spy).toHaveBeenCalledWith("/meters/m1");
  });

  it("updateMeter patches /meters/{id}", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ id: "m1" });
    await updateMeter("m1", { status: "inactive" });
    expect(spy).toHaveBeenCalledWith("/meters/m1", { method: "PATCH", json: { status: "inactive" } });
  });

  it("listUtilityAccounts gets /utility-accounts filtered by site", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue([]);
    await listUtilityAccounts("s1");
    expect(spy).toHaveBeenCalledWith("/utility-accounts?site_id=s1");
  });

  it("createUtilityAccount posts to /utility-accounts", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ id: "ua1" });
    await createUtilityAccount({ site_id: "s1", utility_provider_name: "Light", account_number: "1" });
    expect(spy).toHaveBeenCalledWith("/utility-accounts", {
      method: "POST", json: { site_id: "s1", utility_provider_name: "Light", account_number: "1" },
    });
  });
});
