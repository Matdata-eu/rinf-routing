import { defineConfig, devices } from '@playwright/test';

// Browser tests of the web app on its own: Vite serves it and each test answers /api itself
// (e2e/fixtures.ts), so no planner or TripleTrail is needed. RR_WEB_URL points them at a running
// stack instead.
// e2e/staging/ runs only against a real stack with PROD data (#410).
const STAGING = /e2e\/staging\//;
const port = Number(process.env.RR_WEB_PORT || 5174);
export default defineConfig({
  testDir: 'e2e',
  timeout: 30_000,
  expect: { timeout: 10_000 },
  fullyParallel: true,
  forbidOnly: !!process.env.CI,
  reporter: process.env.CI ? [['list'], ['html', { open: 'never' }]] : 'list',
  use: {
    baseURL: process.env.RR_WEB_URL || `http://localhost:${port}`,
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
    ...(process.env.PW_EXECUTABLE ? { launchOptions: { executablePath: process.env.PW_EXECUTABLE } } : {}),
  },
  webServer: process.env.RR_WEB_URL
    ? undefined
    : { command: `npx vite --port ${port} --strictPort`, port, reuseExistingServer: !process.env.CI },
  projects: [
    { name: 'desktop', use: { ...devices['Desktop Chrome'], viewport: { width: 1440, height: 900 } }, testIgnore: [/phone/, STAGING] },
    // The whole suite on a phone as well (#339): 360 × 740, touch, the smallest size the app supports.
    { name: 'phone', use: { ...devices['Pixel 7'], viewport: { width: 360, height: 740 } }, testIgnore: STAGING },
  ],
});
