// frontend/app/admin/users/page.test.tsx
import { describe, it, expect, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import * as membershipsApi from "../../../lib/memberships";
import UsersAdminPage from "./page";

describe("UsersAdminPage", () => {
  it("renders the heading", async () => {
    vi.spyOn(membershipsApi, "listMemberships").mockResolvedValue([]);
    render(<UsersAdminPage />);
    expect(screen.getByRole("heading", { name: /gestão de usuários/i })).toBeInTheDocument();
  });
});
