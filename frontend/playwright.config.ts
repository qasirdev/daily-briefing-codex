import { defineConfig, devices } from "@playwright/test";

const PORT = 8017;
const running = process.env.DEMO_URL; // a demo that is already there, as in CI

/** Drives the demo (specs/015-demo.md) through the built page. It starts fresh every time. */
export default defineConfig({
  testDir: "e2e",
  workers: 1, // the tests share one demo
  forbidOnly: true,
  reporter: "list",
  timeout: 20_000,
  use: {
    ...devices["Desktop Chrome"],
    baseURL: running ?? `http://localhost:${PORT}`,
    actionTimeout: 5_000,
    trace: "retain-on-failure",
  },
  webServer: running
    ? undefined
    : {
        command: `uv run python -m backend.app.demo --port ${PORT}`,
        cwd: "..",
        url: `http://localhost:${PORT}/`,
        reuseExistingServer: false,
        timeout: 60_000,
      },
});
