import { describe, it, expect, vi, afterEach } from "vitest";
import * as api from "./api";
import { listPlatformOrganizations, getFeatureFlagsForOrganization, setFeatureFlag } from "./platform";

afterEach(() => vi.restoreAllMocks());

describe("platform lib", () => {
  it("listPlatformOrganizations calls GET /platform/organizations", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ organizations: [] });
    await listPlatformOrganizations();
    expect(spy).toHaveBeenCalledWith("/platform/organizations");
  });

  it("getFeatureFlagsForOrganization passes organization_id as a query param", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ flags: [] });
    await getFeatureFlagsForOrganization("o1");
    expect(spy).toHaveBeenCalledWith("/platform/feature-flags?organization_id=o1");
  });

  it("setFeatureFlag PATCHes the flag", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ organization_id: "o1", module_key: "m8_iot_integration_hub", enabled: false });
    await setFeatureFlag({ organizationId: "o1", moduleKey: "m8_iot_integration_hub", enabled: false });
    expect(spy).toHaveBeenCalledWith("/platform/feature-flags", {
      method: "PATCH",
      json: { organization_id: "o1", module_key: "m8_iot_integration_hub", enabled: false },
    });
  });
});
