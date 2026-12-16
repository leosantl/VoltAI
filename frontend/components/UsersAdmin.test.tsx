// frontend/components/UsersAdmin.test.tsx
import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import * as membershipsApi from "../lib/memberships";
import { UsersAdmin } from "./UsersAdmin";

afterEach(() => vi.restoreAllMocks());

const ROW = {
  id: "m1", user_id: "u1", user_email: "ana@demo.local", user_full_name: "Ana",
  role_id: "r-fm", role_name: "facility_manager", status: "active",
};

describe("UsersAdmin", () => {
  it("lists each user's email and role", async () => {
    vi.spyOn(membershipsApi, "listMemberships").mockResolvedValue([ROW]);
    render(<UsersAdmin />);
    await waitFor(() => expect(screen.getByText("ana@demo.local")).toBeInTheDocument());
    expect(screen.getByText("facility_manager")).toBeInTheDocument();
  });

  it("deactivating a user calls PATCH with status=removed and refreshes", async () => {
    vi.spyOn(membershipsApi, "listMemberships")
      .mockResolvedValueOnce([ROW])
      .mockResolvedValueOnce([{ ...ROW, status: "removed" }]);
    const patchSpy = vi.spyOn(membershipsApi, "patchMembership").mockResolvedValue({
      ...ROW, status: "removed",
    });
    render(<UsersAdmin />);
    await waitFor(() => expect(screen.getByText("ana@demo.local")).toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: "Desativar" }));
    await waitFor(() => expect(patchSpy).toHaveBeenCalledWith("m1", { status: "removed" }));
    await waitFor(() => expect(screen.getByText("removed")).toBeInTheDocument());
  });
});
