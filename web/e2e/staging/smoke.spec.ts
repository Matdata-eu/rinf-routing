// Smoke tests of the web app on the real planner with PROD data (#410), as a demo visitor sees it.
// The staging workflow runs them after the real-data scenarios. Expectations follow
// tests/acceptance/scenarios/rinf (RINF-01, RINF-02, RINF-07): ranges, because PROD changes.
// Time budgets are the scenarios' job (they time on the server, not through the tunnel); here a
// result only has to appear, and the time it took is logged.
import { test as base, expect, type Page, type Response } from '@playwright/test';
import { readFileSync } from 'node:fs';
import type { JourneyResponse, Meta } from '../../src/api/types';
import { TRAINS } from './trains';

const DISCLAIMER = /const VERSION = '([^']+)'/.exec(readFileSync(new URL('../../src/ui/disclaimer.ts', import.meta.url), 'utf8'))![1];
const ENV = process.env.RR_SMOKE_ENV || 'prod';

/** A visitor who has seen the disclaimer and the guide, with the scenarios' trains saved. */
const test = base.extend({
  page: async ({ page }, use) => {
    await page.addInitScript(([version, trains]) => {
      localStorage.setItem('rr.disclaimer', version);
      localStorage.setItem('rr.guideSeen', '1');
      localStorage.setItem('rr.trains', trains);
    }, [DISCLAIMER, JSON.stringify(TRAINS)] as const);
    const errors: string[] = [];
    page.on('pageerror', (e) => errors.push(e.message));
    await use(page);
    expect(errors, 'uncaught errors in the page').toEqual([]);
  },
});

const log = (what: string, ms: number) => console.log(`[smoke] ${what}: ${(ms / 1000).toFixed(1)} s`);

/** The planner answers once per worker before anything is timed, as the scenarios do (RR_WARMUPS). */
test.beforeAll(async ({ request }) => {
  const t0 = Date.now();
  const r = await request.get(`/api/meta`);
  expect(r.ok(), 'GET /api/meta').toBeTruthy();
  log('GET /api/meta', Date.now() - t0);
});

async function choose(page: Page, label: string, text: string) {
  const box = page.getByRole('combobox', { name: label });
  await box.fill(text);
  const list = page.getByRole('listbox', { name: `${label} suggestions` });
  await expect(list.getByRole('option').first()).toBeVisible();
  // As the scenarios resolve a name: the option with that label (case aside), else the first.
  const same = list.getByRole('option', { name: new RegExp(`^${text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}\\b`, 'i') });
  await ((await same.count()) ? same.first() : list.getByRole('option').first()).click();
}

/** Plans a journey on the Plan screen and returns the planner's answer and how long it took. */
async function plan(page: Page, from: string, to: string, train: string): Promise<{ res: JourneyResponse; ms: number }> {
  await page.goto(`/#env=${ENV}`);
  await expect(page.getByRole('heading', { name: 'Where from, where to, with what?' })).toBeVisible();
  await choose(page, 'From', from);
  await choose(page, 'To', to);
  await page.getByLabel('With', { exact: true }).selectOption({ label: train });
  const answer = page.waitForResponse((r: Response) => new URL(r.url()).pathname === '/api/journeys' && r.request().method() === 'POST', { timeout: 150_000 });
  const t0 = Date.now();
  await page.getByRole('button', { name: 'Find routes' }).click();
  const r = await answer;
  expect(r.status(), `POST /api/journeys ${from} → ${to}`).toBe(200);
  const res = (await r.json()) as JourneyResponse;
  await expect(page.getByRole('heading', { name: /^\d+ plans? found$/ })).toBeVisible();
  const ms = Date.now() - t0;
  log(`${from} → ${to} with ${train}`, ms);
  await expect(page.getByText('Example plans.')).toHaveCount(0);
  return { res, ms };
}

const kmOf = (p: JourneyResponse['plans'][number]) => p.length_km ?? 0;
// The plan cards only: a plan's findings are articles too.
const firstCard = (page: Page) => page.locator('article.plan-card').first();

test('Oslo S to Bergen, diesel: level A or B on micro topology, drawn on the map', async ({ page }) => {
  const { res } = await plan(page, 'Oslo S', 'Bergen', 'diesel-norway');
  const best = res.plans[0];
  expect(['A', 'B']).toContain(best.level);
  expect(kmOf(best)).toBeGreaterThanOrEqual(450);
  expect(kmOf(best)).toBeLessThanOrEqual(500);
  await expect(firstCard(page)).toContainText(`${best.level} · `);
  await expect(firstCard(page)).toContainText('NO');
  // On the map: every leg has a line to draw, the map has drawn, and its legend is shown.
  expect(best.legs.length).toBeGreaterThan(0);
  expect(best.legs.every((l) => !!l.geometry && JSON.stringify(l.geometry).includes('],[')), 'every leg has a line').toBeTruthy();
  await expect(page.locator('#map canvas.maplibregl-canvas')).toBeVisible();
  await expect(page.locator('#map')).not.toHaveAttribute('aria-busy', 'true');
  await expect(page.getByRole('region', { name: 'Outcome levels' })).toBeAttached();
});

test('Oslo S to Bergen, electric: level E because of the power supply, with detail and print', async ({ page }) => {
  await page.addInitScript(() => { window.print = () => {}; });
  const { res } = await plan(page, 'Oslo S', 'Bergen', 'emu-norway-15kv');
  const best = res.plans[0];
  expect(best.level).toBe('E');
  await expect(firstCard(page)).toContainText('E · Not compatible');
  // Plan detail names the power supply, track by track.
  await page.getByRole('link', { name: /^Why E\? Findings and data of plan 1$/ }).click();
  await expect(page).toHaveURL(/screen=detail/);
  await expect(page.locator('.detail')).toContainText(/not electrified/i);
  // The print sheet is built for printing and shown in print media.
  await page.evaluate(() => dispatchEvent(new Event('beforeprint')));
  await expect(page.locator('.print-sheet')).toHaveCount(1);
  await page.emulateMedia({ media: 'print' });
  await expect(page.locator('.print-sheet')).toBeVisible();
  await expect(page.locator('.print-sheet')).toContainText(/Oslo/);
});

test('compare electric with diesel on Oslo S to Bergen: E against A or B', async ({ page }) => {
  await plan(page, 'Oslo S', 'Bergen', 'emu-norway-15kv');
  await page.goto(page.url().replace('screen=plans', 'screen=compare'));
  await expect(page.getByRole('heading', { name: 'Compare trains' })).toBeVisible();
  await page.getByRole('checkbox', { name: /^diesel-norway/ }).check();
  const answer = page.waitForResponse((r) => new URL(r.url()).pathname === '/api/journeys/compare', { timeout: 150_000 });
  const t0 = Date.now();
  await page.getByRole('button', { name: 'Compare' }).click();
  expect((await answer).status()).toBe(200);
  const table = page.getByRole('table');
  await expect(table).toBeVisible();
  log('compare electric with diesel', Date.now() - t0);
  const heads = await table.locator('thead th').allTextContents();
  const best = table.locator('tr.cmp-best td');
  await expect(best.nth(heads.indexOf('emu-norway-15kv') - 1)).toContainText('E · ');
  await expect(best.nth(heads.indexOf('diesel-norway') - 1)).toContainText(/[AB] · /);
  await expect(table.locator('tbody tr', { hasText: /power supply|energy supply/i }).first()).toBeVisible();
});

test('Antwerpen-Noord to Milano Smistamento: a plan across Switzerland', async ({ page }) => {
  const { res } = await plan(page, 'Antwerpen-Noord', 'Milano Smistamento', 'freight-multisystem-600');
  expect(res.plans.length).toBeGreaterThan(0);
  const best = res.plans[0];
  expect(['A', 'B', 'C', 'D']).toContain(best.level);
  expect(kmOf(best)).toBeGreaterThanOrEqual(950);
  expect(kmOf(best)).toBeLessThanOrEqual(1300);
  // Countries as the planner sends them: RINF's ISO 3166 alpha-3 codes (BEL · … · CHE · ITA).
  await expect(firstCard(page)).toContainText(/BEL? · .*CHE? · .*ITA?/);
  await expect(firstCard(page)).toContainText('CH');
});

test('the network screen colours the sections around a journey', async ({ page }) => {
  // Planning first leaves the map on southern Norway: one zoom with a few thousand sections.
  await plan(page, 'Oslo S', 'Bergen', 'diesel-norway');
  const levels = page.waitForResponse((r) => new URL(r.url()).pathname === '/api/network/levels', { timeout: 150_000 });
  const t0 = Date.now();
  await page.getByRole('navigation').getByRole('link', { name: 'Network' }).click();
  await expect(page.getByRole('heading', { name: 'Network' })).toBeVisible();
  expect((await levels).status()).toBe(200);
  await expect(page.getByText(/^\d[\d,. ]* sections? in view for diesel-norway\.$/)).toBeVisible();
  // Not waiting for the map to go idle: with real base map tiles it rarely does within a test.
  log('network levels around Oslo–Bergen', Date.now() - t0);
  const counts = await page.locator('.net-count').allTextContents();
  const total = counts.map((c) => Number(c.replace(/\D/g, '')) || 0).reduce((a, b) => a + b, 0);
  expect(total).toBeGreaterThan(0);
});

test('a shared link opens the same plans in another browser', async ({ page, browser }) => {
  const { res } = await plan(page, 'Oslo S', 'Bergen', 'diesel-norway');
  const link = page.url();
  // Someone else: no saved trains; the train travels in the link.
  const other = await browser.newContext();
  await other.addInitScript((v) => { localStorage.setItem('rr.disclaimer', v); localStorage.setItem('rr.guideSeen', '1'); }, DISCLAIMER);
  const p = await other.newPage();
  const again = p.waitForResponse((r) => new URL(r.url()).pathname === '/api/journeys', { timeout: 150_000 });
  await p.goto(link);
  const res2 = (await (await again).json()) as JourneyResponse;
  await expect(p.getByRole('heading', { name: new RegExp(`^${res.plans.length} plans? found$`) })).toBeVisible();
  expect(res2.plans.map((x) => [x.level, Math.round(kmOf(x))])).toEqual(res.plans.map((x) => [x.level, Math.round(kmOf(x))]));
  await expect(p.locator('.plan-title').first()).toHaveText(await page.locator('.plan-title').first().textContent() ?? '');
  await other.close();
});

test('Open in Routebook, when this instance links to Routebook', async ({ page, request }) => {
  const meta = (await (await request.get('/api/meta')).json()) as Meta;
  const env = meta.environments.find((e) => e.id === ENV);
  test.skip(!env?.routebook_url, 'RR_ROUTEBOOK_URL is not set on this stack');
  await plan(page, 'Oslo S', 'Bergen', 'diesel-norway');
  const link = page.getByRole('link', { name: /Open in Routebook/ }).first();
  await expect(link).toBeVisible();
  expect(await link.getAttribute('href')).toContain(env!.routebook_url!);
});
