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
