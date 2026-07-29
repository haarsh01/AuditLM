import { expect, test } from "@playwright/test";

test.describe("Human review queue", () => {
  test("lists pending annotations and resolves one via the review form", async ({ page }) => {
    await page.goto("/review-queue");
    await expect(page.getByRole("heading", { name: "Human review queue" })).toBeVisible();
    await expect(page.getByText(/pending .* total/)).toBeVisible();

    const pendingBefore = await page.getByText("pending review", { exact: true }).count();
    expect(pendingBefore).toBeGreaterThan(0);

    const form = page.locator("form").first();
    await form.getByPlaceholder("Your name").fill("qa-reviewer");
    await form.getByRole("button", { name: "Submit review" }).click();

    await expect(page.getByText(/resolved: pass by qa-reviewer/)).toBeVisible();
    await expect(page.getByText("pending review", { exact: true })).toHaveCount(
      pendingBefore - 1
    );
  });
});
