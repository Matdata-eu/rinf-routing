import { readFileSync } from 'node:fs';
import { expect, mockPlanner, test } from './fixtures';
import type { Page } from '@playwright/test';

// The Network view (#159) against POST /api/network/levels (shape of PR 209) and
// /api/network/edge: a synthetic Fixtureland-like box with one edge per level and one without a
// track. Alpha – Bravo (level E) runs along the map's centre line, so a click there hits it.
const LEVELS = JSON.parse(readFileSync(new URL('./data/network-levels.json', import.meta.url), 'utf8'));
const EDGE = JSON.parse(readFileSync(new URL('./data/network-edge.json', import.meta.url), 'utf8'));

async function setup(page: Page, levels: { status: number; json?: unknown } = { status: 200, json: LEVELS }) {
  await mockPlanner(page);
  const asked: { path: string; body: Record<string, unknown> }[] = [];
  await page.route((u) => u.pathname.startsWith('/api/network/'), (r) => {
    const path = new URL(r.request().url()).pathname;
    asked.push({ path, body: r.request().postDataJSON() });
    if (path === '/api/network/edge') return r.fulfill({ json: EDGE });
    return r.fulfill({ status: levels.status, json: levels.json ?? { detail: 'not implemented' } });
  });
  await page.goto('/#screen=network&env=uat');
  return asked;
}
const canvas = (page: Page) => page.locator('.maplibregl-canvas');
/** The levels answer is on the map: a click finds its sections. */
const drawn = (page: Page) => expect(page.locator('.net-status[data-drawn="true"]')).toBeAttached();

test('network: the view is coloured by level, with counts and a filter per level', async ({ page }) => {
  const asked = await setup(page);
  await expect(page.getByRole('heading', { name: 'Network' })).toBeVisible();
  await expect(page.getByText('6 sections in view for')).toBeVisible();
  await drawn(page);
  const req = asked.find((a) => a.path === '/api/network/levels')!.body;
  expect(req.env).toBe('uat');
  expect((req.bbox as number[]).length).toBe(4);
  expect(req.limit).toBe(8000);
  expect((req.train as { label: string }).label).toBe(await page.getByLabel('Train').inputValue());
  await expect(page.getByLabel(/^A · Compatible/)).toBeChecked();
  await expect(page.locator('label[for="net-lvl-A"]')).toContainText('(2)');
  await expect(page.locator('label[for="net-lvl-unknown"]')).toContainText('(1)');
  await expect(page.getByText('Zoom in to see them all')).toBeVisible();
  await page.getByLabel(/^E · Not compatible/).uncheck();
  // Hidden level E: a click on its edge now lands on empty map and sets a journey start.
  await canvas(page).click();
  await expect(page.getByText(/^From 50\.00\d\d \/ 10\.00\d\d\./)).toBeVisible();
  expect(asked.filter((a) => a.path === '/api/network/edge')).toHaveLength(0);
});

test('network: a section shows why it has its level', async ({ page }) => {
  const asked = await setup(page);
  await expect(page.getByText('6 sections in view for')).toBeVisible();
  await drawn(page);
  await canvas(page).click();
  const box = page.locator('.net-edge');
  await expect(box.getByRole('heading', { name: 'Track alpha-bravo' })).toBeVisible();
  await expect(box.getByText('The track gauge is 1668 mm; the train needs 1435 mm.')).toBeVisible();
  await expect(box.getByText('RINF: 1668 mm · Train: 1435 mm')).toBeVisible();
  await expect(box.getByText('1 other rule passes.')).toBeVisible();
  await expect(box.getByText(/The map shows/)).toHaveCount(0); // same level as the map
  // Worst first: the gauge (E) before the train length (C).
  await expect(box.locator('li').first()).toContainText('track gauge');
  const edge = asked.find((a) => a.path === '/api/network/edge')!.body;
  expect(edge).toMatchObject({ env: 'uat', id: 'urn:fx:track/alpha-bravo' });
  await box.getByRole('button', { name: 'Close section details' }).click();
  await expect(box).toBeHidden();
});

test('network: sections in view open their findings from the keyboard (#397)', async ({ page }) => {
  const asked = await setup(page);
  await expect(page.getByText('6 sections in view for')).toBeVisible();
  const list = page.getByRole('list', { name: 'Sections in view' });
  // One entry per track, lowest level first; the section without a track has nothing to check.
  await expect(list.getByRole('button')).toHaveText([/E · .*Track alpha-bravo/, /C · .*Track echo-foxtrot/, /B · .*Track delta-echo/, /A · .*Track (bravo-charlie|charlie-delta)/, /A · .*Track (bravo-charlie|charlie-delta)/]);
  const first = list.getByRole('button', { name: /alpha-bravo/ });
  await first.focus();
  await page.keyboard.press('Enter');
  const box = page.locator('.net-edge');
  const title = box.getByRole('heading', { name: 'Track alpha-bravo' });
  await expect(title).toBeFocused();
  await expect(box.getByText('The track gauge is 1668 mm; the train needs 1435 mm.')).toBeVisible();
  // Still there once the findings have replaced the loading line.
  await expect(title).toBeFocused();
  await expect(first).toHaveAttribute('aria-current', 'true');
  expect(asked.find((a) => a.path === '/api/network/edge')!.body).toMatchObject({ id: 'urn:fx:track/alpha-bravo' });
  // Closing the findings brings focus back to the entry that opened them.
  await page.keyboard.press('Tab');
  await expect(box.getByRole('button', { name: 'Close section details' })).toBeFocused();
  await page.keyboard.press('Enter');
  await expect(box).toBeHidden();
  await expect(first).toBeFocused();
  await expect(first).not.toHaveAttribute('aria-current');
  // The level filter applies to the list too.
  await page.getByLabel(/^E · Not compatible/).uncheck();
  await expect(list.getByRole('button', { name: /alpha-bravo/ })).toHaveCount(0);
  await expect(list.getByRole('button')).toHaveCount(4);
});

test('network: a long list of sections shows ten, then more on request', async ({ page }) => {
  const base = LEVELS.features[0];
  const many = { ...LEVELS, features: Array.from({ length: 25 }, (_, i) => ({ ...base, id: `urn:fx:track/t${i}`, properties: { ...base.properties, track: `urn:fx:track/t${i}` } })) };
  await setup(page, { status: 200, json: many });
  const list = page.getByRole('list', { name: 'Sections in view' });
  await expect(list.getByRole('button')).toHaveCount(10);
  await page.getByRole('button', { name: 'Show 15 more' }).click();
  await expect(list.getByRole('button')).toHaveCount(25);
  await expect(list.getByRole('button').nth(10)).toBeFocused();
  await expect(page.getByRole('button', { name: /^Show \d+ more$/ })).toBeHidden();
});

test('network: two clicks on the map plan a journey between them', async ({ page }) => {
  await setup(page);
  await expect(page.getByText('6 sections in view for')).toBeVisible();
  await drawn(page);
  const c = await canvas(page).boundingBox();
  await canvas(page).click({ position: { x: 20, y: 20 } });
  await canvas(page).click({ position: { x: c!.width - 200, y: c!.height - 120 } });
  await expect(page.getByText(/^From .* to .*\.$/)).toBeVisible();
  const train = await page.getByLabel('Train').inputValue();
  await page.getByRole('button', { name: 'Plan this journey' }).click();
  await expect(page).toHaveURL(/#env=uat&from=/);
  const hash = new URLSearchParams(new URL(page.url()).hash.slice(1));
  expect(hash.get('from')).toMatch(/^-?\d+(\.\d+)?\/-?\d+(\.\d+)?$/);
  expect(hash.get('to')).toMatch(/^-?\d+(\.\d+)?\/-?\d+(\.\d+)?$/);
  expect(hash.get('trn')).toBe(train);
});

test('network: says so when the planner cannot colour the network yet', async ({ page }) => {
  await setup(page, { status: 501 });
  await expect(page.getByRole('alert')).toHaveText('The planner cannot colour the network yet.');
});
