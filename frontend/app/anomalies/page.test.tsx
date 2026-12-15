// frontend/app/anomalies/page.test.tsx
import { describe, it, expect, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import * as anomaliesApi from "../../lib/anomalies";
import AnomaliesPage from "./page";

describe("AnomaliesPage", () => {
  it("renders the AnomalyCentral component (tela 13)", async () => {
    vi.spyOn(anomaliesApi, "listAnomalies").mockResolvedValue({ is_empty: true, anomalies: [] });
    render(<AnomaliesPage />);
    expect(await screen.findByText(/nenhuma anomalia detectada/i)).toBeInTheDocument();
  });
});
