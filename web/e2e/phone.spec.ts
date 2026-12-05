// Phone layout (#339): at 360 × 740 every screen fits the width, and every control a finger uses is
// at least 44 × 44 px (WCAG 2.5.5). The rest of the suite runs on this viewport too (playwright.config.ts).
import { expect, mockPlanner, test } from './fixtures';
import type { Page } from '@playwright/test';
import { readFileSync } from 'node:fs';

const COMPARE = JSON.parse(readFileSync(new URL('./data/fx-compare.json', import.meta.url), 'utf8'));

/** Controls on screen smaller than 44 px either way. Exempt (WCAG 2.5.5): links inside running text
 *  (inline), MapLibre's attribution "i", which only opens the credits, and the segments of the route
 *  strip, as wide as their share of the route, each also listed as a whole row under Findings and
 *  Data (equivalent). */
async function smallTargets(page: Page): Promise<string[]> {
  return page.evaluate(() => {
    const out: string[] = [];
    const sel = 'button, select, input:not([type=checkbox]):not([type=radio]), summary, a[href], label:has(> input[type=checkbox]), label:has(> input[type=radio])';
    for (const el of document.querySelectorAll<HTMLElement>(sel)) {
      if (!el.checkVisibility() || el.classList.contains('skip') || el.classList.contains('maplibregl-ctrl-attrib-button') || el.classList.contains('strip-seg')) continue;
      if (el.closest('.maplibregl-ctrl-attrib-inner, .maplibregl-popup')) continue;
      if (el.tagName === 'A' && getComputedStyle(el).display === 'inline') continue;
      const r = el.getBoundingClientRect();
      if (Math.min(r.width, r.height) < 43.5) out.push(`${el.tagName.toLowerCase()} "${(el.getAttribute('aria-label') ?? el.textContent ?? '').trim().slice(0, 30)}" ${Math.round(r.width)}×${Math.round(r.height)}`);
    }
    return out;
  });
}

async function fits(page: Page, what: string) {
  expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth), `${what}: no sideways scrolling`).toBeLessThanOrEqual(0);
  expect(await smallTargets(page), `${what}: touch targets`).toEqual([]);
}

async function journey(page: Page) {
  await page.goto('/#env=uat');
  await page.getByRole('list', { name: 'Example journeys' }).getByRole('button', { name: /Antwerpen-Noord/ }).click();
  await page.getByRole('button', { name: 'Find routes' }).click();
  await expect(page.getByRole('article')).toHaveCount(4);
}

test.beforeEach(async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 740 });
  await mockPlanner(page);
});

test('phone: the screens without a journey fit 360 px with 44 px controls', async ({ page }, info) => {
  for (const s of ['plan', 'network', 'trains', 'drivers', 'help', 'about']) {
    await page.goto(`/#screen=${s}`);
    await expect(page.locator('#screen-title')).toBeVisible();
    await expect(page.getByRole('group', { name: 'RINF environment' }).getByRole('button')).toHaveCount(2);
    await fits(page, s);
    await page.screenshot({ path: info.outputPath(`${s}-360.png`) });
  }
  // The editors.
  await page.goto('/#screen=trains');
  await page.getByRole('button', { name: 'New vehicle' }).click();
  await fits(page, 'vehicle editor');
  await page.goto('/#screen=trains');
  await page.getByRole('button', { name: 'New train' }).click();
  await fits(page, 'train builder');
  await page.goto('/#screen=drivers');
  await page.getByRole('button', { name: 'New driver' }).click();
  await page.getByRole('button', { name: '+ Add a vehicle' }).click();
  await fits(page, 'driver editor');
  await page.goto('/#screen=plan');
  await page.locator('details.staged summary').click();
  await fits(page, 'plan, change trains');

  // The map keeps its room: the panel and the map share the height, stacked.
  const panel = (await page.locator('#panel').boundingBox())!;
  const map = (await page.locator('#map').boundingBox())!;
  expect(map.y).toBeGreaterThanOrEqual(panel.y + panel.height - 1);
  expect(map.height).toBeGreaterThan(240);
  // Its layer list starts folded, so it does not cover the map.
  await expect(page.locator('details.layer-ctrl')).not.toHaveAttribute('open', '');
});

test('phone: Plans, Plan detail and Compare fit 360 px with 44 px controls', async ({ page }, info) => {
  await journey(page);
  await fits(page, 'plans');
  await page.screenshot({ path: info.outputPath('plans-360.png') });
  await page.getByRole('link', { name: /^Why/ }).first().click();
  await expect(page.getByRole('tab', { name: /Findings/ })).toBeVisible();
  await fits(page, 'detail');
  await page.getByRole('tab', { name: /Data/ }).click();
  await fits(page, 'detail, data');
  await page.screenshot({ path: info.outputPath('detail-360.png') });

  await page.route((u) => u.pathname === '/api/journeys/compare', (r) => {
    const ids: string[] = r.request().postDataJSON().trains.map((t: { id: string }) => t.id);
    const old: string[] = COMPARE.trains.map((t: { train: string }) => t.train);
    const remap = (id: string) => ids[old.indexOf(id)] ?? id;
    return r.fulfill({ json: { ...COMPARE, trains: COMPARE.trains.map((t: { train: string }) => ({ ...t, train: remap(t.train) })), rules: COMPARE.rules.map((x: { results: Record<string, string> }) => ({ ...x, results: Object.fromEntries(Object.entries(x.results).map(([k, v]) => [remap(k), v])) })) } });
  });
  await page.goto(page.url().replace(/screen=\w+/, 'screen=compare'));
  await expect(page.getByRole('heading', { name: 'Compare trains' })).toBeVisible();
  await fits(page, 'compare');
  await page.getByRole('checkbox', { name: /^Passenger EMU/ }).check();
  await page.getByRole('button', { name: 'Compare' }).click();
  await expect(page.getByRole('table')).toBeVisible();
  await fits(page, 'compare, table');
  await page.screenshot({ path: info.outputPath('compare-360.png') });
});
