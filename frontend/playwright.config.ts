import { defineConfig, devices } from "@playwright/test";

const PORT = 8017;

/** Drives the demo (specs/015-demo.md) through the built page. It starts fresh every time. */
export default defineConfig({
  testDir: "e2e",
  workers: 1, // the tests share one demo
  forbidOnly: true,
  reporter: "list",
  timeout: 20_000,
  use: {
    ...devices["Desktop Chrome"],
    baseURL: `http://localhost:${PORT}`,
    actionTimeout: 5_000,
    trace: "retain-on-failure",
  },
  webServer: {
    command: `uv run python -m backend.app.demo --port ${PORT}`,
    cwd: "..",
    url: `http://localhost:${PORT}/`,
    reuseExistingServer: false,
    timeout: 60_000,
  },
});
