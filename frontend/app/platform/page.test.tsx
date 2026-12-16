import { describe, it, expect, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import * as platformApi from "../../lib/platform";
import PlatformPage from "./page";

describe("PlatformPage", () => {
  it("renders the heading", async () => {
    vi.spyOn(platformApi, "listPlatformOrganizations").mockResolvedValue({ organizations: [] });
    render(<PlatformPage />);
    expect(screen.getByRole("heading", { name: /administração global da voltai/i })).toBeInTheDocument();
  });
});
