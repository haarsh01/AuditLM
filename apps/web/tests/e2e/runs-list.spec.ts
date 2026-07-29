import { expect, test } from "@playwright/test";

test.describe("Runs list", () => {
  test("lists runs with distinct verdict badges, including BLOCK-on-injection and INSUFFICIENT EVIDENCE", async ({
    page,
  }) => {
    await page.goto("/runs");
    await expect(page.getByRole("heading", { name: "Runs" })).toBeVisible();

    const table = page.getByRole("table");
    await expect(table).toBeVisible();

    // The prompt-injection scenario (run_b7f0edebbf92) resolves to BLOCK.
    const injectionRow = page.getByRole("row", { name: /run_b7f0edebbf92/ });
    await expect(injectionRow.getByText("BLOCK", { exact: true })).toBeVisible();

    // The underpowered-comparison scenario resolves to a distinct INSUFFICIENT EVIDENCE verdict.
    const insufficientRow = page.getByRole("row", { name: /run_candidate/ });
    await expect(insufficientRow.getByText("INSUFFICIENT EVIDENCE")).toBeVisible();

    // A clean run resolves to PASS.
    await expect(page.getByRole("row", { name: /run_b22594e83b8d/ })).toContainText("PASS");
  });

  test("filters by verdict and search, and shows the empty state when nothing matches", async ({
    page,
  }) => {
    await page.goto("/runs");
    await expect(page.getByRole("table")).toBeVisible();

    await page.getByLabel("Filter by verdict").click();
    await page.getByRole("option", { name: "BLOCK", exact: true }).click();
    await expect(page.getByRole("row", { name: /run_b7f0edebbf92/ })).toBeVisible();
    await expect(page.getByRole("row", { name: /run_b22594e83b8d/ })).toHaveCount(0);

    await page.getByLabel("Filter by verdict").click();
    await page.getByRole("option", { name: "All verdicts" }).click();
    await page.getByLabel("Search runs").fill("does-not-exist");
    await expect(page.getByText("No runs match your filters")).toBeVisible();
  });

  test("clicking a row navigates to the run detail screen", async ({ page }) => {
    await page.goto("/runs");
    await page.getByRole("row", { name: /run_b22594e83b8d/ }).click();
    await expect(page).toHaveURL(/\/runs\/run_b22594e83b8d$/);
  });
});
