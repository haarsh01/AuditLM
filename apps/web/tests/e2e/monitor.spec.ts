import { expect, test } from "@playwright/test";

test.describe("Production health (ADR 0016)", () => {
  test("lists health signals with distinct status badges and drift reports", async ({ page }) => {
    await page.goto("/monitor");
    await expect(page.getByRole("heading", { name: "Production health" })).toBeVisible();
    await expect(page.getByText("HEALTHY", { exact: true })).toBeVisible();
    await expect(page.getByText("ROLLBACK RECOMMENDED", { exact: true })).toBeVisible();
    await expect(page.getByText("Drift reports")).toBeVisible();
    await expect(page.getByText("drifted", { exact: true })).toBeVisible();
  });

  test("expanding the rollback signal's rule outcomes shows the health/drift rule", async ({
    page,
  }) => {
    await page.goto("/monitor");
    // Scope to the rollback-recommended card specifically — both fixtures carry a
    // health_drift:default outcome (one passing, one breached), so a page-wide text search would
    // be ambiguous across the two cards.
    const rollbackCard = page.getByTestId("health-signal-rollback_recommended");
    // The signal's own reason sentence already names "health_drift:default" (always visible,
    // outside the <details>) — .last() targets the rule-outcome row's own copy, which only
    // exists once the <details> is expanded.
    await rollbackCard.getByText(/rule outcome/).click();
    await expect(rollbackCard.getByText("health_drift:default").last()).toBeVisible();
    await expect(rollbackCard.getByText("health/drift", { exact: true })).toBeVisible();
  });

  test("the Monitor nav link is present and marks the page active", async ({ page }) => {
    await page.goto("/monitor");
    const navLink = page.getByRole("link", { name: "Monitor" });
    await expect(navLink).toBeVisible();
    await expect(navLink).toHaveAttribute("aria-current", "page");
  });
});
