import AxeBuilder from '@axe-core/playwright';
import { expect, isPlanner, META, mockPlanner, test } from './fixtures';
import DATASETS from '../src/api/fixtures/datasets-prod.json' with { type: 'json' };
import type { Page } from '@playwright/test';
import { readFileSync } from 'node:fs';

const COMPARE = JSON.parse(readFileSync(new URL('./data/fx-compare.json', import.meta.url), 'utf8'));
const CHANGE_DATES = { dates: ['2027-01-01', '2027-06-13', '2027-12-12'].map((date, i) => ({ date, starts: i + 1, ends: i })) };
const DRIVER = { id: 'd1', code: 'D-017', pool: 'Antwerp', vehicles: [{ series: 'Vectron', valid_until: '2027-06-30' }], routes: [], languages: [{ language: 'nl', level: 'B1' }], systems: [] };
const saved = (label: string, n: number) => ({ id: `s${n}`, label, vehicles: [{ id: 'v1', label: 'Wagon', values: {} }], groups: [{ vehicle: 'v1', count: n }] });

/** The compare screen with three trains compared, ids remapped to the trains sent. */
async function compare(page: Page) {
  await page.route((u) => u.pathname === '/api/journeys/compare', (r) => {
    const ids: string[] = r.request().postDataJSON().trains.map((t: { id: string }) => t.id);
    const old: string[] = COMPARE.trains.map((t: { train: string }) => t.train);
    const remap = (id: string) => ids[old.indexOf(id)] ?? id;
    return r.fulfill({ json: { ...COMPARE, trains: COMPARE.trains.map((t: { train: string }) => ({ ...t, train: remap(t.train) })), rules: COMPARE.rules.map((x: { results: Record<string, string> }) => ({ ...x, results: Object.fromEntries(Object.entries(x.results).map(([k, v]) => [remap(k), v])) })) } });
  });
  await page.addInitScript((t) => localStorage.setItem('rr.trains', JSON.stringify(t)), [saved('Short freight', 5)]);
  await journey(page);
  await page.goto(page.url().replace('screen=plans', 'screen=compare'));
  await expect(page.getByRole('heading', { name: 'Compare trains' })).toBeVisible();
  await page.getByRole('checkbox', { name: /^Passenger EMU/ }).check();
  await page.getByRole('checkbox', { name: /^Short freight/ }).check();
  await page.getByRole('button', { name: 'Compare' }).click();
  await expect(page.getByRole('table')).toBeVisible();
}
const COVER = JSON.parse(readFileSync(new URL('./data/cover-simplon.json', import.meta.url), 'utf8'));
const COVER_DRIVERS = [{ id: 'd1', code: 'D-001', pool: 'Antwerp' }, { id: 'd2', code: 'D-002', pool: 'Basel' }, { id: 'd3', code: 'D-003', pool: 'Basel' }];
const NET_LEVELS = JSON.parse(readFileSync(new URL('./data/network-levels.json', import.meta.url), 'utf8'));
const NET_EDGE = JSON.parse(readFileSync(new URL('./data/network-edge.json', import.meta.url), 'utf8'));

// WCAG 2.1 AA on every screen and dialog, light and dark (#195): axe through Playwright. Each
// state is reached the way a user would, then checked whole, map controls included.
const TAGS = ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'];

async function check(page: Page, what: string) {
  // Let transitions and the theme settle before reading colours.
  await page.waitForTimeout(250);
  const res = await new AxeBuilder({ page }).withTags(TAGS).analyze();
  const found = res.violations.map((v) => `${v.id} (${v.impact}): ${v.help}\n${v.nodes.slice(0, 5).map((n) => `    ${n.target.join(' ')}  ${n.failureSummary?.split('\n')[1]?.trim() ?? ''}`).join('\n')}`);
  expect(found, `${what}:\n${found.join('\n')}`).toEqual([]);
}

async function journey(page: Page) {
  await page.goto('/#env=uat');
  for (const [name, text] of [['From', 'Antwerpen'], ['To', 'Milano']]) {
    await page.getByRole('combobox', { name }).fill(text);
    await expect(page.getByRole('option').first()).toBeVisible();
    await page.getByRole('combobox', { name }).press('Enter');
  }
  await page.getByLabel('With', { exact: true }).selectOption('example-container');
  await page.getByRole('button', { name: 'Find routes' }).click();
  await expect(page).toHaveURL(/screen=plans/);
}

for (const theme of ['light', 'dark'] as const) {
  test.describe(`a11y ${theme}`, () => {
    test.beforeEach(async ({ page }) => {
      await page.addInitScript((t) => localStorage.setItem('rr.theme', t), theme);
      await mockPlanner(page);
      await page.route((u) => isPlanner(u) && u.pathname === '/api/datasets', (r) => r.fulfill({ json: DATASETS }));
      await page.route((u) => isPlanner(u) && u.pathname === '/api/eratv', (r) => r.fulfill({ json: { lookup: true, stored: 0, ready: true, source: 'eratv' } }));
    });

    test('plan screen, empty and filled', async ({ page }) => {
      await page.goto('/');
      await expect(page.getByRole('combobox', { name: 'From' })).toBeVisible();
      await check(page, 'plan, empty');
      await page.getByRole('button', { name: 'Find routes' }).click();
      await expect(page.locator('.err-summary')).toBeVisible();
      await check(page, 'plan, with errors');
      await page.getByRole('combobox', { name: 'From' }).fill('Antw');
      await expect(page.getByRole('option').first()).toBeVisible();
      await check(page, 'plan, place suggestions open');
    });

    test('plans and plan detail', async ({ page }) => {
      await journey(page);
      await expect(page.locator('.plan-card').first()).toBeVisible();
      await check(page, 'plans');
      await page.getByRole('link', { name: 'Why C? Findings and data of plan 2' }).click();
      await expect(page.getByRole('tab', { name: /Findings/ })).toBeVisible();
      await check(page, 'plan detail, findings');
      await page.getByRole('tab', { name: /Data/ }).click();
      await check(page, 'plan detail, data');
    });

    test('plan detail: what differs from today on another date', async ({ page }) => {
      const answer = JSON.parse(readFileSync(new URL('./data/fx15-journeys.json', import.meta.url), 'utf8'));
      answer.closed_today = [{ kind: 'closed', element: 'http://example.org/fixtureland/sol-A-I', valid_until: '2098-12-31' }];
      await page.route((u) => isPlanner(u) && u.pathname === '/api/journeys', (r) => r.fulfill({ json: answer }));
      await page.goto('/#env=uat&screen=detail&plan=p-fx15&from=op:BE00ANR&to=op:IT00MIS&trn=Container+train+600+m+(example)&date=2099-06-01');
      await expect(page.getByRole('region', { name: /What differs on/ })).toBeVisible();
      await check(page, 'detail, what differs');
    });

    test('plan detail: who can drive it', async ({ page }) => {
      await page.route((u) => u.pathname === '/api/drivers/cover', (r) => r.fulfill({ json: COVER }));
      await page.addInitScript((d) => localStorage.setItem('rr.drivers', JSON.stringify(d)), COVER_DRIVERS);
      await journey(page);
      await page.getByRole('link', { name: 'Why C? Findings and data of plan 2' }).click();
      await page.getByRole('tab', { name: 'Drivers' }).click();
      await check(page, 'plan detail, drivers before the check');
      await page.getByRole('button', { name: 'Check who can drive this plan' }).click();
      await expect(page.getByText('Proposed cover').first()).toBeVisible();
      await check(page, 'plan detail, driver cover');
    });

    test('plan screen: handover places for a staged journey', async ({ page }) => {
      await page.goto('/#env=uat');
      await page.locator('details.staged > summary').click();
      await page.locator('#fac-add').click();
      await check(page, 'plan screen, handover form');
    });

    test('trains: list, train builder and vehicle editor', async ({ page }) => {
      await page.goto('/#screen=trains');
      await expect(page.getByRole('button', { name: 'New train' })).toBeVisible();
      await check(page, 'trains');
      await page.getByRole('button', { name: 'New train' }).click();
      await page.getByLabel('Name').fill('Container shuttle');
      await page.getByLabel('Add a vehicle').selectOption({ label: 'Electric locomotive, 4 axles' });
      await check(page, 'train builder');
      await page.goto('/#screen=trains');
      await page.getByRole('button', { name: 'New vehicle' }).click();
      await expect(page.locator('#veh-name')).toBeFocused();
      await check(page, 'vehicle editor');
    });

    test('date choices on the plan screen', async ({ page }) => {
      await page.route((u) => u.pathname === '/api/datasets/uat/change-dates', (r) => r.fulfill({ json: CHANGE_DATES }));
      await page.goto('/#env=uat');
      await expect(page.getByRole('list', { name: 'The data changes on' })).toBeVisible();
      await page.getByRole('list', { name: 'The data changes on' }).getByRole('button').first().click();
      await check(page, 'plan, date chosen');
    });

    test('a long request and a planner problem', async ({ page }) => {
      let n = 0;
      await page.route((u) => u.pathname === '/api/journeys', async (r) => {
        if (n++ === 0) { await new Promise((res) => setTimeout(res, 3000)); return r.fulfill({ status: 429, json: {} }).catch(() => undefined); }
        return r.fulfill({ status: 503, json: {}, headers: { 'Retry-After': '30' } });
      });
      await journey(page);
      await expect(page.getByRole('button', { name: 'Cancel' })).toBeVisible();
      await check(page, 'plans, finding routes');
      await page.getByRole('button', { name: 'Cancel' }).click();
      await page.getByRole('button', { name: 'Ask again' }).click();
      await expect(page.getByRole('alert')).toContainText('busy');
      await check(page, 'plans, planner busy');
    });

    test('compare trains', async ({ page }) => {
      await compare(page);
      await check(page, 'compare');
    });

    test('drivers: list and editor', async ({ page }) => {
      await page.addInitScript((d) => localStorage.setItem('rr.drivers', JSON.stringify(d)), [DRIVER]);
      await page.goto('/#screen=drivers');
      await expect(page.getByRole('heading', { name: 'Drivers', level: 2 })).toBeVisible();
      await check(page, 'drivers');
      await page.getByRole('button', { name: 'New driver' }).click();
      await page.getByRole('button', { name: '+ Add a vehicle' }).click();
      await page.getByRole('button', { name: '+ Add route knowledge' }).click();
      await check(page, 'driver editor');
    });

    test('network view and a section\'s findings', async ({ page }) => {
      await page.route((u) => u.pathname.startsWith('/api/network/'), (r) => r.fulfill({ json: new URL(r.request().url()).pathname === '/api/network/edge' ? NET_EDGE : NET_LEVELS }));
      await page.goto('/#screen=network&env=uat');
      await expect(page.locator('.net-status[data-drawn="true"]')).toBeAttached();
      await check(page, 'network');
      await page.locator('.maplibregl-canvas').click();
      await expect(page.locator('.net-edge')).toBeVisible();
      await check(page, 'network, section findings');
    });

    test('help and the first-run guide', async ({ page }) => {
      await page.goto('/#screen=help&topic=levels');
      await expect(page.locator('#help-levels-title')).toBeFocused();
      await check(page, 'help');
      await page.getByRole('button', { name: 'Show the first-run guide' }).click();
      await expect(page.getByRole('dialog', { name: 'Where from, where to' })).toBeVisible();
      await check(page, 'first-run guide, step 1');
      await page.getByRole('button', { name: 'Next' }).click();
      await page.getByRole('button', { name: 'Next' }).click();
      await expect(page.getByRole('dialog', { name: 'Reading a plan' })).toBeVisible();
      await check(page, 'first-run guide, step 3');
    });

    test('about and the disclaimer', async ({ page }) => {
      await page.goto('/#screen=about');
      await expect(page.locator('#about-news')).toBeVisible();
      await check(page, 'about');
      await page.evaluate(() => { localStorage.removeItem('rr.disclaimer'); sessionStorage.setItem('rr.disclaimerTest', '1'); });
      await page.reload();
      await expect(page.getByRole('dialog', { name: 'Before you start' })).toBeVisible();
      await check(page, 'disclaimer');
    });

    test('demo notice and new data loading (#411)', async ({ page }) => {
      await page.route((u) => u.pathname === '/api/meta', (r) => r.fulfill({ json: { ...META, demo: true, environments: META.environments.map((e) => ({ ...e, rebuilding: e.id === 'prod' })) } }));
      await page.goto('/#env=prod');
      await expect(page.getByRole('region', { name: 'This is a demo' })).toBeVisible();
      await expect(page.getByText(/^New RINF data is being loaded/)).toBeVisible();
      await check(page, 'demo notice');
    });

    test('datasets dialog', async ({ page }) => {
      await page.goto('/');
      await page.getByRole('button', { name: 'data 2026-11-28' }).click();
      await expect(page.getByRole('dialog')).toBeVisible();
      await check(page, 'datasets dialog');
    });

    test('staged plans and a staged plan\'s detail', async ({ page }) => {
      await page.goto('/#env=uat&screen=plans&from=op:BE00ANR&to=op:IT00MIS&trn=Container+train+600+m+(example)&alt=Passenger+EMU%252C+6+cars+(example)&hnd=tc');
      await expect(page.getByRole('heading', { name: '3 plans found' })).toBeVisible();
      await check(page, 'staged plans');
      await page.getByRole('article', { name: 'Plan 1' }).getByRole('link').first().click();
      await expect(page.getByRole('tab', { name: /Findings/ })).toBeVisible();
      await check(page, 'staged plan detail');
    });

    test('the print sheet', async ({ page }) => {
      await page.addInitScript(() => { window.print = () => {}; });
      await journey(page);
      await page.getByRole('link', { name: 'Why C? Findings and data of plan 2' }).click();
      await page.getByRole('button', { name: 'Print or save as PDF' }).click();
      await expect(page.locator('.print-sheet')).toHaveCount(1);
      await page.emulateMedia({ media: 'print' });
      await expect(page.locator('.print-sheet')).toBeVisible();
      await check(page, 'print sheet');
    });
  });
}

// Keyboard (WCAG 2.1.1, 2.4.3, 2.4.7): every stop on every screen shows a focus ring and has a
// name, and a screen opened from inside the panel puts focus on its title, not on the page.
async function tabStops(page: Page) {
  // Start at the top of the page, where the skip link is the first stop, or of an open dialog.
  await page.evaluate(() => { document.querySelectorAll('[data-tab-seen]').forEach((e) => e.removeAttribute('data-tab-seen')); (document.querySelector<HTMLElement>('dialog[open] .dlg-close') ?? document.querySelector<HTMLElement>('a.skip'))!.focus(); });
  // …reached by keyboard, so :focus-visible applies to it too.
  await page.keyboard.press('Tab');
  await page.keyboard.press('Shift+Tab');
  const stops: { id: string; ring: boolean; named: boolean; visible: boolean }[] = [];
  for (let i = 0; i < 150; i++) {
    if (i) await page.keyboard.press('Tab');
    const info = await page.evaluate(() => {
      const e = document.activeElement as HTMLElement | null;
      if (!e || e === document.body || e.hasAttribute('data-tab-seen')) return null;
      e.setAttribute('data-tab-seen', '');
      const cs = getComputedStyle(e);
      const r = e.getBoundingClientRect();
      const named = !!(e.getAttribute('aria-label') || e.getAttribute('aria-labelledby') || e.getAttribute('title')
        || (e as HTMLInputElement).labels?.length || e.textContent?.trim());
      return {
        id: `${e.tagName.toLowerCase()}${e.id ? `#${e.id}` : ''}.${String(e.className).split(' ')[0]} "${(e.textContent ?? '').trim().slice(0, 30)}"`,
        ring: (cs.outlineStyle !== 'none' && parseFloat(cs.outlineWidth) > 0) || cs.boxShadow !== 'none',
        named, visible: r.width > 0 && r.height > 0 && cs.visibility !== 'hidden',
      };
    });
    if (!info) break;
    stops.push(info);
  }
  return stops;
}

test('a11y keyboard: focus is visible and named on every screen, and follows a screen change', async ({ page }) => {
  await mockPlanner(page);
  const bad: string[] = [];
  const audit = async (what: string) => {
    const stops = await tabStops(page);
    // Help and About are dialogs: their stops are the dialog's own.
    expect(stops.length, what).toBeGreaterThan(['help', 'about'].includes(what) ? 3 : 10);
    for (const s of stops) {
      if (!s.ring) bad.push(`${what}: no focus ring on ${s.id}`);
      if (!s.named) bad.push(`${what}: no name on ${s.id}`);
      if (!s.visible) bad.push(`${what}: focus on a hidden element ${s.id}`);
    }
  };
  for (const s of ['plan', 'trains', 'drivers', 'network', 'help', 'about']) {
    await page.goto(`/#env=uat&screen=${s}`);
    await expect(page.locator('#screen-title')).toBeAttached();
    await page.waitForTimeout(200);
    await audit(s);
  }
  await journey(page);
  await expect(page.locator('#screen-title')).toBeFocused();
  await expect(page.locator('#screen-title')).toHaveText('Plans');
  await audit('plans');
  await page.getByRole('link', { name: 'Why C? Findings and data of plan 2' }).click();
  await expect(page.locator('#screen-title')).toBeFocused();
  await audit('detail');
  await page.getByRole('link', { name: /All 4 plans/ }).click();
  await expect(page.locator('#screen-title')).toBeFocused();
  expect(bad).toEqual([]);
});


// Reflow (WCAG 1.4.10): at 400 % zoom (320 px wide) and 200 % (720 × 450) no screen scrolls
// sideways; the screen list scrolls within its own bar.
for (const size of [{ width: 320, height: 256 }, { width: 720, height: 450 }]) {
  test(`a11y reflow at ${size.width} px`, async ({ page }) => {
    await page.setViewportSize(size);
    await mockPlanner(page);
    const wide = () => page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    for (const s of ['plan', 'trains', 'drivers', 'network', 'help', 'about']) {
      await page.goto(`/#screen=${s}`);
      await expect(page.locator('#screen-title')).toBeAttached();
      expect(await wide(), s).toBeLessThanOrEqual(0);
    }
    await journey(page);
    await expect(page.locator('.plan-card').first()).toBeVisible();
    expect(await wide(), 'plans').toBeLessThanOrEqual(0);
    await page.getByRole('link', { name: 'Why C? Findings and data of plan 2' }).click();
    await expect(page.getByRole('tab', { name: /Findings/ })).toBeVisible();
    expect(await wide(), 'detail').toBeLessThanOrEqual(0);
    await page.goto('/#screen=help');
    await page.getByRole('button', { name: 'Show the first-run guide' }).click();
    await expect(page.getByRole('dialog')).toBeVisible();
    expect(await wide(), 'guide').toBeLessThanOrEqual(0);
    const box = await page.getByRole('dialog').boundingBox();
    expect(box!.x, 'guide fits').toBeGreaterThanOrEqual(0);
    expect(box!.x + box!.width, 'guide fits').toBeLessThanOrEqual(size.width);
  });

  test(`a11y reflow at ${size.width} px: compare`, async ({ page }) => {
    await page.setViewportSize(size);
    await mockPlanner(page);
    await compare(page);
    expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth), 'compare').toBeLessThanOrEqual(0);
  });
}
