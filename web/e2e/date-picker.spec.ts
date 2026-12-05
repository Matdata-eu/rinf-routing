import { readFileSync } from 'node:fs';
import { expect, mockPlanner, test } from './fixtures';
import type { Page } from '@playwright/test';

const DATES = { dates: [
  { date: '2020-01-01', starts: 1, ends: 0 }, // past: not offered
  ...['2027-01-01', '2027-03-01', '2027-06-13', '2027-12-12', '2028-01-01', '2028-12-10', '2029-01-01', '2032-12-31'].map((date, i) => ({ date, starts: i + 1, ends: i })),
] };

async function pick(page: Page, name: string, text: string) {
  await page.getByRole('combobox', { name, exact: true }).fill(text);
  await expect(page.getByRole('option').first()).toBeVisible();
  await page.getByRole('combobox', { name, exact: true }).press('Enter');
}

async function open(page: Page, changeDates: { status: number; json?: unknown }, journey?: unknown) {
  const requests = await mockPlanner(page, undefined, journey ? () => ({ status: 200, json: journey }) : undefined);
  await page.route((u) => u.pathname === '/api/datasets/uat/change-dates', (r) => r.fulfill({ status: changeDates.status, json: changeDates.json ?? {} }));
  await page.goto('/#env=uat');
  await pick(page, 'From', 'Antwerpen');
  await pick(page, 'To', 'Milano');
  await page.getByLabel('With', { exact: true }).selectOption('example-container');
  return requests;
}

test('date: today by default, the change dates as choices, and the date in the request, link and title', async ({ page }) => {
  await open(page, { status: 200, json: DATES });
  const date = page.getByLabel('On', { exact: true });
  await expect(date).toHaveValue('');
  await expect(page.getByText('Plans use the network as it is today.')).toBeVisible();
  const chips = page.getByRole('list', { name: 'The data changes on' }).getByRole('button');
  await expect(chips).toHaveText(['1 Jan 2027', '1 Mar 2027', '13 Jun 2027', '12 Dec 2027', '1 Jan 2028', '10 Dec 2028']);
  await expect(chips.first()).toHaveAttribute('title', '1 element starts');
  await page.getByRole('button', { name: 'Show all 8' }).click();
  await expect(chips).toHaveCount(8);

  await chips.nth(1).click();
  await expect(date).toHaveValue('2027-03-01');
  await expect(chips.nth(1)).toHaveAttribute('aria-pressed', 'true');
  await expect(page.getByText('Plans use the network as RINF says it is on 1 Mar 2027.')).toBeVisible();
  // Today clears it; any other date can be typed.
  await page.getByRole('button', { name: 'Today' }).click();
  await expect(date).toHaveValue('');
  await date.fill('2026-06-30');
  await expect(date).toHaveValue('2026-06-30');

  await page.getByRole('button', { name: 'Find routes' }).click();
  await expect(page).toHaveURL(/[#&]date=2026-06-30/);
  const req = await page.evaluate(async ([plan, url]) => (await import(plan)).currentRequest((await import(url)).parseHash(location.hash)), ['/src/screens/plan.ts', '/src/state/url.ts']);
  expect(req.date).toBe('2026-06-30');
  await expect(page.locator('.journey b')).toContainText('on 30 Jun 2026');

  // Back on the form, the date is still there; a link opens it in another tab.
  await page.getByRole('link', { name: 'Plan', exact: true }).click();
  await expect(date).toHaveValue('2026-06-30');
  const other = await page.context().newPage();
  await mockPlanner(other);
  await other.goto(page.url());
  await expect(other.getByLabel('On', { exact: true })).toHaveValue('2026-06-30');
});

test('date: without change dates from the planner the field still works', async ({ page }) => {
  await open(page, { status: 501, json: { detail: 'not implemented' } });
  await expect(page.getByLabel('On', { exact: true })).toBeVisible();
  await expect(page.getByText('The data changes on')).toHaveCount(0);
});

test('date: the plan says which date it was computed for, from the answer', async ({ page }) => {
  const res = JSON.parse(readFileSync(new URL('../src/api/fixtures/journey-antwerpen-milano.json', import.meta.url), 'utf8'));
  res.date = '2027-03-01';
  await open(page, { status: 501 }, res);
  await page.getByLabel('On', { exact: true }).fill('2027-03-01');
  await page.getByRole('button', { name: 'Find routes' }).click();
  await page.getByRole('link', { name: 'Why C? Findings and data of plan 2' }).click();
  await page.getByRole('tab', { name: 'Data and coverage' }).click();
  await expect(page.getByText(/^Computed for 1 Mar 2027 on RINF UAT/)).toBeVisible();
  await expect(page.getByRole('table', { name: 'Datasets' })).toBeVisible();
});
