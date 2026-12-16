// frontend/lib/featureFlags.test.ts
import { describe, it, expect, vi, afterEach } from "vitest";
import * as api from "./api";
import { getMyFeatureFlags } from "./featureFlags";

afterEach(() => vi.restoreAllMocks());

describe("featureFlags lib", () => {
  it("getMyFeatureFlags calls GET /feature-flags/me", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ flags: {} });
    await getMyFeatureFlags();
    expect(spy).toHaveBeenCalledWith("/feature-flags/me");
  });
});
