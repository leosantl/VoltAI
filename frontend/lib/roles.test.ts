// frontend/lib/roles.test.ts
import { describe, it, expect, vi, afterEach } from "vitest";
import * as api from "./api";
import { listRoles } from "./roles";

afterEach(() => vi.restoreAllMocks());

describe("roles lib", () => {
  it("listRoles calls GET /roles", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue([]);
    await listRoles();
    expect(spy).toHaveBeenCalledWith("/roles");
  });
});
