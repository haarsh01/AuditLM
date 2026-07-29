import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { VerdictBadge } from "@/components/verdict-badge";
import type { Decision } from "@/lib/types";

describe("VerdictBadge", () => {
  it.each<[Decision, string]>([
    ["PASS", "PASS"],
    ["WARN", "WARN"],
    ["BLOCK", "BLOCK"],
    ["INSUFFICIENT_EVIDENCE", "INSUFFICIENT EVIDENCE"],
  ])("renders the %s decision with its label", (decision, label) => {
    render(<VerdictBadge decision={decision} />);
    expect(screen.getByText(label)).toBeInTheDocument();
  });

  it("gives BLOCK and INSUFFICIENT_EVIDENCE visually distinct treatments", () => {
    const { container: blockContainer } = render(<VerdictBadge decision="BLOCK" />);
    const { container: warnContainer } = render(
      <VerdictBadge decision="INSUFFICIENT_EVIDENCE" />
    );
    expect(blockContainer.querySelector("span")?.className).not.toEqual(
      warnContainer.querySelector("span")?.className
    );
  });
});
