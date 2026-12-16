// frontend/app/admin/roles/page.test.tsx
import { describe, it, expect, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import * as rolesApi from "../../../lib/roles";
import RolesAdminPage from "./page";

describe("RolesAdminPage", () => {
  it("renders the heading", async () => {
    vi.spyOn(rolesApi, "listRoles").mockResolvedValue([]);
    render(<RolesAdminPage />);
    expect(screen.getByRole("heading", { name: /equipes e permissões/i })).toBeInTheDocument();
  });
});
