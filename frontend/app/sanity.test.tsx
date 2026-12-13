import { describe, it, expect } from "vitest";
import { render, screen } from "@testing-library/react";
import Home from "./page";

describe("sanity", () => {
  it("renders the placeholder home page", () => {
    render(<Home />);
    expect(screen.getByText("VoltAI Enterprise")).toBeInTheDocument();
  });
});
