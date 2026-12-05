// What an instance offers (#361): /api/meta `limits`. A demo caps handovers and compared trains,
// and leaves out driver analysis and downloads, each with one line that the full version has it.
import { expect, META, mockPlanner, test } from './fixtures';
import type { Page } from '@playwright/test';
import type { Meta } from '../src/api/types';

const DEMO = { ...META, demo: true, limits: { max_handovers: 2, compare_trains: 2, drivers: false, exports: false } } as Meta;
const FULL = { ...META, limits: { max_handovers: 4, compare_trains: 5, drivers: true, exports: true } } as Meta;

const request = (page: Page) => page.evaluate(async ([plan, url]) => (await import(plan)).currentRequest((await import(url)).parseHash(location.hash)), ['/src/screens/plan.ts', '/src/state/url.ts']);

async function journey(page: Page, meta: Meta, hash = '#env=uat') {
  await mockPlanner(page, meta);
  await page.addInitScript(() => localStorage.setItem('rr.demoSeen', '1'));
  await page.goto(`/${hash}`);
  for (const [name, text] of [['From', 'Antwerpen'], ['To', 'Milano']]) {
    await page.getByRole('combobox', { name }).fill(text);
    await expect(page.getByRole('listbox', { name: `${name} suggestions` }).getByRole('option').first()).toBeVisible();
    await page.getByRole('combobox', { name }).press('Enter');
  }
  await page.getByLabel('With', { exact: true }).selectOption('example-container');
}

async function openStaged(page: Page) {
  const section = page.locator('details.staged');
  if (!(await section.evaluate((d) => (d as HTMLDetailsElement).open))) await section.locator('summary').click();
}

test('demo limits: handovers up to the limit, and a link asking for more is held to it', async ({ page }) => {
  await journey(page, DEMO, '#env=uat&hnd=tc,m4');
  await openStaged(page);
  const most = page.getByLabel('At most');
  await expect(most.locator('option')).toHaveText(['None', '1', '2']);
  await expect(most).toHaveValue('2');
  await expect(page.locator('#limit-handovers')).toHaveText('This demo plans with at most 2 handovers. The full version allows more.');
  await page.getByLabel('Allow a traction change').check();
  await page.getByRole('button', { name: 'Find routes' }).click();
  await expect(page).toHaveURL(/screen=plans/);
  expect(await request(page)).toMatchObject({ options: { allow_traction_change: true, max_handovers: 2 } });
});

test('demo limits: no driver analysis and no downloads on plan detail, a note instead', async ({ page }) => {
  await journey(page, DEMO);
  await page.getByRole('button', { name: 'Find routes' }).click();
  await page.getByRole('link', { name: 'Why C? Findings and data of plan 2' }).click();
  await expect(page.getByRole('button', { name: 'Print or save as PDF' })).toHaveCount(0);
  await expect(page.getByRole('button', { name: /CSV|GeoJSON/ })).toHaveCount(0);
  await expect(page.getByText('Printing and downloads are in the full version, not in this demo.')).toBeVisible();
  await page.getByRole('tab', { name: 'Drivers' }).click();
  await expect(page.getByRole('tabpanel')).toHaveText('Driver analysis is in the full version, not in this demo.');
  await expect(page.getByRole('button', { name: 'Check who can drive this plan' })).toHaveCount(0);
});

test('demo limits: the drivers screen says that analysis is in the full version', async ({ page }) => {
  await mockPlanner(page, DEMO);
  await page.goto('/#env=uat&screen=drivers');
  await expect(page.getByText('Driver analysis is in the full version, not in this demo.')).toBeVisible();
  await expect(page.getByRole('button', { name: 'New driver' })).toBeVisible();
});

test('demo limits: compare takes two trains, without its download', async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem('rr.trains', JSON.stringify([
    { id: 's1', label: 'Short freight', vehicles: [{ id: 'v1', label: 'Wagon', values: {} }], groups: [{ vehicle: 'v1', count: 5 }] },
    { id: 's2', label: 'Long freight', vehicles: [{ id: 'v1', label: 'Wagon', values: {} }], groups: [{ vehicle: 'v1', count: 9 }] },
  ])));
  await journey(page, DEMO);
  await page.getByRole('button', { name: 'Find routes' }).click();
  await expect(page).toHaveURL(/screen=plans/);
  await page.goto(page.url().replace('screen=plans', 'screen=compare'));
  await expect(page.getByText('1 of at most 2 chosen.')).toBeVisible();
  await page.getByLabel('Short freight').check();
  await expect(page.getByText('2 of at most 2 chosen.')).toBeVisible();
  await expect(page.getByLabel('Long freight')).toBeDisabled();
  await expect(page.locator('#limit-compare')).toHaveText('This demo compares at most 2 trains. The full version compares more.');
});

test('demo limits: an instance that compares no trains says so, and Plans offers no compare link', async ({ page }) => {
  await journey(page, { ...DEMO, limits: { ...DEMO.limits!, compare_trains: 1 } } as Meta);
  await page.getByRole('button', { name: 'Find routes' }).click();
  await expect(page).toHaveURL(/screen=plans/);
  await page.goto(page.url().replace('screen=plans', 'screen=compare'));
  await expect(page.getByText('Comparing trains is in the full version, not in this demo.')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Compare' })).toHaveCount(0);
});

test('full limits: everything offered and no notes', async ({ page }) => {
  await journey(page, FULL);
  await openStaged(page);
  await expect(page.getByLabel('At most').locator('option')).toHaveCount(5);
  await page.getByRole('button', { name: 'Find routes' }).click();
  await page.getByRole('link', { name: 'Why C? Findings and data of plan 2' }).click();
  await expect(page.getByRole('button', { name: 'Download CSV' })).toBeVisible();
  await expect(page.locator('.limit-note')).toHaveCount(0);
});
