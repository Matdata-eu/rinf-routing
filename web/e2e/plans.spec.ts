import { expect, mockPlanner, test, unfold, type JourneyAnswer } from './fixtures';
import type { Page } from '@playwright/test';
import { LEVEL_ORDER, LEVELS } from '../src/ui/levels';
import TWO from '../src/api/fixtures/journey-two-plans.json' with { type: 'json' };

/** Asks Köln Hbf to Milano with the example container train, then lands on Plans. */
async function ask(page: Page, journeys?: () => JourneyAnswer) {
  await mockPlanner(page, undefined, journeys);
  await page.goto('/#env=uat');
  const from = page.getByRole('combobox', { name: 'From' });
  await from.fill('Köln');
  await from.press('Enter');
  const to = page.getByRole('combobox', { name: 'To' });
  await to.fill('Milano');
  await to.press('Enter');
  await page.getByLabel('With', { exact: true }).selectOption('example-container');
  await page.getByRole('button', { name: 'Find routes' }).click();
  await expect(page).toHaveURL(/screen=plans/);
}

test('no journey asked yet: points to the Plan screen', async ({ page }) => {
  await mockPlanner(page);
  await page.goto('/#screen=plans');
  await expect(page.getByText('No journey asked yet.')).toBeVisible();
  await page.getByRole('link', { name: 'Plan screen' }).click();
  await expect(page.getByRole('heading', { name: 'Where from, where to, with what?' })).toBeVisible();
});

test('planner cannot compute journeys yet: example plans, clearly labelled', async ({ page }) => {
  await ask(page);
  await expect(page.getByRole('status').filter({ hasText: 'Example plans.' })).toBeVisible();
  await expect(page.getByRole('heading', { name: '4 plans found' })).toBeVisible();
  const cards = page.getByRole('article');
  await expect(cards).toHaveCount(4);
  const first = cards.first();
  await expect(first).toContainText('B · No incompatibility found, data missing');
  await expect(first).toContainText('km');
  await expect(first).toContainText('about');
  await expect(first).toContainText('BE · DE · CH · IT');
  await expect(first).toContainText('Infrastructure managers: Infrabel, DB InfraGO, SBB Infrastructure, RFI');
  await expect(first).toContainText('2 × B');
  await expect(first).toContainText('2 findings: 1 technical, 1 operational');
  await expect(first).toContainText(/Network: micro topology \d+ % · sections of line \d+ %/);
  await expect(cards.nth(3)).toContainText('E · Not compatible');
  await expect(cards.nth(3)).toContainText('Shortest');
  await expect(page.locator('.plan-title')).toHaveText(['Via Liège and Chiasso', 'Via Brig and Domodossola', 'Via Innsbruck and Brenner', 'Via Namur and Luxembourg (shortest route)']);
  await expect(cards.nth(3)).toContainText('The line uses KVB and the locomotive has no KVB.');
});

test('choosing a plan selects its card', async ({ page }) => {
  await ask(page);
  const titles = page.locator('.plan-title');
  await expect(titles.first()).toHaveAttribute('aria-pressed', 'true');
  await titles.nth(2).click();
  await expect(page.locator('.plan-title').nth(2)).toHaveAttribute('aria-pressed', 'true');
  await expect(page.locator('.plan-title').first()).toHaveAttribute('aria-pressed', 'false');
});

test('routes are drawn per segment by level, with B dashed and an icon off level A', async ({ page }) => {
  await ask(page);
  await expect(page.getByRole('region', { name: 'Outcome levels' })).toBeVisible();
  const f = await page.evaluate(async ([mod, fix]) => {
    const { planFeatures } = await import(mod);
    const res = await (await fetch(fix)).json();
    const { segs, icons } = planFeatures(res.plans);
    return { segs: segs.features.map((x: { properties: { plan: string; level: string } }) => `${x.properties.plan}:${x.properties.level}`), icons: icons.features.length };
  }, ['/src/map/routes.ts', '/src/api/fixtures/journey-antwerpen-milano.json']);
  expect(f.segs.filter((s: string) => s.startsWith('gotthard:'))).toEqual(['gotthard:A', 'gotthard:B', 'gotthard:A', 'gotthard:A', 'gotthard:B']);
  expect(f.segs).toContain('shortest:E');
  expect(f.icons).toBe(f.segs.filter((s: string) => !s.endsWith(':A')).length);
  // Every level explains itself in the legend.
  await unfold(page.locator('details.map-legend'));
  await page.getByRole('region', { name: 'Outcome levels' }).getByText('D Exceptional transport may be possible').click();
  await expect(page.getByText('Ask for an exceptional transport.')).toBeVisible();
});

test('the planner answers: its plans, no example note', async ({ page }) => {
  await ask(page, () => ({ status: 200, json: TWO }));
  await expect(page.getByRole('heading', { name: '2 plans found' })).toBeVisible();
  await expect(page.getByText('Example plans.')).toHaveCount(0);
  await expect(page.getByRole('article').nth(1)).toContainText('The track gauge is 1435 mm and the train runs on 1520 mm.');
});

test('no plan: says why and where to change the journey', async ({ page }) => {
  await ask(page, () => ({ status: 200, json: { request_id: 'x', plans: [], diagnosis_available: true } }));
  await expect(page.getByText('No plan found.')).toBeVisible();
  await expect(page.getByText('No route reaches the levels you accept.')).toBeVisible();
});

test('slow journey: loading state counts the seconds', async ({ page }) => {
  await ask(page, () => ({ status: 200, json: TWO, delayMs: 4500 }));
  await expect(page.getByRole('status').filter({ hasText: /Finding routes… \d+ s/ })).toBeVisible();
  await expect(page.getByRole('heading', { name: '2 plans found' })).toBeVisible({ timeout: 10_000 });
});

test('planner fails: error with a retry that recovers', async ({ page }) => {
  let n = 0;
  await ask(page, () => (n++ === 0 ? { status: 503, json: { detail: 'down' } } : { status: 200, json: TWO }));
  const alert = page.getByRole('alert');
  await expect(alert).toContainText('The planner is busy or being updated, so it cannot compute this journey right now. Try again in a minute.');
  await alert.getByRole('button', { name: 'Try again' }).click();
  await expect(page.getByRole('heading', { name: '2 plans found' })).toBeVisible();
});

test('place not on the network: names the problem, no retry', async ({ page }) => {
  await ask(page, () => ({ status: 404, json: { detail: 'origin' } }));
  await expect(page.getByRole('alert')).toContainText('One of the places is not on the RINF network.');
  await expect(page.getByRole('button', { name: 'Try again' })).toHaveCount(0);
});

test('screenshot of the Plans screen at 1440 px', async ({ page }, info) => {
  await ask(page);
  await expect(page.getByRole('article')).toHaveCount(4);
  await page.waitForTimeout(500);
  await page.screenshot({ path: info.outputPath('plans-1440.png') });
});

test('route lines: each level has a darker outline with at least 3:1 against the white halo (#68)', async () => {
  const lum = (hex: string) => {
    const c = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255).map((x) => (x <= 0.03928 ? x / 12.92 : ((x + 0.055) / 1.055) ** 2.4));
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2];
  };
  for (const l of LEVEL_ORDER) expect((1 + 0.05) / (lum(LEVELS[l].edge) + 0.05)).toBeGreaterThanOrEqual(3);
});
