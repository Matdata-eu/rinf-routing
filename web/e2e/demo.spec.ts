// A public demo instance (#411): /api/meta says `demo`, and per environment `rebuilding` while new
// RINF data is loaded into its network.
import { expect, META, mockPlanner, test } from './fixtures';

test('demo: a notice says what the demo is, links to About, and stays dismissed', async ({ page }) => {
  await mockPlanner(page, { ...META, demo: true });
  await page.goto('/#env=prod');
  const notice = page.getByRole('region', { name: 'This is a demo' });
  await expect(notice).toBeVisible();
  await expect(notice).toContainText('There are no accounts: your trains, vehicles and drivers stay in this browser.');
  await expect(notice).toContainText('for evaluation only, not for production use');
  await notice.getByRole('link', { name: 'About this app' }).click();
  await expect(page).toHaveURL(/screen=about/);
  await page.keyboard.press('Escape');
  await notice.getByRole('button', { name: 'Got it' }).click();
  await expect(notice).toBeHidden();
  await page.reload();
  await expect(page.locator('#screen-title')).toBeVisible();
  await expect(page.getByRole('region', { name: 'This is a demo' })).toHaveCount(0);
});

test('demo: no notice on an instance that is not a demo', async ({ page }) => {
  await mockPlanner(page);
  await page.goto('/#env=prod');
  await expect(page.getByRole('heading', { name: 'Where from, where to, with what?' })).toBeVisible();
  await expect(page.getByRole('region', { name: 'This is a demo' })).toHaveCount(0);
});

test('new RINF data loading: said under the top bar, and gone once the network is rebuilt', async ({ page }) => {
  await page.clock.install();
  let rebuilding = true;
  await mockPlanner(page);
  await page.route((u) => u.pathname === '/api/meta', (r) => r.fulfill({ json: { ...META, environments: META.environments.map((e) => (e.id === 'prod' ? { ...e, rebuilding } : e)) } }));
  await page.goto('/#env=prod');
  const note = page.getByText(/^New RINF data is being loaded for PROD\./);
  await expect(note).toBeVisible();
  await expect(note).toContainText('still come from the data of 2026-11-28');
  // Only the environment in use: UAT is not being rebuilt.
  await page.getByRole('button', { name: 'UAT' }).click();
  await expect(note).toBeHidden();
  await page.getByRole('button', { name: 'PROD' }).click();
  await expect(note).toBeVisible();
  rebuilding = false;
  await page.clock.fastForward(61_000);
  await expect(note).toBeHidden();
});
