// frontend/app/forecasts/[siteId]/page.test.tsx
import { describe, it, expect, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import * as forecastsApi from "../../../lib/forecasts";
import ForecastsSitePage from "./page";

describe("ForecastsSitePage", () => {
  it("renders a ForecastChart for consumption, cost and demand", async () => {
    vi.spyOn(forecastsApi, "listForecasts").mockResolvedValue({ is_empty: true, forecasts: [] });

    render(await ForecastsSitePage({ params: Promise.resolve({ siteId: "s1" }) }));

    expect(await screen.findByText(/previsão de consumo/i)).toBeInTheDocument();
    expect(screen.getByText(/previsão de custo/i)).toBeInTheDocument();
    expect(screen.getByText(/previsão de demanda de pico/i)).toBeInTheDocument();
  });
});
