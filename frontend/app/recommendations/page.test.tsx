// frontend/app/recommendations/page.test.tsx
import { describe, it, expect, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import * as recommendationsApi from "../../lib/recommendations";
import RecommendationsPage from "./page";

describe("RecommendationsPage", () => {
  it("renders the RecommendationsBoard component (tela 17)", async () => {
    vi.spyOn(recommendationsApi, "listRecommendations").mockResolvedValue({
      is_empty: true, recommendations: [],
    });
    render(<RecommendationsPage />);
    expect(await screen.findByText(/nenhuma recomendação/i)).toBeInTheDocument();
  });
});
