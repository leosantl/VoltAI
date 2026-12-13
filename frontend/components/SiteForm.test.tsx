// frontend/components/SiteForm.test.tsx
import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import * as sitesApi from "../lib/sites";
import { SiteForm } from "./SiteForm";

afterEach(() => vi.restoreAllMocks());

describe("SiteForm", () => {
  it("submits name and area_m2 to createSite and calls onCreated", async () => {
    const createSpy = vi.spyOn(sitesApi, "createSite").mockResolvedValue({
      id: "s1", organization_id: "o1", region_id: null, name: "Loja", type: "retail",
      address: null, area_m2: "100", authorized_demand_kw: null, status: "active",
    });
    vi.spyOn(sitesApi, "listRegions").mockResolvedValue([]);
    const onCreated = vi.fn();

    render(<SiteForm onCreated={onCreated} />);

    fireEvent.change(screen.getByLabelText("Nome"), { target: { value: "Loja" } });
    fireEvent.change(screen.getByLabelText("Área (m²)"), { target: { value: "100" } });
    fireEvent.click(screen.getByRole("button", { name: "Salvar unidade" }));

    await waitFor(() => expect(createSpy).toHaveBeenCalledWith(
      expect.objectContaining({ name: "Loja", area_m2: 100 })
    ));
    expect(onCreated).toHaveBeenCalledWith(expect.objectContaining({ id: "s1" }));
  });

  it("shows a validation message and does not call createSite when area_m2 is not positive", async () => {
    const createSpy = vi.spyOn(sitesApi, "createSite");
    vi.spyOn(sitesApi, "listRegions").mockResolvedValue([]);

    render(<SiteForm onCreated={vi.fn()} />);
    fireEvent.change(screen.getByLabelText("Nome"), { target: { value: "Loja" } });
    fireEvent.change(screen.getByLabelText("Área (m²)"), { target: { value: "0" } });
    fireEvent.click(screen.getByRole("button", { name: "Salvar unidade" }));

    expect(await screen.findByText("Área deve ser maior que zero")).toBeInTheDocument();
    expect(createSpy).not.toHaveBeenCalled();
  });
});
