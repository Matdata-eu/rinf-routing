import AxeBuilder from '@axe-core/playwright';
import { expect, isPlanner, mockPlanner, test } from './fixtures';
import DATASETS from '../src/api/fixtures/datasets-prod.json' with { type: 'json' };
import type { Page } from '@playwright/test';
import { readFileSync } from 'node:fs';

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

    test('network view and a section\'s findings', async ({ page }) => {
      await page.route((u) => u.pathname.startsWith('/api/network/'), (r) => r.fulfill({ json: new URL(r.request().url()).pathname === '/api/network/edge' ? NET_EDGE : NET_LEVELS }));
      await page.goto('/#screen=network&env=uat');
      await expect(page.locator('.net-status[data-drawn="true"]')).toBeAttached();
      await check(page, 'network');
      await page.locator('.maplibregl-canvas').click();
      await expect(page.locator('.net-edge')).toBeVisible();
      await check(page, 'network, section findings');
    });

    test('datasets dialog and placeholder screens', async ({ page }) => {
      await page.goto('/');
      await page.getByRole('button', { name: 'data 2026-11-28' }).click();
      await expect(page.getByRole('dialog')).toBeVisible();
      await check(page, 'datasets dialog');
      await page.keyboard.press('Escape');
      for (const s of ['drivers']) {
        await page.goto(`/#screen=${s}`);
        await expect(page.locator('#screen-title')).toBeVisible();
        await check(page, s);
      }
    });
  });
}


// Reflow (WCAG 1.4.10): at 400 % zoom (320 px wide) and 200 % (720 × 450) no screen scrolls
// sideways; the screen list scrolls within its own bar.
for (const size of [{ width: 320, height: 256 }, { width: 720, height: 450 }]) {
  test(`a11y reflow at ${size.width} px`, async ({ page }) => {
    await page.setViewportSize(size);
    await mockPlanner(page);
    const wide = () => page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    for (const s of ['plan', 'trains', 'network']) {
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
  });
}
