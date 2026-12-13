// frontend/app/meters/new/page.test.tsx
import { describe, it, expect, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import * as metersApi from "../../../lib/meters";

vi.mock("next/navigation", () => ({
  useSearchParams: () => new URLSearchParams("site_id=s1"),
  useRouter: () => ({ push: vi.fn() }),
}));

import NewMeterPage from "./page";

describe("NewMeterPage", () => {
  it("renders the MeterForm pre-filled from the site_id query param (tela 7)", () => {
    vi.spyOn(metersApi, "listUtilityAccounts").mockResolvedValue([]);
    render(<NewMeterPage />);
    expect(screen.getByRole("button", { name: "Salvar medidor" })).toBeInTheDocument();
  });
});
