import { defineConfig, devices } from "@playwright/test";

const WEB_PORT = 3100;
const API_PORT = 8100;
const ORIGIN = `http://localhost:${WEB_PORT}`;
// Only for these two test servers. Lets each test sign in from its own address.
const PROXY_SECRET = "e2e-only-e2e-only-e2e-only-e2e-only";

// For quick repeats: E2E_REUSE=1 keeps servers that already run. They don't rebuild by themselves.
const reuseExistingServer = process.env.E2E_REUSE === "1";

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: true,
  workers: 4,
  forbidOnly: Boolean(process.env.CI),
  reporter: process.env.CI ? [["list"], ["html", { open: "never" }]] : "list",
  use: { baseURL: ORIGIN, trace: "retain-on-failure", actionTimeout: 5_000 },
  projects: [
    { name: "desktop", use: { ...devices["Desktop Chrome"] } },
    { name: "phone", use: { ...devices["Pixel 7"] }, testMatch: /shell|a11y/ },
  ],
  webServer: [
    {
      command: "uv run --locked python -m tests.serve_e2e",
      cwd: "../api",
      env: { E2E_API_PORT: String(API_PORT), E2E_ORIGIN: ORIGIN, PROXY_SECRET },
      // Any answer will do, and this one says that nobody is signed in.
      url: `http://127.0.0.1:${API_PORT}/api/v1/me`,
      timeout: 120_000,
      reuseExistingServer,
    },
    {
      command: `pnpm run build && pnpm exec next start --port ${WEB_PORT}`,
      env: {
        NEXT_PUBLIC_API_BASE: `http://127.0.0.1:${API_PORT}`,
        PROXY_SECRET,
        COMPONENT_GALLERY: "1",
      },
      url: ORIGIN,
      timeout: 180_000,
      reuseExistingServer,
    },
  ],
});
