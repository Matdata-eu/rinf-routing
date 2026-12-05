import { readFileSync } from 'node:fs';
import { expect, META, mockPlanner, test } from './fixtures';
import type { Page } from '@playwright/test';
import type { Meta } from '../src/api/types';

// Real planner answers on Fixtureland (main @ dadb77e): FX-09 (Alpha and Xray not connected) and
// FX-10 (1520 mm grain train cut by the track gauge at Victor and Yankee).
const data = (f: string) => JSON.parse(readFileSync(new URL(`./data/${f}.json`, import.meta.url), 'utf8'));
const meta = { ...META, rules: [{ iri: 'http://w3id.org/rinf-routing/rules#wheelSetGauge', key: 'wheelSetGauge', label: 'Track gauge', category: 'technical', derogable: false, mitigation: ['other_route', 'transloading'] }] } as unknown as Meta;

async function ask(page: Page, fx: 'fx09' | 'fx10', diagnose: () => { status: number; json?: unknown } = () => ({ status: 200, json: data(`${fx}-diagnose`) })) {
  const requests = await mockPlanner(page, meta, () => ({ status: 200, json: data(`${fx}-journeys`) }));
  const asked: unknown[] = [];
  await page.route((u) => u.pathname === '/api/journeys/diagnose', (r) => { asked.push(r.request().postDataJSON()); const a = diagnose(); return r.fulfill({ status: a.status, json: a.json ?? {} }); });
  await page.goto('/#env=uat');
  for (const [name, text] of [['From', 'Antwerpen'], ['To', 'Milano']]) {
    await page.getByRole('combobox', { name }).fill(text);
    await expect(page.getByRole('option').first()).toBeVisible();
    await page.getByRole('combobox', { name }).press('Enter');
  }
  await page.getByLabel('With', { exact: true }).selectOption('example-container');
  await page.getByRole('button', { name: 'Find routes' }).click();
  return { requests, asked };
}

test('no route: a rule cut is named by rule and place, marked on the map, with what would help', async ({ page }) => {
  const { requests, asked } = await ask(page, 'fx10');
  const diag = page.getByRole('region', { name: 'One rule cuts the network' });
  await expect(diag).toBeVisible();
  const cut = diag.locator('article.cut');
  await expect(cut).toHaveCount(1);
  await expect(cut).toContainText('E · Not compatible');
  await expect(cut).toContainText('Track gauge');
  await expect(cut).toContainText('2 tracks left out');
  await expect(cut.locator('.msg')).toHaveText('The track gauge is 1435 mm and the train runs on 1520 mm at Yankee and Victor.');
  await expect(cut.getByRole('list', { name: 'What you can do' }).getByRole('listitem')).toHaveText(['Try other via points, or avoid this place.', 'Transload to another train here.']);
  // The reference plans still show, below, said to miss the accepted levels.
  await expect(page.getByText('None of these reaches the levels you accept')).toBeVisible();
  // The cut places on the map, in the level's colour.
  await expect(page.locator('.cut-marker .cut-name')).toHaveText(['Yankee', 'Victor']);
  await cut.getByRole('button', { name: 'Show on the map' }).click();
  // The diagnosis is asked with the journey's own request.
  const journey = requests.find((r) => r.url.pathname === '/api/journeys')!.body;
  expect(asked).toEqual([journey]);

  // Leaving the screen takes the markers away.
  await page.getByRole('link', { name: 'Plan', exact: true }).click();
  await expect(page.locator('.cut-marker')).toHaveCount(0);
});

test('no route: networks that do not touch are said so, with their datasets', async ({ page }) => {
  await ask(page, 'fx09');
  await expect(page.getByText('No plan found.')).toBeVisible();
  const diag = page.getByRole('region', { name: 'These networks don’t touch' });
  await expect(diag).toContainText('Alpha and Xray are not connected on 2026-12-05');
  await expect(diag.getByRole('listitem')).toHaveText(['graph']);
  await expect(page.locator('.cut-marker')).toHaveCount(0);
});

test('no route: when the diagnosis fails, it says so and can be asked again', async ({ page }) => {
  let n = 0;
  await ask(page, 'fx09', () => (n++ ? { status: 200, json: data('fx09-diagnose') } : { status: 500 }));
  await expect(page.getByRole('alert')).toContainText('The planner failed to say why no plan reaches your levels (error 500).');
  await page.getByRole('button', { name: 'Try again' }).click();
  await expect(page.getByRole('region', { name: 'These networks don’t touch' })).toBeVisible();
});

test('no route: the user\'s own avoid places are named as the reason', async ({ page }) => {
  const diag = { kind: 'cut-by-avoid', tier: 2, message: 'Avoiding Bravo leaves no route from Alpha to Delta.', rule: null, frontier: [], cuts: [], datasets: [], leg: 0 };
  await ask(page, 'fx09', () => ({ status: 200, json: diag }));
  const box = page.getByRole('region', { name: 'The places you avoid leave no route' });
  await expect(box).toContainText('Avoiding Bravo leaves no route from Alpha to Delta. Avoid fewer places, or other ones.');
  await expect(box.locator('article.cut')).toHaveCount(0);
});
