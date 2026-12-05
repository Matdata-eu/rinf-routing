import { expect, mapAt, mockPlanner, test, unfold } from './fixtures';
import type { Page } from '@playwright/test';

const CURATED = [
  { iri: 'urn:fac:bakar', label: 'Bakar terminal', uopid: 'HR00BAK', kinds: ['transloading'], source: 'curated', place: { iri: 'urn:op:HR00BAK', lon: 14.53, lat: 45.30 } },
  { iri: 'urn:fac:nowhere', label: 'Unmatched', kinds: ['traction_change'], source: 'curated', place: null },
];
const MINE = [{ label: 'Terminal Nord', kinds: ['traction_change'], source: 'user', place: { iri: 'urn:op:X', lon: 7.6, lat: 47.55 } }];

async function open(page: Page, answer: { status: number; json?: unknown }) {
  await mockPlanner(page);
  const asked: string[] = [];
  await page.route((u) => u.pathname === '/api/facilities', (r) => { asked.push(r.request().url()); return r.fulfill({ status: answer.status, json: answer.json ?? { detail: 'not yet' } }); });
  await page.addInitScript((m) => localStorage.setItem('rr.facilities', JSON.stringify(m)), MINE);
  await page.goto('/#env=uat');
  await expect(page.getByRole('heading', { name: 'Where from, where to, with what?' })).toBeVisible();
  return asked;
}

test('curated and own handover places are drawn, and the layer can be turned off', async ({ page }) => {
  const asked = await open(page, { status: 200, json: CURATED });
  // The unmatched facility has no position, so two are drawn.
  await expect(page.locator('#map')).toHaveAttribute('data-facilities', '2');
  expect(asked[0]).toContain('env=uat');
  await unfold(page.locator('details.layer-ctrl'));
  const toggle = page.getByRole('checkbox', { name: 'Handover places' });
  await expect(toggle).toBeChecked();
  await toggle.uncheck();
  await expect(toggle).not.toBeChecked();
});

test('without a curated list (501) the own places are still drawn, and follow the list', async ({ page }) => {
  await open(page, { status: 501 });
  await expect(page.locator('#map')).toHaveAttribute('data-facilities', '1');
  await page.locator('details.staged summary').click();
  await page.getByRole('button', { name: 'Remove Terminal Nord' }).click();
  await expect(page.locator('#map')).toHaveAttribute('data-facilities', '0');
});

test('a map click while adding a handover place takes the nearest operational point', async ({ page }) => {
  await open(page, { status: 501 });
  await page.route((u) => u.pathname === '/api/places/nearest', (r) => r.fulfill({ json: { iri: 'http://data.europa.eu/949/functionalInfrastructure/operationalPoints/CH00BSL', label: 'Basel SBB RB', uopid: 'CH00BSL', country: 'CH', lon: 7.61, lat: 47.54 } }));
  await page.locator('details.staged summary').click();
  await page.getByRole('button', { name: '+ Add a handover place' }).click();
  await page.locator('#map canvas').click({ position: await mapAt(page, 0.4, 0.5) });
  await expect(page.locator('#my-facilities').getByRole('combobox', { name: 'Place' })).toHaveValue(/Basel SBB RB/);
  await expect(page.getByLabel('Name', { exact: true })).toHaveValue('Basel SBB RB');
  // The journey's endpoints are left alone.
  await expect(page.getByRole('combobox', { name: 'From' })).toHaveValue('');
  await page.getByRole('button', { name: 'Add place' }).click();
  const stored = await page.evaluate(() => JSON.parse(localStorage.getItem('rr.facilities') ?? '[]'));
  expect(stored[1]).toMatchObject({ label: 'Basel SBB RB', uopid: 'CH00BSL', place: { lon: 7.61, lat: 47.54 } });
  await expect(page.locator('#map')).toHaveAttribute('data-facilities', '2');
});
