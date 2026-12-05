import { readFileSync } from 'node:fs';
import { expect, mockPlanner, test } from './fixtures';
import type { Page } from '@playwright/test';

// Driver cover on Plan detail (#236) against a LegCover answer in the ADR 0016 shape for the
// example plan via the Simplon: D-001 to Aachen, D-002 on to Domodossola, nobody into Italy.
const COVER = JSON.parse(readFileSync(new URL('./data/cover-simplon.json', import.meta.url), 'utf8'));
const DRIVERS = [
  { id: 'd1', code: 'D-001', name: 'An Peeters', pool: 'Antwerp', languages: [{ lang: 'nl', level: 'native' }, { lang: 'de', level: 'B1' }] },
  { id: 'd2', code: 'D-002', pool: 'Basel', languages: [{ lang: 'de', level: 'native' }] },
  { id: 'd3', code: 'D-003', pool: 'Basel' },
];

async function openDetail(page: Page, cover: { status: number; json?: unknown } = { status: 200, json: COVER }, drivers: unknown[] = DRIVERS) {
  await mockPlanner(page);
  const asked: Record<string, unknown>[] = [];
  await page.route((u) => u.pathname === '/api/drivers/cover', (r) => { asked.push(r.request().postDataJSON()); return r.fulfill({ status: cover.status, json: cover.json ?? { detail: 'not implemented' } }); });
  await page.addInitScript((d) => localStorage.setItem('rr.drivers', JSON.stringify(d)), drivers);
  await page.goto('/#env=uat');
  for (const [name, text] of [['From', 'Antwerpen'], ['To', 'Milano']]) {
    await page.getByRole('combobox', { name }).fill(text);
    await page.getByRole('combobox', { name }).press('Enter');
  }
  await page.getByLabel('With', { exact: true }).selectOption('example-container');
  await page.getByRole('button', { name: 'Find routes' }).click();
  await page.getByRole('link', { name: 'Why C? Findings and data of plan 2' }).click();
  await page.getByRole('tab', { name: 'Drivers' }).click();
  return asked;
}

test('driver cover: who drives where, the driver changes and the gap', async ({ page }) => {
  const asked = await openDetail(page);
  await page.getByLabel('Which drivers').selectOption('Basel');
  await page.getByLabel('Which drivers').selectOption('');
  await page.getByRole('button', { name: 'Check who can drive this plan' }).click();

  const panel = page.getByRole('tabpanel');
  await expect(panel.getByRole('listitem').filter({ hasText: 'drives from' })).toHaveText([
    'D-001 drives from Antwerpen to Aachen, then a driver change at Aachen.',
    'D-002 drives from Aachen to Domodossola.',
  ]);
  const gaps = panel.getByRole('group', { name: 'Gaps' });
  await expect(gaps).toContainText('One stretch no driver can take:');
  await expect(gaps).toContainText('Domodossola – Milano, 146 km (needs IT): language level too low (2), no route knowledge (1), not trained on the train protection (1)');

  const table = panel.getByRole('table', { name: 'Who can drive each stretch of this plan' });
  await expect(table.getByRole('row')).toHaveCount(3);
  await expect(table.getByRole('row').nth(1)).toContainText('D-002'); // most km first
  await expect(table.getByRole('row').nth(1).getByRole('cell').nth(0)).toContainText('language level too low');
  await expect(table.getByRole('columnheader').nth(4)).toContainText('Domodossola – Milano, 146 km, no driver');

  // What was sent: the plan, the train and the drivers without names or the browser's labels.
  const body = asked[0] as { env: string; plan: { id: string }; trains: unknown[]; drivers: Record<string, unknown>[] };
  expect(body.env).toBe('uat');
  expect(body.plan.id).toBe('simplon');
  expect(body.trains).toHaveLength(1);
  expect(body.drivers.map((d) => d.code)).toEqual(['D-001', 'D-002', 'D-003']);
  expect(body.drivers[0]).not.toHaveProperty('name');
});

test('driver cover: one pool only, and a planner that cannot check yet', async ({ page }) => {
  const asked = await openDetail(page, { status: 501 });
  await page.getByLabel('Which drivers').selectOption('Basel');
  await page.getByRole('button', { name: 'Check who can drive this plan' }).click();
  await expect(page.getByRole('alert')).toHaveText('The planner cannot check drivers yet.');
  expect((asked[0].drivers as { code: string }[]).map((d) => d.code)).toEqual(['D-002', 'D-003']);
});

test('driver cover: without drivers, points to the Drivers screen', async ({ page }) => {
  await openDetail(page, undefined, []);
  await page.getByRole('tabpanel').getByRole('link', { name: 'Drivers screen' }).click();
  await expect(page.getByRole('heading', { name: 'Drivers', level: 2 })).toBeVisible();
});
