import { defineConfig } from "@playwright/test";

// The browser test drives the built screens (dist/) through the bridge, which starts serve.py for the page.
// Build first: npm run build (the test:e2e script does).
const PORT = Number(process.env.GRANDLINE_TEST_PORT ?? 1431);
if (!Number.isInteger(PORT) || PORT < 1 || PORT > 65535) throw new Error("Invalid GRANDLINE_TEST_PORT");
export default defineConfig({
  testDir: "tests",
  timeout: 40 * 60_000,
  workers: 1,
  reporter: [["list"]],
  use: {
    baseURL: `http://127.0.0.1:${PORT}`,
    viewport: { width: 1440, height: 900 },
    browserName: "chromium",
    // Full Chromium in new headless mode on the Mac's GPU (Metal): the table runs on WebGPU as in the app,
    // and the test does not spend cores on software WebGL.
    channel: "chromium",
    headless: true,
    launchOptions: { args: ["--use-angle=metal", "--enable-unsafe-webgpu", "--ignore-gpu-blocklist"] },
  },
  webServer: {
    command: `node bridge/bridge.ts --port ${PORT}`,
    url: `http://127.0.0.1:${PORT}/settings`,
    reuseExistingServer: false,
    timeout: 30_000,
    gracefulShutdown: { signal: "SIGTERM", timeout: 3000 },
  },
});
