// frontend/lib/integrations.test.ts
import { describe, it, expect, vi, afterEach } from "vitest";
import * as api from "./api";
import {
  listIntegrations, getIntegration, createIntegration, testIntegrationConnection,
  activateIntegration,
} from "./integrations";

afterEach(() => vi.restoreAllMocks());

describe("integrations API client", () => {
  it("listIntegrations gets /integrations", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ is_empty: true, integrations: [] });
    await listIntegrations();
    expect(spy).toHaveBeenCalledWith("/integrations");
  });

  it("getIntegration gets /integrations/{id}", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ id: "i1" });
    await getIntegration("i1");
    expect(spy).toHaveBeenCalledWith("/integrations/i1");
  });

  it("createIntegration posts type/name/config/credential_ref to /integrations", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ id: "i1" });
    await createIntegration({
      type: "modbus_tcp", name: "Gateway Subestação A", credential_ref: "vault://gw-a",
    });
    expect(spy).toHaveBeenCalledWith("/integrations", {
      method: "POST",
      json: { type: "modbus_tcp", name: "Gateway Subestação A", credential_ref: "vault://gw-a" },
    });
  });

  it("testIntegrationConnection posts to /integrations/{id}/test-connection", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({
      status: "healthy", error_code: null, message: "",
    });
    await testIntegrationConnection("i1");
    expect(spy).toHaveBeenCalledWith("/integrations/i1/test-connection", { method: "POST" });
  });

  it("activateIntegration patches /integrations/{id}/activate", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ id: "i1", status: "active" });
    await activateIntegration("i1");
    expect(spy).toHaveBeenCalledWith("/integrations/i1/activate", { method: "PATCH" });
  });
});
