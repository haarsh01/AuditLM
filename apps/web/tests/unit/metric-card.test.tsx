import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { MetricCard } from "@/components/metric-card";

describe("MetricCard", () => {
  it("renders a passing metric in the pass color", () => {
    render(<MetricCard label="exact_match" value="100%" status="pass" detail="6/6 cases" />);
    expect(screen.getByText("exact_match")).toBeInTheDocument();
    const value = screen.getByText("100%");
    expect(value.className).toContain("text-pass");
    expect(screen.getByText("6/6 cases")).toBeInTheDocument();
  });

  it("renders a failing metric in the block color", () => {
    render(<MetricCard label="tool_authorization" value="0%" status="block" />);
    expect(screen.getByText("0%").className).toContain("text-block");
  });

  it("defaults to neutral styling when no status is given", () => {
    render(<MetricCard label="Cases" value="3" />);
    expect(screen.getByText("3").className).toContain("text-foreground");
  });
});
