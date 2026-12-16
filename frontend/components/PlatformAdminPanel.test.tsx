import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import * as platformApi from "../lib/platform";
import { PlatformAdminPanel } from "./PlatformAdminPanel";

afterEach(() => vi.restoreAllMocks());

describe("PlatformAdminPanel", () => {
  it("lists organizations and toggling a flag calls setFeatureFlag", async () => {
    vi.spyOn(platformApi, "listPlatformOrganizations").mockResolvedValue({
      organizations: [{ id: "o1", name: "Cliente A", status: "active", is_platform: false }],
    });
    vi.spyOn(platformApi, "getFeatureFlagsForOrganization").mockResolvedValue({
      flags: [{ module_key: "m8_iot_integration_hub", enabled: true }],
    });
    const setSpy = vi.spyOn(platformApi, "setFeatureFlag").mockResolvedValue({
      organization_id: "o1", module_key: "m8_iot_integration_hub", enabled: false,
    });
    render(<PlatformAdminPanel />);
    await waitFor(() => expect(screen.getByText("Cliente A")).toBeInTheDocument());
    fireEvent.click(screen.getByText("Cliente A"));
    await waitFor(() => expect(screen.getByLabelText("m8_iot_integration_hub")).toBeInTheDocument());
    fireEvent.click(screen.getByLabelText("m8_iot_integration_hub"));
    await waitFor(() => expect(setSpy).toHaveBeenCalledWith({
      organizationId: "o1", moduleKey: "m8_iot_integration_hub", enabled: false,
    }));
  });

  it("shows an access-denied state and no platform controls when the session lacks platform permissions", async () => {
    vi.spyOn(platformApi, "listPlatformOrganizations").mockRejectedValue(
      new Error("API request to /platform/organizations failed with 403: missing permission: platform.read"),
    );
    render(<PlatformAdminPanel />);
    await waitFor(() => expect(screen.getByText(/acesso restrito/i)).toBeInTheDocument());
    expect(screen.queryByText("Organizações")).not.toBeInTheDocument();
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
  });
});
