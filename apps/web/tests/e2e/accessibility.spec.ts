import { expect, test } from "@playwright/test";

test.describe("Accessibility basics", () => {
  test("primary nav is a labelled landmark with the current page marked", async ({ page }) => {
    await page.goto("/runs");
    const nav = page.getByRole("navigation", { name: "Primary" });
    await expect(nav).toBeVisible();
    await expect(nav.getByRole("link", { name: "Runs" })).toHaveAttribute("aria-current", "page");
  });

  test("data table rows are keyboard-reachable and activate on Enter", async ({ page }) => {
    await page.goto("/runs");
    const row = page.getByRole("row", { name: /run_b22594e83b8d/ });
    await row.focus();
    await expect(row).toBeFocused();
    await row.press("Enter");
    await expect(page).toHaveURL(/\/runs\/run_b22594e83b8d$/);
  });

  test("the theme toggle exposes an accessible name and switches themes", async ({ page }) => {
    await page.goto("/runs");
    const toggle = page.getByRole("button", { name: /Switch to (dark|light) theme/ });
    await expect(toggle).toBeVisible();
    const before = await toggle.getAttribute("aria-label");
    await toggle.click();
    await expect(toggle).not.toHaveAttribute("aria-label", before ?? "");
  });

  test("an error state is announced via role=alert", async ({ page }) => {
    await page.goto("/runs/does-not-exist");
    const errorAlert = page.getByRole("alert").filter({ hasText: "Could not load this run." });
    await expect(errorAlert).toBeVisible();
  });
});
