import { expect, test } from "@playwright/test";

test.describe("Trigger a service-mode run (ADR 0013)", () => {
  test("create → queued → running → completes → appears in the runs list", async ({ page }) => {
    await page.goto("/runs");

    await page.getByLabel("Target endpoint URL").fill("https://example.com/answer");
    await page.getByRole("button", { name: "New run" }).click();

    await expect(page.getByText("Triggered runs")).toBeVisible();
    await expect(page.getByText("support-bot-http").first()).toBeVisible();

    // The fixture-mode simulation progresses queued -> running -> succeeded on a timer
    // (fixture-client.ts) — no real backend involved, matching the rest of the offline suite.
    await expect(page.getByText("QUEUED")).toBeVisible();
    await expect(page.getByText("RUNNING")).toBeVisible({ timeout: 5000 });

    // Once succeeded, the request drops out of the "in progress" strip and the underlying run
    // (already present in fixtures) is what the trigger simulation points at.
    await expect(page.getByText("Triggered runs")).toBeHidden({ timeout: 8000 });
    await expect(page.getByRole("row", { name: /run_b22594e83b8d/ })).toBeVisible();
  });

  test("the trigger form requires a target URL before it can submit", async ({ page }) => {
    await page.goto("/runs");
    await expect(page.getByRole("button", { name: "New run" })).toBeDisabled();
    await page.getByLabel("Target endpoint URL").fill("https://example.com/answer");
    await expect(page.getByRole("button", { name: "New run" })).toBeEnabled();
  });
});
