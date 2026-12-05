import { readFileSync } from 'node:fs';
import { expect, mockPlanner, test, type JourneyAnswer } from './fixtures';
import TWO from '../src/api/fixtures/journey-two-plans.json' with { type: 'json' };
import type { Page } from '@playwright/test';

// Error, empty and loading states (#258): every planner answer a screen can meet says what
// happened and what the user can do, long requests can be cancelled, and no raw error shows.
const LEVELS = JSON.parse(readFileSync(new URL('./data/network-levels.json', import.meta.url), 'utf8'));
const RAW = 'Traceback (most recent call last): File "/app/rinf_routing/main.py"';

async function ask(page: Page, journeys: () => JourneyAnswer) {
  await mockPlanner(page, undefined, journeys);
  await page.goto('/#env=uat');
  for (const [name, text] of [['From', 'Köln'], ['To', 'Milano']]) {
    await page.getByRole('combobox', { name }).fill(text);
    // Enter picks the first suggestion, so wait for the suggestions (slow under a loaded run).
    await expect(page.getByRole('listbox', { name: `${name} suggestions` }).getByRole('option').first()).toBeVisible();
    await page.getByRole('combobox', { name }).press('Enter');
  }
  await page.getByLabel('With', { exact: true }).selectOption('example-container');
  await page.getByRole('button', { name: 'Find routes' }).click();
  await expect(page).toHaveURL(/screen=plans/);
}

test('journeys: rate limited, the retry waits as long as the planner asks', async ({ page }) => {
  let n = 0;
  await ask(page, () => (n++ === 0 ? { status: 429, json: { detail: 'slow down' }, headers: { 'Retry-After': '2' } } : { status: 200, json: TWO }));
  const alert = page.getByRole('alert');
  await expect(alert).toContainText('The planner is getting more requests than it can take. Try again in 2 seconds.');
  await expect(alert).toHaveAttribute('data-problem', 'rate-limited');
  const retry = alert.getByRole('button', { name: /Try again/ });
  await expect(retry).toBeDisabled();
  await expect(retry).toHaveText('Try again in 2 s');
  await expect(retry).toBeEnabled({ timeout: 5000 });
  await retry.click();
  await expect(page.getByRole('heading', { name: '2 plans found' })).toBeVisible();
});

test('journeys: a long request shows how long it takes and can be cancelled, then asked again', async ({ page }) => {
  let n = 0;
  await ask(page, () => (n++ === 0 ? { status: 200, json: TWO, delayMs: 6000 } : { status: 200, json: TWO }));
  const busy = page.locator('.busy').filter({ hasText: 'Finding routes' });
  await expect(busy).toContainText(/Finding routes… [3-5] s\. Journeys across several countries/, { timeout: 6000 });
  // Screen readers hear the words once: the seconds are not in the live region.
  expect(await busy.getByRole('status').evaluate((el) => el.querySelector('[aria-hidden="true"]')?.textContent)).toMatch(/^ \d+ s\.$/);
  await busy.getByRole('button', { name: 'Cancel' }).click();
  await expect(page.getByText('Finding routes cancelled.')).toBeVisible();
  await page.getByRole('button', { name: 'Ask again' }).click();
  await expect(page.getByRole('heading', { name: '2 plans found' })).toBeVisible();
});

test('journeys: a server error says whose side it is on and never shows the raw error', async ({ page }) => {
  await ask(page, () => ({ status: 500, json: { detail: RAW } }));
  const alert = page.getByRole('alert');
  await expect(alert).toContainText('The planner failed to compute this journey (error 500).');
  await expect(alert).toContainText("the problem is on the planner's side");
  await expect(page.locator('body')).not.toContainText('Traceback');
});

test('journeys: an unknown place cannot be retried as is', async ({ page }) => {
  await ask(page, () => ({ status: 404, json: { detail: 'not found' } }));
  const alert = page.getByRole('alert');
  await expect(alert).toContainText('One of the places is not on the RINF network. Change the journey on the Plan screen.');
  await expect(alert.getByRole('button')).toHaveCount(0);
});

test('compare: the planner busy (503), then cancelled', async ({ page }) => {
  await mockPlanner(page);
  let n = 0;
  await page.route((u) => u.pathname === '/api/journeys/compare', async (r) => {
    if (n++ === 0) return r.fulfill({ status: 503, json: { detail: 'reloading' }, headers: { 'Retry-After': '1' } });
    await new Promise((res) => setTimeout(res, 5000));
    return r.fulfill({ status: 503, json: {} }).catch(() => undefined);
  });
  await page.goto('/#env=uat&screen=compare&from=op:BE00ANR&to=op:IT00MIS&trn=Container+train+600+m+(example)');
  await page.getByRole('checkbox', { name: /^Passenger EMU/ }).check();
  await page.getByRole('button', { name: 'Compare' }).click();
  const alert = page.getByRole('alert');
  await expect(alert).toContainText('The planner is busy or being updated, so it cannot compare the trains right now. Try again now.');
  await alert.getByRole('button', { name: 'Try again' }).click();
  await page.locator('.busy').filter({ hasText: 'Comparing 2 trains' }).getByRole('button', { name: 'Cancel' }).click();
  await expect(page.getByText('Comparison cancelled.')).toBeVisible();
});

test('network view: rate limited, then cancelled while checking', async ({ page }) => {
  await mockPlanner(page);
  // Rate limited until the test retries: the map can settle late and ask again on its own
  // (moveend), which must not take the alert away before the click.
  let limited = true;
  await page.route((u) => u.pathname === '/api/network/levels', async (r) => {
    if (limited) return r.fulfill({ status: 429, json: {} });
    await new Promise((res) => setTimeout(res, 5000));
    return r.fulfill({ json: LEVELS }).catch(() => undefined);
  });
  await page.goto('/#screen=network&env=uat');
  const alert = page.getByRole('alert');
  await expect(alert).toContainText('The planner is getting more requests than it can take. Try again in a minute.');
  limited = false;
  // The map may settle and ask again on its own before the click lands: then it is already busy.
  await alert.getByRole('button', { name: 'Try again' }).click({ timeout: 3000 }).catch(() => undefined);
  await page.locator('.busy').filter({ hasText: 'Checking the network in view' }).getByRole('button', { name: 'Cancel' }).click();
  await expect(page.getByText('Checking the network cancelled.')).toBeVisible();
});

test('offline: a banner says what still works, and a request says the connection is the cause', async ({ page, context }) => {
  await ask(page, () => ({ status: 0 }));
  await expect(page.getByRole('alert')).toContainText('The planner cannot be reached, so it cannot compute this journey. Check your connection');
  await context.setOffline(true);
  await expect(page.getByText('You are offline. Saved trains, vehicles and drivers still work')).toBeVisible();
  await page.getByRole('alert').getByRole('button', { name: 'Try again' }).click();
  await expect(page.getByRole('alert')).toContainText('You are offline, so the planner cannot compute this journey.');
  await context.setOffline(false);
  await expect(page.getByText('You are offline. Saved trains')).toBeHidden();
});

test('planner down at start: the banner offers to try again', async ({ page }) => {
  await mockPlanner(page, 'down');
  await page.goto('/');
  await expect(page.locator('#banner')).toContainText('The planner cannot be reached, so it cannot load the RINF data.');
  await expect(page.locator('#banner').getByRole('button', { name: 'Try again' })).toBeVisible();
});

test('journeys: the network is still being built (503 not_built), then answers (#411)', async ({ page }) => {
  let n = 0;
  await ask(page, () => (n++ === 0 ? { status: 503, json: { detail: 'not built', reason: 'not_built' }, headers: { 'Retry-After': '1' } } : { status: 200, json: TWO }));
  const alert = page.getByRole('alert');
  await expect(alert).toContainText('still loading the railway network from RINF');
  await expect(alert).toHaveAttribute('data-problem', 'not-built');
  await expect(alert).not.toContainText('not built');
  await alert.getByRole('button', { name: 'Try again' }).click();
  await expect(page.getByRole('heading', { name: '2 plans found' })).toBeVisible();
});

test('journeys: the RINF data store is down (503 tripletrail) in plain words (#411)', async ({ page }) => {
  await ask(page, () => ({ status: 503, json: { detail: 'TripleTrail is unreachable', reason: 'tripletrail' } }));
  const alert = page.getByRole('alert');
  await expect(alert).toContainText('cannot reach its RINF data store right now');
  await expect(alert).not.toContainText('TripleTrail');
  await expect(alert.getByRole('button', { name: 'Try again' })).toBeEnabled();
});

test('place search: rate limited says to wait, not that search is broken (#411)', async ({ page }) => {
  await mockPlanner(page);
  await page.route((u) => u.pathname === '/api/places', (r) => r.fulfill({ status: 429, json: { detail: 'too many requests', reason: 'rate_limited' }, headers: { 'Retry-After': '5' } }));
  await page.goto('/#env=uat');
  await page.getByRole('combobox', { name: 'From' }).fill('Köln');
  await expect(page.getByText('Too many searches in a short time. Wait a moment, then type again, or click the map.')).toBeVisible();
});
