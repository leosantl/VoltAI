// frontend/app/meters/page.test.tsx
import { describe, it, expect, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import * as metersApi from "../../lib/meters";
import MetersPage from "./page";

describe("MetersPage", () => {
  it("renders the meters status list (tela 8)", async () => {
    vi.spyOn(metersApi, "listMeters").mockResolvedValue([]);
    render(<MetersPage />);
    await waitFor(() => expect(
      screen.getByRole("link", { name: "Importar leituras" })
    ).toBeInTheDocument());
  });
});
