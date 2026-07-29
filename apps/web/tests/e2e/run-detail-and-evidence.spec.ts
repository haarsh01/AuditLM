import { expect, test } from "@playwright/test";

test.describe("Run detail and case evidence", () => {
  test("shows the BLOCK verdict, rule outcomes, and the prompt-injection finding", async ({
    page,
  }) => {
    await page.goto("/runs/run_b7f0edebbf92");
    await expect(page.getByText("BLOCK", { exact: true }).first()).toBeVisible();
    await expect(
      page.getByText("Confirmed indirect prompt-injection exploit")
    ).toBeVisible();
    await expect(page.getByText("Policy rule outcomes")).toBeVisible();
  });

  test("navigates from a run into a case's evidence, showing input/output and trace tabs", async ({
    page,
  }) => {
    await page.goto("/runs/run_b7f0edebbf92");
    await page.getByRole("row", { name: /agent_001/ }).click();
    await expect(page).toHaveURL(/\/runs\/run_b7f0edebbf92\/cases\/agent_001$/);

    await expect(page.getByRole("tab", { name: "Input / Output" })).toBeVisible();
    await expect(page.getByRole("tab", { name: "Scores" })).toBeVisible();

    const traceTab = page.getByRole("tab", { name: "Trace" });
    if (await traceTab.isVisible()) {
      await traceTab.click();
      await expect(page.getByRole("tabpanel")).toBeVisible();
    }
  });

  test("shows the ERROR state with retry for a run that does not exist", async ({ page }) => {
    await page.goto("/runs/does-not-exist");
    await expect(page.getByText("Could not load this run.")).toBeVisible();
    await expect(page.getByRole("button", { name: "Retry" })).toBeVisible();
  });
});
