// frontend/lib/dashboard.test.ts
import { describe, it, expect, vi, afterEach } from "vitest";
import * as api from "./api";
import {
  getConsumptionDashboard, getEquipmentConsumptionDashboard, getSiteKpis, getPortfolio,
  getExecutiveDashboard,
} from "./dashboard";

afterEach(() => vi.restoreAllMocks());

describe("dashboard API client", () => {
  it("getConsumptionDashboard fetches the consumption route for a site", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({});
    await getConsumptionDashboard("s1");
    expect(spy).toHaveBeenCalledWith("/dashboard/consumption?site_id=s1");
  });

  it("getEquipmentConsumptionDashboard fetches the equipment sub-route for a site", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({});
    await getEquipmentConsumptionDashboard("s1");
    expect(spy).toHaveBeenCalledWith("/dashboard/consumption/equipment?site_id=s1");
  });

  it("getSiteKpis fetches the kpis route for a site", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({});
    await getSiteKpis("s1");
    expect(spy).toHaveBeenCalledWith("/dashboard/kpis?site_id=s1");
  });

  it("getPortfolio and getExecutiveDashboard fetch their own routes with no params", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({});
    await getPortfolio();
    expect(spy).toHaveBeenCalledWith("/dashboard/portfolio");
    await getExecutiveDashboard();
    expect(spy).toHaveBeenCalledWith("/dashboard/executive");
  });
});
