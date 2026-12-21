// frontend/app/forecasts/[siteId]/scenarios/page.test.tsx
import { describe, it, expect, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import * as forecastsApi from "../../../../lib/forecasts";
import ForecastScenariosPage from "./page";

describe("ForecastScenariosPage", () => {
  it("renders the ScenarioSimulator component (tela 16)", async () => {
    vi.spyOn(forecastsApi, "listForecasts").mockResolvedValue({ is_empty: true, forecasts: [] });
    render(await ForecastScenariosPage({ params: Promise.resolve({ siteId: "s1" }) }));
    expect(await screen.findByText(/simulação de cenários/i)).toBeInTheDocument();
  });
});
