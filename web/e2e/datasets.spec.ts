import { expect, isPlanner, mockPlanner, test } from './fixtures';
import DATASETS from '../src/api/fixtures/datasets-prod.json' with { type: 'json' };
import type { Page } from '@playwright/test';

async function open(page: Page, answer: () => { status: number; json?: unknown } = () => ({ status: 200, json: DATASETS })) {
  const requests = await mockPlanner(page);
  await page.route((u) => isPlanner(u) && u.pathname === '/api/datasets', (r) => {
    requests.push({ method: 'GET', url: new URL(r.request().url()), body: null });
    const a = answer();
    return r.fulfill({ status: a.status, json: a.json ?? {} });
  });
  await page.goto('/');
  await page.getByRole('button', { name: 'data 2026-11-28' }).click();
  return { requests, dialog: page.getByRole('dialog', { name: 'Datasets · PROD' }) };
}

test('datasets dialog: every dataset with the routing column', async ({ page }) => {
  const { requests, dialog } = await open(page);
  await expect(dialog).toBeVisible();
  expect(requests.find((r) => r.url.pathname === '/api/datasets')?.url.searchParams.get('env')).toBe('prod');
  await expect(dialog.getByRole('row')).toHaveCount(7);
  await expect(dialog.getByText('5 of 6', { exact: true })).toBeVisible(); // routable

  const row = (graph: string) => dialog.getByRole('row').filter({ hasText: graph });
  await expect(row('0076')).toContainText('Micro topology');
  await expect(row('0076')).toContainText('Gate: 734 points placed, micro 95 % of sample pairs, sections of line 34 %');
  await expect(row('1224')).toContainText('Sections of line');
  await expect(row('1224')).toContainText('connects 19 % of sample pairs');
  await expect(row('0084')).toContainText('Not published');
  await expect(row('OEUH')).toContainText('Not routable');
  await expect(row('OEUH')).toContainText('No sections of line: there is nothing to route on.');
  await expect(row('0087')).toContainText('13,442');
});

test('datasets dialog: sort, filter and close with the keyboard', async ({ page }) => {
  const { dialog } = await open(page);
  await dialog.getByRole('button', { name: 'Routing' }).click();
  await expect(dialog.getByRole('columnheader', { name: /Routing/ })).toHaveAttribute('aria-sort', 'ascending');
  await expect(dialog.locator('tbody tr').first()).toContainText('0076');
  await expect(dialog.locator('tbody tr').last()).toContainText('Not routable');

  await dialog.getByRole('searchbox', { name: 'Filter datasets' }).fill('1224');
  await expect(dialog.locator('tbody tr')).toHaveCount(1);
  await dialog.getByRole('searchbox', { name: 'Filter datasets' }).fill('zzz');
  await expect(dialog.getByText('No datasets match.')).toBeVisible();

  await dialog.getByRole('button', { name: 'Close' }).focus();
  await page.keyboard.press('Escape');
  await expect(dialog).toBeHidden();
});

test('datasets dialog: a failure says so and can be retried', async ({ page }) => {
  let n = 0;
  const { dialog } = await open(page, () => (n++ === 0 ? { status: 500 } : { status: 200, json: DATASETS }));
  await expect(dialog.getByRole('alert')).toContainText('The planner failed to list the datasets (error 500).');
  await dialog.getByRole('button', { name: 'Try again' }).click();
  await expect(dialog.getByRole('row')).toHaveCount(7);
});

test('datasets dialog: dark screenshot at 1440 px', async ({ page }, info) => {
  await page.addInitScript(() => localStorage.setItem('rr.theme', 'dark'));
  const { dialog } = await open(page);
  await expect(dialog.getByRole('row')).toHaveCount(7);
  await page.screenshot({ path: info.outputPath('datasets-dark-1440.png') });
});
