import { expect, mockPlanner, test } from './fixtures';
import type { Page } from '@playwright/test';

async function open(page: Page, hash = '#env=uat') {
  await mockPlanner(page);
  await page.goto(`/${hash}`);
  await expect(page.getByRole('heading', { name: 'Where from, where to, with what?' })).toBeVisible();
}

async function expand(page: Page) {
  const section = page.locator('details.staged');
  if (!(await section.evaluate((d) => (d as HTMLDetailsElement).open))) await section.locator('summary').click();
}

const request = (page: Page) => page.evaluate(async ([plan, url]) => (await import(plan)).currentRequest((await import(url)).parseHash(location.hash)), ['/src/screens/plan.ts', '/src/state/url.ts']);

async function journey(page: Page) {
  await page.getByRole('combobox', { name: 'From' }).fill('antw');
  await page.getByRole('combobox', { name: 'From' }).press('Enter');
  await page.getByRole('combobox', { name: 'To' }).fill('IT00MIS');
  await page.getByRole('combobox', { name: 'To' }).press('Enter');
  await page.getByLabel('With', { exact: true }).selectOption({ label: 'Container train 600 m (example)' });
}

test('another train and handovers go into the request and the link', async ({ page }) => {
  await open(page);
  await journey(page);
  await expand(page);
  await expect(page.getByLabel('Container train 600 m (example)', { exact: true })).toHaveCount(0);
  await page.getByLabel('Passenger EMU, 6 cars (example)').check();
  await page.getByLabel('Allow a traction change').check();
  await page.getByLabel('At most').selectOption('1');
  await page.getByRole('button', { name: 'Find routes' }).click();
  await expect(page).toHaveURL(/screen=plans/);
  await expect(page).toHaveURL(/hnd=tc(%2C|,)m1/);
  await expect(page).toHaveURL(/alt=Passenger/);

  expect(await request(page)).toMatchObject({
    trains: [{ id: 'example-container' }, { id: 'example-emu' }],
    options: { allow_traction_change: true, allow_transloading: false, handover_at_stations: true, max_handovers: 1 },
  });

  // Opening the link elsewhere fills the section again.
  const url = page.url();
  const other = await page.context().newPage();
  await mockPlanner(other);
  await other.goto(url.replace('screen=plans&', ''));
  await expand(other);
  await expect(other.getByLabel('Passenger EMU, 6 cars (example)')).toBeChecked();
  await expect(other.getByLabel('Allow a traction change')).toBeChecked();
  await expect(other.getByLabel('At most')).toHaveValue('1');
});

test('without handovers the request carries no staged options', async ({ page }) => {
  await open(page);
  await journey(page);
  await page.getByRole('button', { name: 'Find routes' }).click();
  await expect(page).toHaveURL(/screen=plans/);
  expect(page.url()).not.toContain('hnd=');
  const req = await request(page);
  expect(req.trains).toHaveLength(1);
  expect(req.options.allow_traction_change).toBeUndefined();
  expect(req.facilities).toBeUndefined();
});

test('my handover places are kept in this browser and sent with a staged journey', async ({ page }) => {
  await open(page);
  await journey(page);
  await expand(page);
  await page.getByRole('button', { name: '+ Add a handover place' }).click();
  await expect(page.getByLabel('Name', { exact: true })).toBeFocused();
  await page.getByRole('button', { name: 'Add place' }).click();
  await expect(page.locator('#fac-err')).toHaveText('Give the place a name.');
  await page.getByLabel('Name', { exact: true }).fill('Terminal Nord');
  await page.getByRole('button', { name: 'Add place' }).click();
  await expect(page.locator('#fac-err')).toHaveText('Choose where it is.');
  const place = page.locator('#my-facilities').getByRole('combobox', { name: 'Place' });
  await place.fill('Basel');
  await place.press('Enter');
  await page.getByLabel('Transloading', { exact: true }).check();
  await page.getByRole('button', { name: 'Add place' }).click();
  await expect(page.getByRole('list', { name: 'My handover places' })).toContainText('Terminal Nord · Traction change, Transloading');
  await expect(page.getByRole('button', { name: '+ Add a handover place' })).toBeFocused();

  const stored = await page.evaluate(() => JSON.parse(localStorage.getItem('rr.facilities') ?? '[]'));
  expect(stored).toEqual([expect.objectContaining({ label: 'Terminal Nord', kinds: ['traction_change', 'transloading'], source: 'user', place: expect.objectContaining({ iri: expect.stringContaining('CH00BSL'), lon: expect.any(Number), lat: expect.any(Number) }) })]);

  await page.getByLabel('Allow transloading').check();
  await page.getByRole('button', { name: 'Find routes' }).click();
  await expect(page).toHaveURL(/screen=plans/);
  expect((await request(page)).facilities).toEqual(stored);

  await page.goto('/#env=uat');
  await expand(page);
  await page.getByRole('button', { name: 'Remove Terminal Nord' }).click();
  await expect(page.getByRole('list', { name: 'My handover places' })).toHaveCount(0);
  expect(await page.evaluate(() => localStorage.getItem('rr.facilities'))).toBe('[]');
});
