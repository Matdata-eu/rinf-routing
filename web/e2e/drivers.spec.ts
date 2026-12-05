import { readFileSync } from 'node:fs';
import { expect, META, mockPlanner, test } from './fixtures';
import type { Page } from '@playwright/test';
import type { Meta } from '../src/api/types';

// The driver table (#196): kept in this browser only, in the Driver shape of ADR 0016.
const ETCS = 'http://data.europa.eu/949/concepts/etcs-levels/';
const meta = { ...META, rules: [
  { iri: 'r:etcsLevel', key: 'etcsLevel', label: 'ETCS', category: 'technical', derogable: false,
    vehicle: [{ key: 'etcsLevel', path: 'era:etcsLevel', label: 'ETCS level', datatype: 'concept', multiple: true, group: 'Signalling',
      values: [{ iri: `${ETCS}none`, label: 'No ETCS installed', without: true }, { iri: `${ETCS}1`, label: 'ETCS level 1' }, { iri: `${ETCS}2`, label: 'ETCS level 2' }] }] },
] } as unknown as Meta;
const stored = (page: Page) => page.evaluate(() => JSON.parse(localStorage.getItem('rr.drivers') ?? '[]'));

async function open(page: Page, drivers?: unknown[]) {
  await mockPlanner(page, meta);
  if (drivers) await page.addInitScript((d) => localStorage.setItem('rr.drivers', JSON.stringify(d)), drivers);
  await page.goto('/#screen=drivers');
  await expect(page.getByRole('heading', { name: 'Drivers', level: 2 })).toBeVisible();
}

test('drivers: add a driver with vehicles, route knowledge, systems and languages', async ({ page }) => {
  await open(page);
  await expect(page.getByText('No drivers yet.')).toBeVisible();
  await page.getByRole('button', { name: 'New driver' }).click();
  await expect(page.getByLabel('Code')).toBeFocused();
  await page.getByLabel('Code').fill('D-017');
  await page.getByLabel('Name (optional)').fill('Jan Peeters');
  await page.getByLabel('Pool (optional)').fill('Antwerp');

  await page.getByRole('button', { name: '+ Add a vehicle' }).click();
  await expect(page.getByLabel('Vehicle 1')).toBeFocused(); // the new row's first control
  await expect(page.getByLabel('Vehicle 1')).toHaveValue('series'); // no vehicles of my own yet
  await page.getByLabel('Series').fill('Vectron');
  await page.getByRole('button', { name: '+ Add a vehicle' }).click();
  await page.getByLabel('Vehicle 2').selectOption('eratv');
  await page.getByLabel('ERATV type id').fill('12-091-0001-4-001');
  await page.locator('#drv-vehicles .drv-row').nth(1).getByLabel('Valid until').fill('2027-06-30');

  await page.getByRole('button', { name: '+ Add route knowledge' }).click();
  await page.getByLabel('Route 1').selectOption('line');
  await page.getByLabel('Line number').fill('36');
  await page.getByLabel('Country').selectOption('BE');
  await page.getByRole('button', { name: '+ Add route knowledge' }).click();
  await page.getByLabel('Route 2').selectOption('between');
  for (const [name, text] of [['From', 'Antwerpen'], ['To', 'Liège']]) {
    await page.getByRole('combobox', { name }).fill(text);
    await expect(page.getByRole('listbox', { name: `${name} suggestions` }).getByRole('option').first()).toBeVisible();
    await page.getByRole('combobox', { name }).press('Enter');
  }
  await page.getByRole('button', { name: '+ Add route knowledge' }).click();
  await page.getByLabel('Section of line IRI').fill('http://data.europa.eu/949/functionalInfrastructure/sectionsOfLine/BE_36_1');

  await page.getByRole('button', { name: '+ Add a system' }).click();
  await expect(page.getByLabel('System 1').locator('option')).toHaveText(['ETCS level 1', 'ETCS level 2']); // not "No ETCS"
  await page.getByLabel('System 1').selectOption({ label: 'ETCS level 2' });
  await page.getByRole('button', { name: '+ Add a language' }).click();
  await page.getByLabel('Language 1').selectOption('nl');
  await page.getByLabel('Level').selectOption('native');
  await page.getByRole('button', { name: '+ Add a language' }).click();
  await page.getByLabel('Language 2').selectOption('fr');
  await page.locator('#drv-languages .drv-row').nth(1).getByLabel('Level').selectOption('B1');

  await page.getByRole('button', { name: 'Add driver' }).click();
  await expect(page.getByRole('status')).toHaveText('Added D-017.');
  const card = page.getByRole('list', { name: 'Drivers (1)' }).getByRole('listitem');
  await expect(card).toContainText('D-017 · Jan Peeters');
  await expect(card).toContainText('Category B · pool Antwerp · 2 vehicles · 3 routes · 1 system · NL native, FR B1');
  await expect(page.getByRole('button', { name: 'Edit D-017' })).toBeFocused();

  const [d] = await stored(page);
  expect(d).toMatchObject({
    code: 'D-017', name: 'Jan Peeters', category: 'B', pool: 'Antwerp',
    vehicles: [{ series: 'Vectron' }, { eratv: '12-091-0001-4-001', valid_until: '2027-06-30' }],
    routes: [{ kind: 'line', line_id: '36', country: 'BE' }, { kind: 'between' }, { kind: 'section', section: 'http://data.europa.eu/949/functionalInfrastructure/sectionsOfLine/BE_36_1' }],
    systems: [{ system: `${ETCS}2` }],
    languages: [{ lang: 'nl', level: 'native' }, { lang: 'fr', level: 'B1' }],
  });
  expect(d.routes[1].from_op).toMatch(/^http/);
  // Never in the link.
  expect(page.url()).not.toContain('D-017');

  // Edit again: the places read as names.
  await page.getByRole('button', { name: 'Edit D-017' }).click();
  await expect(page.getByRole('heading', { name: 'Driver D-017' })).toBeVisible();
  await expect(page.getByRole('combobox', { name: 'From' })).toHaveValue(/Antwerpen/);
  await page.getByRole('button', { name: 'Cancel' }).click();
  await expect(page.getByRole('button', { name: 'Edit D-017' })).toBeFocused();
});

test('drivers: says what to fix, and keeps codes unique', async ({ page }) => {
  await open(page, [{ id: 'd1', code: 'D-001' }]);
  await page.getByRole('button', { name: 'New driver' }).click();
  await page.getByRole('button', { name: '+ Add route knowledge' }).click();
  await page.getByRole('button', { name: 'Add driver' }).click();
  await expect(page.getByRole('alert')).toContainText('2 things to fix:');
  await expect(page.getByLabel('Code')).toBeFocused();
  await expect(page.getByLabel('Code')).toHaveAttribute('aria-invalid', 'true');
  await expect(page.getByText('Give the driver a code.').first()).toBeVisible();
  await page.getByLabel('Code').fill('D-001');
  await page.getByRole('button', { name: 'Remove route knowledge 1' }).click();
  await page.getByRole('button', { name: 'Add driver' }).click();
  await expect(page.getByRole('alert')).toContainText('Another driver already has the code D-001.');
  await page.getByLabel('Code').fill('D-002');
  await page.getByRole('button', { name: 'Add driver' }).click();
  await expect(page.getByRole('list', { name: 'Drivers (2)' })).toBeVisible();
});

test('drivers: pools, remove with undo, export and import as JSON', async ({ page }) => {
  await open(page, [
    { id: 'd1', code: 'D-001', name: 'An', pool: 'Antwerp', labels: { x: 'y' } },
    { id: 'd2', code: 'D-002', pool: 'Gent', languages: [{ lang: 'nl', level: 'C1' }] },
    { id: 'd3', code: 'D-003', pool: 'Antwerp' },
  ]);
  await page.getByLabel('Pool').selectOption('Antwerp');
  await expect(page.getByRole('list', { name: 'Drivers (2)' }).getByRole('heading')).toHaveText(['D-001 · An', 'D-003']);
  await page.getByLabel('Pool').selectOption('');

  await page.getByRole('button', { name: 'Remove D-002' }).click();
  await expect(page.getByRole('status')).toContainText('Removed D-002.');
  await expect(page.getByRole('list', { name: 'Drivers (2)' })).toBeVisible();
  await page.getByRole('button', { name: 'Undo' }).click();
  await expect(page.getByRole('list', { name: 'Drivers (3)' })).toBeVisible();

  const dl = page.waitForEvent('download');
  await page.getByRole('button', { name: 'Export as JSON' }).click();
  const file = await (await dl).path();
  const out = JSON.parse(readFileSync(file, 'utf8'));
  expect(out.map((d: { code: string }) => d.code)).toEqual(['D-001', 'D-002', 'D-003']);
  expect(out[0]).toEqual({ id: 'd1', code: 'D-001', name: 'An', category: 'B', pool: 'Antwerp', vehicles: [], routes: [], systems: [], languages: [] });

  await page.getByLabel('Import a file').setInputFiles({ name: 'drivers.json', mimeType: 'application/json', buffer: Buffer.from(JSON.stringify([
    { code: 'D-003', category: 'A', languages: [{ lang: 'de', level: 'B2' }] },
    { code: 'D-004', routes: [{ kind: 'line', line_id: '50A', country: 'be' }, { kind: 'section' }] },
    { name: 'no code' },
  ])) });
  await expect(page.getByRole('status')).toHaveText('Imported 1 new driver and updated 1 driver with the same code.');
  const all = await stored(page);
  expect(all.find((d: { code: string }) => d.code === 'D-003')).toMatchObject({ id: 'd3', category: 'A', languages: [{ lang: 'de', level: 'B2' }] });
  expect(all.find((d: { code: string }) => d.code === 'D-004').routes).toEqual([{ kind: 'line', line_id: '50A', country: 'BE' }]);

  await page.getByLabel('Import a file').setInputFiles({ name: 'x.json', mimeType: 'application/json', buffer: Buffer.from('not json') });
  await expect(page.getByRole('status')).toHaveText('The file could not be imported: it is not JSON.');
});
