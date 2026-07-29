import { expect, test } from "@playwright/test";

test.describe("Policies", () => {
  test("lists the production policy with its rule-family counts", async ({ page }) => {
    await page.goto("/policies");
    await expect(page.getByRole("heading", { name: "Policies" })).toBeVisible();
    await expect(page.getByText(/hard blocks/)).toBeVisible();
  });

  test("navigates into the policy detail and shows all four rule-family sections", async ({
    page,
  }) => {
    await page.goto("/policies");
    await page.getByText(/hard blocks/).click();
    await expect(page).toHaveURL(/\/policies\/policy_production-default$/);

    await expect(page.getByRole("heading", { name: "Hard blocks" })).toBeVisible();
    await expect(page.getByRole("heading", { name: "Requirements", exact: true })).toBeVisible();
    await expect(page.getByRole("heading", { name: "Regressions" })).toBeVisible();
    await expect(page.getByRole("heading", { name: "Power requirements" })).toBeVisible();
  });
});
