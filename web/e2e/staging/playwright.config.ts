import { defineConfig, devices } from '@playwright/test';

// Smoke tests of the built web app against the real planner on PROD data (#410). The staging
// workflow runs them through its SSH tunnel: RR_WEB_URL=http://127.0.0.1:8092 npx playwright test
// -c e2e/staging/playwright.config.ts. Nothing is mocked, so they never run in the normal suite
// (playwright.config.ts ignores this folder).
if (!process.env.RR_WEB_URL) throw new Error('Set RR_WEB_URL to the web app on a stack with PROD data'); // i18n-ok: test tooling

export default defineConfig({
  testDir: '.',
  // Real journeys on PROD: Antwerp to Milan takes seconds, a cold worker more.
  timeout: 180_000,
  expect: { timeout: 30_000 },
  workers: 1,
  retries: 0,
  outputDir: '../../test-results/staging',
  reporter: [['list'], ['junit', { outputFile: '../../test-results/staging/junit.xml' }]],
  use: {
    ...devices['Desktop Chrome'],
    viewport: { width: 1440, height: 900 },
    baseURL: process.env.RR_WEB_URL,
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
    ...(process.env.PW_EXECUTABLE ? { launchOptions: { executablePath: process.env.PW_EXECUTABLE } } : {}),
  },
});
