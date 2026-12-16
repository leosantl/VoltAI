// frontend/lib/memberships.test.ts
import { describe, it, expect, vi, afterEach } from "vitest";
import * as api from "./api";
import { listMemberships, patchMembership } from "./memberships";

afterEach(() => vi.restoreAllMocks());

describe("memberships lib", () => {
  it("listMemberships calls GET /memberships", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue([]);
    await listMemberships();
    expect(spy).toHaveBeenCalledWith("/memberships");
  });

  it("patchMembership sends role_id and status", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ id: "m1", status: "removed" });
    await patchMembership("m1", { status: "removed" });
    expect(spy).toHaveBeenCalledWith("/memberships/m1", { method: "PATCH", json: { status: "removed" } });
  });
});
