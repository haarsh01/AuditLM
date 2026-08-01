import { expect, test } from "@playwright/test";

/**
 * Phase 6D role gating (ADR 0014), exercised against `fixture-client.ts`'s three seeded fixture
 * keys — no real backend needed, same offline convention as the rest of this suite. Every other
 * spec in this directory runs with no key set at all, which `fixture-client.ts` resolves as admin
 * by default (so none of them needed to change for this phase).
 */
const VIEWER_KEY = "alm_fixture_viewer_key";
const OPERATOR_KEY = "alm_fixture_operator_key";
const ADMIN_KEY = "alm_fixture_admin_key";

async function signInAs(page: import("@playwright/test").Page, apiKey: string) {
  await page.addInitScript((key) => window.localStorage.setItem("auditlm.apiKey", key), apiKey);
}

test.describe("Role-gated actions (ADR 0014)", () => {
  test("viewer sees no New-run form, no review-submit form, and no Admin nav link", async ({
    page,
  }) => {
    await signInAs(page, VIEWER_KEY);
    await page.goto("/runs");
    await expect(page.getByText("viewer", { exact: true })).toBeVisible();
    await expect(page.getByRole("button", { name: "New run" })).toHaveCount(0);
    await expect(page.getByRole("link", { name: "Admin" })).toHaveCount(0);

    await page.goto("/review-queue");
    await expect(page.getByRole("button", { name: "Submit review" })).toHaveCount(0);
  });

  test("operator can trigger a run and submit a review, but has no Admin nav link", async ({
    page,
  }) => {
    await signInAs(page, OPERATOR_KEY);
    await page.goto("/runs");
    await expect(page.getByText("operator", { exact: true })).toBeVisible();
    await expect(page.getByRole("button", { name: "New run" })).toBeVisible();
    await expect(page.getByRole("link", { name: "Admin" })).toHaveCount(0);

    await page.goto("/review-queue");
    await expect(page.getByRole("button", { name: "Submit review" }).first()).toBeVisible();
  });

  test("admin sees the Admin nav link and can issue and revoke a key", async ({ page }) => {
    await signInAs(page, ADMIN_KEY);
    await page.goto("/runs");
    await expect(page.getByRole("link", { name: "Admin" })).toBeVisible();

    await page.getByRole("link", { name: "Admin" }).click();
    await expect(page.getByRole("heading", { name: "API keys" })).toBeVisible();
    await expect(page.getByText("fixture-viewer")).toBeVisible();

    await page.getByLabel("New key's principal name").fill("qa-operator");
    await page.getByRole("button", { name: "Issue key" }).click();

    await expect(page.getByText(/Key issued for qa-operator/)).toBeVisible();
    const row = page.getByRole("row", { name: /qa-operator/ });
    await expect(row).toBeVisible();

    await row.getByRole("button", { name: "Revoke" }).click();
    await expect(row.getByText("revoked")).toBeVisible();
  });

  test("signing out clears the principal and hides privileged actions again", async ({
    page,
  }) => {
    await signInAs(page, OPERATOR_KEY);
    await page.goto("/runs");
    await expect(page.getByRole("button", { name: "New run" })).toBeVisible();

    await page.getByRole("button", { name: "Sign out" }).click();
    await expect(page.getByLabel("API key")).toBeVisible();
    await expect(page.getByRole("button", { name: "New run" })).toHaveCount(0);
  });
});
