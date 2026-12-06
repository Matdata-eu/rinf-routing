import { expect, mockPlanner, test } from './fixtures';
import type { Page } from '@playwright/test';

async function pick(page: Page, name: string, text: string) {
  const box = page.getByRole('combobox', { name, exact: true });
  await box.fill(text);
  await expect(page.getByRole('listbox', { name: `${name} suggestions` }).getByRole('option').first()).toBeVisible();
  await box.press('Enter');
}

async function open(page: Page) {
  await mockPlanner(page);
  await page.goto('/#env=uat');
  await pick(page, 'From', 'Antwerpen');
  await pick(page, 'To', 'Milano');
  await page.getByLabel('With', { exact: true }).selectOption('example-container');
}

const request = (page: Page) => page.evaluate(async ([plan, url]) => (await import(plan)).currentRequest((await import(url)).parseHash(location.hash)), ['/src/screens/plan.ts', '/src/state/url.ts']);

test('via and avoid: add, reorder by keyboard and buttons, avoid, and all of it goes into the request and the link', async ({ page }) => {
  await open(page);
  const vias = page.getByRole('list', { name: 'Via points, in order' });
  await page.getByRole('button', { name: '+ Add a via point' }).click();
  await expect(page.getByRole('combobox', { name: 'Via 1' })).toBeFocused();
  await pick(page, 'Via 1', 'Köln');
  await page.getByRole('button', { name: '+ Add a via point' }).click();
  await pick(page, 'Via 2', 'Basel');
  await page.getByRole('button', { name: '+ Add a via point' }).click();
  await pick(page, 'Via 3', 'Luxembourg');

  // Alt+ArrowUp in a field moves that via point earlier, and the focus stays with it.
  await page.getByRole('combobox', { name: 'Via 3' }).press('Alt+ArrowUp');
  await expect(page.getByRole('combobox', { name: 'Via 2' })).toHaveValue(/^Luxembourg/);
  await expect(page.getByRole('combobox', { name: 'Via 2' })).toBeFocused();
  await expect(page.getByTestId('via-status')).toHaveText('Luxembourg · LU · LU00LUX is now via 2 of 3.');
  // The buttons do the same; the first cannot move earlier.
  await expect(vias.getByRole('button', { name: /^Move Köln.* earlier$/ })).toBeDisabled();
  await vias.getByRole('button', { name: /^Move Köln.* later$/ }).click();
  const values = async () => Promise.all((await vias.getByRole('combobox').all()).map((c) => c.inputValue()));
  expect((await values()).map((v) => v.split(' · ')[0])).toEqual(['Luxembourg', 'Köln Hbf', 'Basel SBB RB']);
  await expect(vias.getByRole('button', { name: /^Move Köln.* later$/ })).toBeFocused();

  // A place to avoid, shown on the map as its own pin.
  await page.getByRole('button', { name: '+ Add a place to avoid' }).click();
  await pick(page, 'Avoid 1', 'Mannheim');
  await expect(page.locator('.pin-avoid')).toHaveCount(1);
  await expect(page.locator('.pin-via')).toHaveCount(3);
  // Removing a via point.
  await page.getByRole('button', { name: 'Remove via 3' }).click();
  await expect(vias.getByRole('combobox')).toHaveCount(2);

  await page.getByRole('button', { name: 'Find routes' }).click();
  await expect(page).toHaveURL(/screen=plans/);
  const req = await request(page);
  expect(req.via).toEqual([{ iri: expect.stringContaining('LU00LUX') }, { iri: expect.stringContaining('DE0KKOE') }]);
  expect(req.avoid).toEqual([{ iri: expect.stringContaining('DE0RMAN') }]);
  expect(page.url()).toMatch(/[#&]via=[^&]+/);
  expect(page.url()).toMatch(/[#&]avoid=[^&]+/);
  await expect(page.locator('.journey b')).toContainText(/via Luxembourg.*, Köln Hbf.*, avoiding Mannheim Rbf/);

  // The link opens the same form in another tab.
  const other = await page.context().newPage();
  await mockPlanner(other);
  await other.goto(page.url().replace('screen=plans', 'screen=plan'));
  await expect(other.getByRole('combobox', { name: 'Via 1' })).toHaveValue(/^Luxembourg/);
  await expect(other.getByRole('combobox', { name: 'Via 2' })).toHaveValue(/^Köln Hbf/);
  await expect(other.getByRole('combobox', { name: 'Avoid 1' })).toHaveValue(/^Mannheim Rbf/);
});

test('via and avoid: a map click fills the focused avoid field, and drag reorders vias', async ({ page }) => {
  await open(page);
  await page.getByRole('button', { name: '+ Add a place to avoid' }).click();
  await page.getByRole('combobox', { name: 'Avoid 1' }).focus();
  const canvas = page.locator('.maplibregl-canvas');
  const box = (await canvas.boundingBox())!;
  await page.mouse.click(box.x + box.width / 2, box.y + box.height / 2);
  await expect(page.getByRole('combobox', { name: 'Avoid 1' })).toHaveValue(/^Map point /);
  await expect(page.locator('.pin-avoid')).toHaveCount(1);

  await page.getByRole('button', { name: '+ Add a via point' }).click();
  await pick(page, 'Via 1', 'Köln');
  await page.getByRole('button', { name: '+ Add a via point' }).click();
  await pick(page, 'Via 2', 'Basel');
  const rows = page.getByRole('list', { name: 'Via points, in order' }).getByRole('listitem');
  await rows.nth(1).dragTo(rows.nth(0));
  await expect(page.getByRole('combobox', { name: 'Via 1' })).toHaveValue(/^Basel/);
});

test('via and avoid: a plan says what they cost it', async ({ page }) => {
  const { readFileSync } = await import('node:fs');
  const res = JSON.parse(readFileSync(new URL('../src/api/fixtures/journey-antwerpen-milano.json', import.meta.url), 'utf8'));
  res.plans[0].constraint_cost = { level: 'A', length_km: 1012.4, message: 'Without the via and avoid places the best route is A over 1,012 km.' };
  await mockPlanner(page, undefined, () => ({ status: 200, json: res }));
  await page.goto('/#env=uat');
  await pick(page, 'From', 'Antwerpen');
  await pick(page, 'To', 'Milano');
  await page.getByLabel('With', { exact: true }).selectOption('example-container');
  await page.getByRole('button', { name: 'Find routes' }).click();
  const cost = page.getByRole('article', { name: 'Plan 1' }).locator('.cost');
  await expect(cost).toHaveText('Without your via and avoid places: A · Compatible 1,012 km. Without the via and avoid places the best route is A over 1,012 km.');
  await expect(page.getByRole('article', { name: 'Plan 2' }).locator('.cost')).toHaveCount(0);
});
