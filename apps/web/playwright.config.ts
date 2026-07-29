import { defineConfig, devices } from "@playwright/test";

const PORT = 3411;

export default defineConfig({
  testDir: "./tests/e2e",
  fullyParallel: true,
  forbidOnly: !!process.env.CI,
  retries: process.env.CI ? 1 : 0,
  reporter: "list",
  expect: { timeout: 10_000 },
  use: {
    baseURL: `http://127.0.0.1:${PORT}`,
    trace: "retain-on-failure",
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  // A production build (not `next dev`) so first-hit routes don't pay Next's on-demand
  // compilation cost under Playwright's default timeouts — the app is 100% static fixture
  // data, so a prebuilt server is both faster and closer to how it will actually be served.
  webServer: {
    command: `npx next build && npx next start -p ${PORT}`,
    url: `http://127.0.0.1:${PORT}/runs`,
    reuseExistingServer: !process.env.CI,
    timeout: 120_000,
    env: { NODE_ENV: "production" },
  },
});
