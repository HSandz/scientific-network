import { defineConfig, devices } from "@playwright/test";
import path from "path";
import { fileURLToPath } from "url";

const FRONTEND_DIR = path.dirname(fileURLToPath(import.meta.url));
const APP_DIR = path.resolve(FRONTEND_DIR, "..");
const API_PORT = process.env.PLAYWRIGHT_API_PORT || "8000";
// Not 5173: other projects' dev servers commonly sit there.
const UI_PORT = process.env.PLAYWRIGHT_UI_PORT || "5175";
// A server already on the port may be stale, read another database or belong to another project,
// so the tests start their own. Set PLAYWRIGHT_REUSE_SERVERS=1 to use servers you started.
const REUSE_SERVERS = process.env.PLAYWRIGHT_REUSE_SERVERS === "1";
const REPO_ROOT = path.resolve(APP_DIR, "../..");

export default defineConfig({
  testDir: "./tests",
  outputDir: process.env.PLAYWRIGHT_OUTPUT_DIR || "/tmp/playwright-test-results",
  fullyParallel: false,
  forbidOnly: !!process.env.CI,
  retries: 0,
  workers: Number(process.env.PLAYWRIGHT_WORKERS || 1),
  reporter: "list",
  timeout: 45_000,
  use: {
    baseURL: process.env.PLAYWRIGHT_BASE_URL || `http://127.0.0.1:${UI_PORT}`,
    colorScheme: "dark",
    trace: "off",
    viewport: { width: 1440, height: 900 },
    launchOptions: {
      executablePath: "/usr/bin/google-chrome",
      args: ["--no-sandbox", "--disable-setuid-sandbox"],
    },
  },
  webServer: [
    {
      command: `PYTHONPATH=${APP_DIR}:${REPO_ROOT}/src ${REPO_ROOT}/.venv/bin/uvicorn backend.main:app --host 127.0.0.1 --port ${API_PORT}`,
      cwd: APP_DIR,
      // Suites run back to back would otherwise hit the public per-client request limit. The
      // backend ignores this in production.
      env: { EXPLORER_TEST_RATE_LIMIT_MAX_REQUESTS: "0" },
      url: `http://127.0.0.1:${API_PORT}/api/health`,
      reuseExistingServer: REUSE_SERVERS,
      timeout: 30_000,
    },
    {
      command: `npm run dev -- --host 127.0.0.1 --port ${UI_PORT}`,
      env: { VITE_API_BASE_URL: "/api", EXPLORER_DEV_API_ORIGIN: `http://127.0.0.1:${API_PORT}` },
      cwd: FRONTEND_DIR,
      url: `http://127.0.0.1:${UI_PORT}`,
      reuseExistingServer: REUSE_SERVERS,
      timeout: 30_000,
    },
  ],
  projects: [
    {
      name: "chromium",
      use: {
        ...devices["Desktop Chrome"],
        channel: "chrome",
        launchOptions: {
          executablePath: "/usr/bin/google-chrome",
          args: ["--no-sandbox", "--disable-setuid-sandbox"],
        },
      },
    },
  ],
});
