// frontend/app/action-plans/[id]/measurement/page.test.tsx
import { describe, it, expect, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import * as measurementsApi from "../../../../lib/measurements";
import MeasurementPage from "./page";

describe("MeasurementPage", () => {
  it("renders the MeasurementVerification component for the plan in the route params (tela 19)", async () => {
    vi.spyOn(measurementsApi, "getActionPlanMeasurement").mockResolvedValue({
      action_plan_id: "p1", baseline: null, savings_measurement: null,
    });
    render(await MeasurementPage({ params: Promise.resolve({ id: "p1" }) }));
    expect(await screen.findByText(/nenhuma baseline/i)).toBeInTheDocument();
  });
});
