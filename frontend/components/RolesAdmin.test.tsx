// frontend/components/RolesAdmin.test.tsx
import { describe, it, expect, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import * as rolesApi from "../lib/roles";
import { RolesAdmin } from "./RolesAdmin";

describe("RolesAdmin", () => {
  it("lists each system role and its permissions, read-only", async () => {
    vi.spyOn(rolesApi, "listRoles").mockResolvedValue([
      { id: "r1", name: "org_admin", permissions: ["integrations.manage", "users.manage"] },
      { id: "r2", name: "facility_manager", permissions: ["users.view"] },
    ]);
    render(<RolesAdmin />);
    await waitFor(() => expect(screen.getByText("org_admin")).toBeInTheDocument());
    expect(screen.getByText("integrations.manage")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /criar papel/i })).not.toBeInTheDocument();
  });
});
