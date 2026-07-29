import { expect, test } from "@playwright/test";

test.describe("Judge reliability", () => {
  test("lists trusted and untrusted certificates with distinct badges", async ({ page }) => {
    await page.goto("/judges");
    await expect(page.getByRole("heading", { name: "Judge reliability" })).toBeVisible();
    await expect(page.getByText("trusted", { exact: true })).toBeVisible();
    await expect(page.getByText("not trusted", { exact: true })).toBeVisible();
  });

  test("a trusted certificate's detail shows kappa above threshold and no downgrade notice", async ({
    page,
  }) => {
    await page.goto("/judges/certificate-trusted");
    await expect(page.getByText("trusted to gate")).toBeVisible();
    await expect(page.getByText("Cohen's kappa")).toBeVisible();
    await expect(page.getByText(/cannot resolve a run to PASS/)).toHaveCount(0);
  });

  test("an untrusted certificate's detail explains the gate downgrade", async ({ page }) => {
    await page.goto("/judges/certificate-untrusted");
    await expect(page.getByText("not trusted to gate")).toBeVisible();
    await expect(page.getByText(/cannot resolve a run to PASS/)).toBeVisible();
  });
});
