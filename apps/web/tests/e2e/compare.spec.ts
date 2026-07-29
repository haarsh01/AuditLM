import { expect, test } from "@playwright/test";

test.describe("Comparison screen", () => {
  test("renders significance and power for a regression comparison", async ({ page }) => {
    await page.goto("/runs/run_9b5c2d91e83f/compare?baseline=run_6ab0a00f6913");
    await expect(page.getByRole("heading", { name: "Comparison" })).toBeVisible();
    await expect(page.getByText("significant", { exact: true }).first()).toBeVisible();
  });

  test("shows the amber insufficient-evidence panel for an underpowered metric", async ({
    page,
  }) => {
    await page.goto("/runs/run_candidate/compare?baseline=run_baseline");
    await expect(
      page.getByText(/Insufficient evidence.*faithfulness/)
    ).toBeVisible();
    await expect(page.getByText(/Measured power is/)).toBeVisible();
  });

  test("shows an error state when the baseline query param is missing", async ({ page }) => {
    await page.goto("/runs/run_9b5c2d91e83f/compare");
    await expect(page.getByText(/requires a \?baseline=/)).toBeVisible();
  });
});
