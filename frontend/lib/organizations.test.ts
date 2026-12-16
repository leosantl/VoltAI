import { describe, it, expect, vi, afterEach } from "vitest";
import * as api from "./api";
import { getMyOrganization, patchMyOrganization } from "./organizations";

afterEach(() => vi.restoreAllMocks());

describe("organizations lib", () => {
  it("getMyOrganization calls GET /organizations/me", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ id: "o1" });
    await getMyOrganization();
    expect(spy).toHaveBeenCalledWith("/organizations/me");
  });

  it("patchMyOrganization sends timezone and retention_policy", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ id: "o1" });
    await patchMyOrganization({ timezone: "America/Recife", retentionPolicy: { months: 36 } });
    expect(spy).toHaveBeenCalledWith("/organizations/me", {
      method: "PATCH", json: { timezone: "America/Recife", retention_policy: { months: 36 } },
    });
  });
});
