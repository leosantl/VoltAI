// frontend/components/RecommendationsBoard.test.tsx
import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import * as recommendationsApi from "../lib/recommendations";
import { RecommendationsBoard } from "./RecommendationsBoard";

afterEach(() => vi.restoreAllMocks());

const RECO = {
  id: "r1", organization_id: "o1", site_id: "s1", anomaly_id: null,
  title: "Trocar lampadas", description: null, estimated_savings_amount: "2500.00",
  estimated_savings_kwh: "1800.000", confidence: "0.8000", priority_score: "40.000",
  status: "proposed", owner_user_id: null,
};

describe("RecommendationsBoard", () => {
  it("lists recommendations sorted by priority (as returned by the API)", async () => {
    vi.spyOn(recommendationsApi, "listRecommendations").mockResolvedValue({
      is_empty: false, recommendations: [RECO],
    });
    render(<RecommendationsBoard />);
    await waitFor(() => expect(screen.getByText("Trocar lampadas")).toBeInTheDocument());
    expect(screen.getByText("40.000")).toBeInTheDocument();
  });

  it("shows an empty-state message when there are no recommendations yet", async () => {
    vi.spyOn(recommendationsApi, "listRecommendations").mockResolvedValue({
      is_empty: true, recommendations: [],
    });
    render(<RecommendationsBoard />);
    expect(await screen.findByText(/nenhuma recomendação/i)).toBeInTheDocument();
  });

  it("approving a proposed recommendation calls the API and refreshes the row", async () => {
    vi.spyOn(recommendationsApi, "listRecommendations").mockResolvedValue({
      is_empty: false, recommendations: [RECO],
    });
    const approveSpy = vi.spyOn(recommendationsApi, "approveRecommendation")
      .mockResolvedValue({ ...RECO, status: "approved" });

    render(<RecommendationsBoard />);
    await waitFor(() => expect(screen.getByText("Trocar lampadas")).toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: /aprovar/i }));

    await waitFor(() => expect(approveSpy).toHaveBeenCalledWith("r1"));
    expect(await screen.findByText("approved")).toBeInTheDocument();
  });

  it("rejecting a proposed recommendation calls the API", async () => {
    vi.spyOn(recommendationsApi, "listRecommendations").mockResolvedValue({
      is_empty: false, recommendations: [RECO],
    });
    const rejectSpy = vi.spyOn(recommendationsApi, "rejectRecommendation")
      .mockResolvedValue({ ...RECO, status: "rejected" });

    render(<RecommendationsBoard />);
    await waitFor(() => expect(screen.getByText("Trocar lampadas")).toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: /rejeitar/i }));

    await waitFor(() => expect(rejectSpy).toHaveBeenCalledWith("r1"));
  });
});
