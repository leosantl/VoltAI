// frontend/components/MeasurementVerification.test.tsx
import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import * as measurementsApi from "../lib/measurements";
import { MeasurementVerification } from "./MeasurementVerification";

afterEach(() => vi.restoreAllMocks());

const BASELINE = {
  id: "b1", organization_id: "o1", site_id: "s1", action_plan_id: "p1", method: "IPMVP_A",
  period_start: "2026-09-01", period_end: "2026-12-01", baseline_consumption: "3000.000",
  unit: "kWh", computed_at: "2026-12-01T00:00:00Z", created_at: "2026-12-01T00:00:00Z",
};

const ESTIMATED_MEASUREMENT = {
  id: "m1", organization_id: "o1", action_plan_id: "p1", baseline_id: "b1", method: "IPMVP_A",
  period_start: "2026-12-01", period_end: "2027-03-01", baseline_consumption: "3000.000",
  adjusted_baseline_consumption: null, adjustment_label: "não ajustado",
  actual_consumption: "2400.000", estimated_savings: "600.000", verified_savings: null,
  savings_type: "estimated" as const, adjustment_factors: {}, evidence_file_ids: [],
  created_at: "2027-01-01T00:00:00Z", updated_at: "2027-01-01T00:00:00Z",
};

describe("MeasurementVerification", () => {
  it("renders the baseline, the adjustment label, and estimated savings side by side", async () => {
    vi.spyOn(measurementsApi, "getActionPlanMeasurement").mockResolvedValue({
      action_plan_id: "p1", baseline: BASELINE, savings_measurement: ESTIMATED_MEASUREMENT,
    });
    render(<MeasurementVerification actionPlanId="p1" />);

    await waitFor(() => expect(screen.getByText("3000.000")).toBeInTheDocument());
    expect(screen.getByText("não ajustado")).toBeInTheDocument();
    expect(screen.getByText(/estimado, não confirmado/i)).toBeInTheDocument();
    expect(screen.getByText("600.000")).toBeInTheDocument();
    // Never a single summed number: estimated and verified are rendered as two distinct labels.
    expect(screen.queryByText(/^verificad/i)).not.toBeInTheDocument();
  });

  it("renders the verified figure (never summed with estimated) once savings_type is verified", async () => {
    vi.spyOn(measurementsApi, "getActionPlanMeasurement").mockResolvedValue({
      action_plan_id: "p1", baseline: BASELINE,
      savings_measurement: {
        ...ESTIMATED_MEASUREMENT, savings_type: "verified", verified_savings: "600.000",
      },
    });
    render(<MeasurementVerification actionPlanId="p1" />);

    await waitFor(() => expect(screen.getByText(/verificad/i)).toBeInTheDocument());
    expect(screen.getAllByText("600.000")).toHaveLength(2); // estimated AND verified, both shown
  });

  it("shows empty-state messaging when no baseline or measurement exists yet", async () => {
    vi.spyOn(measurementsApi, "getActionPlanMeasurement").mockResolvedValue({
      action_plan_id: "p1", baseline: null, savings_measurement: null,
    });
    render(<MeasurementVerification actionPlanId="p1" />);
    expect(await screen.findByText(/nenhuma baseline/i)).toBeInTheDocument();
  });

  it("registering a baseline calls the API and refreshes the view", async () => {
    vi.spyOn(measurementsApi, "getActionPlanMeasurement").mockResolvedValue({
      action_plan_id: "p1", baseline: null, savings_measurement: null,
    });
    const createSpy = vi.spyOn(measurementsApi, "createBaseline").mockResolvedValue(BASELINE);
    render(<MeasurementVerification actionPlanId="p1" />);

    await waitFor(() => expect(screen.getByText(/nenhuma baseline/i)).toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: /registrar nova baseline/i }));

    await waitFor(() => expect(createSpy).toHaveBeenCalledWith("p1"));
  });
});
