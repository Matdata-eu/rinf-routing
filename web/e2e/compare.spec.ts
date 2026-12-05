import { readFileSync } from 'node:fs';
import { expect, META, mockPlanner, test } from './fixtures';
import type { Page } from '@playwright/test';
import type { Meta } from '../src/api/types';

// A real answer of POST /api/journeys/compare on Fixtureland (PR 166): Alpha to Delta with
// e-freight-600, d-freight-600 and e-freight-incomplete; the mock gives its columns the ids sent.
const ANSWER = JSON.parse(readFileSync(new URL('./data/fx-compare.json', import.meta.url), 'utf8'));
const meta = { ...META, rules: [
  { iri: 'r:trainLength', key: 'trainLength', label: 'Train length', category: 'operational', derogable: false },
  { iri: 'r:axleLoad', key: 'axleLoad', label: 'Axle load', category: 'technical', derogable: true },
  { iri: 'r:energySupplySystem', key: 'energySupplySystem', label: 'Power supply', category: 'technical', derogable: false },
] } as unknown as Meta;
const saved = (label: string, n: number) => ({ id: `s${n}`, label, vehicles: [{ id: 'v1', label: 'Wagon', values: {} }], groups: [{ vehicle: 'v1', count: n }] });

async function setup(page: Page, savedTrains = [saved('Short freight', 5)]) {
  await mockPlanner(page, meta);
  const asked: { trains: { id: string; label: string }[] }[] = [];
  await page.route((u) => u.pathname === '/api/journeys/compare', (r) => {
    const body = r.request().postDataJSON();
    asked.push(body);
    const ids: string[] = body.trains.map((t: { id: string }) => t.id);
    const old: string[] = ANSWER.trains.map((t: { train: string }) => t.train);
    const remap = (id: string) => ids[old.indexOf(id)] ?? id;
    const json = { ...ANSWER, trains: ANSWER.trains.map((t: { train: string }) => ({ ...t, train: remap(t.train) })), rules: ANSWER.rules.map((x: { results: Record<string, string> }) => ({ ...x, results: Object.fromEntries(Object.entries(x.results).map(([k, v]) => [remap(k), v])) })) };
    return r.fulfill({ json });
  });
  await page.addInitScript((t) => localStorage.setItem('rr.trains', JSON.stringify(t)), savedTrains);
  await page.goto('/#env=uat');
  for (const [name, text] of [['From', 'Antwerpen'], ['To', 'Milano']]) {
    await page.getByRole('combobox', { name }).fill(text);
    await expect(page.getByRole('option').first()).toBeVisible();
    await page.getByRole('combobox', { name }).press('Enter');
  }
  await page.getByLabel('With', { exact: true }).selectOption({ label: 'Container train 600 m (example)' });
  await page.getByRole('button', { name: 'Find routes' }).click();
  await expect(page).toHaveURL(/screen=plans/);
  return asked;
}

test('compare trains: pick trains, see the levels and the rules that differ, open a train\'s plan', async ({ page }) => {
  const asked = await setup(page);
  // The example plans stand in for the journey, so the link is offered on real answers only.
  await page.goto(page.url().replace('screen=plans', 'screen=compare'));
  await expect(page.getByRole('heading', { name: 'Compare trains' })).toBeVisible();
  const box = (name: RegExp) => page.getByRole('checkbox', { name });
  await expect(box(/^Container train 600 m \(example\)/)).toBeChecked();
  await page.getByRole('button', { name: 'Compare' }).click();
  await expect(page.getByText('Choose at least two trains.')).toBeVisible();
  await box(/^Passenger EMU/).check();
  await box(/^Short freight/).check();
  await expect(page.getByText('3 of at most 5 chosen.')).toBeVisible();
  await page.getByRole('button', { name: 'Compare' }).click();

  const table = page.getByRole('table');
  await expect(table.locator('caption')).toHaveText('20 rules differ between the trains');
  await expect(table.locator('thead th')).toHaveText(['Rule', 'Container train 600 m (example)', 'Short freight', 'Passenger EMU, 6 cars (example)']);
  const best = table.locator('tr.cmp-best td');
  await expect(best.nth(0)).toContainText('C · Operational');
  await expect(best.nth(2)).toContainText('B · Data missing');
  // Worst rows first: train length fails for two trains (C), then the not-checked ones (B).
  const first = table.locator('tbody tr').nth(1);
  await expect(first.locator('th')).toHaveText('Train length');
  await expect(first.locator('td').nth(0)).toContainText('C · OperationalFails');
  await expect(first.locator('td').nth(2)).toContainText('A · CompatiblePasses');
  await expect(table.locator('tbody tr', { hasText: 'Power supply' }).locator('td').nth(1)).toContainText('–Does not apply');
  expect(asked.at(-1)!.trains.map((t) => t.label)).toEqual(['Container train 600 m (example)', 'Short freight', 'Passenger EMU, 6 cars (example)']);

  // The comparison is in the link: opened elsewhere, it runs again with the same trains.
  await expect(page).toHaveURL(/[#&]cmp=[A-Za-z0-9_-]+/);
  const other = await page.context().newPage();
  const again: unknown[] = [];
  await mockPlanner(other, meta);
  await other.route((u) => u.pathname === '/api/journeys/compare', (r) => { again.push(r.request().postDataJSON()); return r.fulfill({ json: ANSWER }); });
  await other.goto(page.url());
  await expect(other.getByRole('table')).toBeVisible();
  expect((again[0] as { trains: { label: string }[] }).trains.map((t) => t.label)).toEqual(['Container train 600 m (example)', 'Short freight', 'Passenger EMU, 6 cars (example)']);

  // A cell opens that train's best plan on Plan detail, with that train as the journey's train.
  await first.getByRole('button', { name: /^Train length for Passenger EMU, 6 cars \(example\): Passes/ }).click();
  await expect(page).toHaveURL(/screen=detail/);
  await expect(page).toHaveURL(new RegExp(`plan=${ANSWER.trains[2].plan.id}`));
  await expect(page).toHaveURL(/trn=Passenger(\+|%20)EMU/);
});

test('compare trains: at most five, and the matrix as CSV', async ({ page }) => {
  await setup(page, [1, 2, 3, 4].map((n) => saved(`Freight ${n}`, n)));
  await page.goto(page.url().replace('screen=plans', 'screen=compare'));
  for (const n of [1, 2, 3, 4]) await page.getByRole('checkbox', { name: `Freight ${n}` }).check();
  await expect(page.getByText('5 of at most 5 chosen.')).toBeVisible();
  await expect(page.getByRole('checkbox', { name: /^Passenger EMU/ })).toBeDisabled();
  await page.getByRole('checkbox', { name: 'Freight 4' }).uncheck();
  await page.getByRole('checkbox', { name: 'Freight 3' }).uncheck();
  await page.getByRole('button', { name: 'Compare' }).click();
  const [dl] = await Promise.all([page.waitForEvent('download'), page.getByRole('button', { name: 'Download CSV' }).click()]);
  const text = readFileSync((await dl.path())!, 'utf8');
  const lines = text.slice(1).trimEnd().split('\r\n');
  expect(lines[0]).toBe('rule_key,rule,Container train 600 m (example),Freight 1,Freight 2');
  expect(lines[1]).toBe(',Best plan level,C,C,B');
  expect(lines.find((l) => l.startsWith('trainLength,'))).toBe('trainLength,Train length,fail,fail,pass');
});
