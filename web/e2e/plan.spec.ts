import { readFileSync } from 'node:fs';
import { expect, mapAt, mockPlanner, test } from './fixtures';
import type { Page } from '@playwright/test';

const from = (page: Page) => page.getByRole('combobox', { name: 'From' });
const to = (page: Page) => page.getByRole('combobox', { name: 'To' });

async function open(page: Page) {
  await mockPlanner(page);
  await page.goto('/#env=uat');
  await expect(page.getByRole('heading', { name: 'Where from, where to, with what?' })).toBeVisible();
}

test('find a place by name or by code, keyboard only', async ({ page }) => {
  await open(page);
  await from(page).fill('antw');
  await expect(page.getByRole('option', { name: /Antwerpen-Noord/ })).toBeVisible();
  await from(page).press('Enter');
  await expect(from(page)).toHaveValue('Antwerpen-Noord · BE · BE00ANR');

  await to(page).fill('IT00MIS');
  await to(page).press('ArrowDown');
  await to(page).press('Enter');
  await expect(to(page)).toHaveValue('Milano Smistamento · IT · IT00MIS');

  await to(page).fill('zzz');
  await expect(page.getByText('No operational point matches "zzz"')).toBeVisible();
});

test('Enter before the suggestions arrive takes the first match once they do', async ({ page }) => {
  await open(page);
  // A slow planner: the answer comes 800 ms after the typing.
  await page.route((u) => u.pathname === '/api/places', async (r) => { await new Promise((res) => setTimeout(res, 800)); await r.fallback(); });
  await from(page).fill('Antwerpen');
  await from(page).press('Enter');
  await expect(from(page)).toHaveValue(/^Antwerpen.+/); // the place's full name, not what was typed
  await expect(page.getByRole('listbox', { name: 'From suggestions' })).toBeHidden();
  // Not sent meanwhile: the form is still on the Plan screen.
  await expect(page).not.toHaveURL(/screen=plans/);
  // No match: the note says so and nothing is picked.
  await to(page).fill('Xyzzy');
  await to(page).press('Enter');
  await expect(page.getByText(/No operational point matches "Xyzzy"/)).toBeVisible();
  await expect(to(page)).toHaveValue('Xyzzy');
});

test('missing fields are named, and focus goes to the first', async ({ page }) => {
  await open(page);
  await page.getByRole('button', { name: 'Find routes' }).click();
  await expect(page.getByRole('alert')).toContainText('Choose where the journey starts. Choose where the journey ends. Choose a train.');
  await expect(from(page)).toBeFocused();
  await expect(from(page)).toHaveAttribute('aria-invalid', 'true');
});

test('a full request goes to the Plans screen with the options as levels, and is remembered', async ({ page }) => {
  await open(page);
  await from(page).fill('Köln');
  await from(page).press('Enter');
  await page.getByRole('button', { name: '+ Add a via point' }).click();
  await page.getByRole('combobox', { name: 'Via 1' }).fill('Basel');
  await page.getByRole('combobox', { name: 'Via 1' }).press('Enter');
  await to(page).fill('Milano');
  await to(page).press('Enter');
  await page.getByLabel('With', { exact: true }).selectOption({ label: 'Container train 600 m (example)' });
  await expect(page.getByLabel('have missing data')).toBeChecked();
  await page.getByLabel('need an exceptional transport').check();
  await page.getByRole('button', { name: 'Find routes' }).click();
  await expect(page).toHaveURL(/screen=plans/);

  const req = await page.evaluate(async ([plan, url]) => (await import(plan)).currentRequest((await import(url)).parseHash(location.hash)), ['/src/screens/plan.ts', '/src/state/url.ts']);
  expect(req).toMatchObject({
    env: 'uat',
    origin: { iri: expect.stringContaining('DE0KKOE') },
    via: [{ iri: expect.stringContaining('CH00BSL') }],
    destination: { iri: expect.stringContaining('IT00MIS') },
    trains: [{ id: 'example-container' }],
    options: { accept_missing_data: true, accept_operational: true, accept_exceptional_transport: true },
  });

  await page.getByRole('link', { name: 'Plan', exact: true }).click();
  const recent = page.getByRole('list', { name: 'Recent journeys' });
  await expect(recent.getByRole('button')).toHaveText(['Köln Hbf · DE · DE0KKOE to Milano Smistamento · IT · IT00MIS via Basel SBB RB · CH · CH00BSL, Container train 600 m (example)']);
});

test('an example journey fills the form', async ({ page }) => {
  await open(page);
  await expect(page.getByText('Your last journeys appear here.')).toBeVisible();
  await page.getByRole('list', { name: 'Example journeys' }).getByRole('button', { name: /Oslo S to Bergen, passenger EMU/ }).click();
  await expect(from(page)).toHaveValue('Oslo S · NO · NO00OSL');
  await expect(to(page)).toHaveValue('Bergen · NO · NO00BRG');
  await expect(page.getByLabel('With', { exact: true })).toHaveValue('example-emu');
  await page.getByRole('button', { name: 'Swap from and to' }).click();
  await expect(from(page)).toHaveValue('Bergen · NO · NO00BRG');
});

test('clicking the map sets From, then To', async ({ page }) => {
  await open(page);
  const canvas = page.locator('.maplibregl-canvas');
  await canvas.click({ position: await mapAt(page, 0.3, 0.4) });
  await expect(from(page)).toHaveValue(/^Map point /);
  await canvas.click({ position: await mapAt(page, 0.5, 0.6) });
  await expect(to(page)).toHaveValue(/^Map point /);
  await expect(page.locator('.pin')).toHaveCount(2);
});

test('no saved trains: points to the Trains screen', async ({ page }) => {
  await open(page);
  await expect(page.getByText('No saved trains in this browser yet')).toBeVisible();
  await page.getByRole('link', { name: 'Trains screen' }).click();
  await expect(page).toHaveURL(/screen=trains/);
});

test('screenshot of the Plan screen at 1440 px', async ({ page }, info) => {
  await open(page);
  await page.getByRole('list', { name: 'Example journeys' }).getByRole('button', { name: /Antwerpen-Noord/ }).click();
  await page.screenshot({ path: info.outputPath('plan-1440.png') });
});

test('example journeys take the planner\'s place for each code, not the example list\'s IRI', async ({ page }) => {
  await open(page);
  const real = (code: string) => `http://data.europa.eu/949/functionalInfrastructure/operationalPoints/real-${code}`;
  await page.route((u) => u.pathname === '/api/places', (r) => {
    const q = new URL(r.request().url()).searchParams.get('q') ?? '';
    const label = q === 'NO00OSL' ? 'Oslo S' : 'Bergen';
    return r.fulfill({ json: [{ iri: real(q), label, uopid: q, country: 'NO' }] });
  });
  await page.getByRole('list', { name: 'Example journeys' }).getByRole('button', { name: /Oslo S to Bergen, passenger EMU/ }).click();
  await expect(from(page)).toHaveValue('Oslo S · NO · NO00OSL');
  const asked: { origin: { iri: string }; destination: { iri: string } }[] = [];
  await page.route((u) => u.pathname === '/api/journeys', (r) => { asked.push(r.request().postDataJSON()); return r.fulfill({ status: 501, json: {} }); });
  await page.getByRole('button', { name: 'Find routes' }).click();
  await expect.poll(() => asked.length).toBe(1);
  expect(asked[0].origin.iri).toBe(real('NO00OSL'));
  expect(asked[0].destination.iri).toBe(real('NO00BRG'));
});

test('a first visit offers a worked example that plans in one click', async ({ page }) => {
  await open(page);
  const box = page.getByRole('region', { name: 'New here? See an example' });
  await expect(box).toBeVisible();
  await box.getByRole('button', { name: 'Show the example' }).click();
  await expect(page).toHaveURL(/screen=plans/);
  await expect(page).toHaveURL(/from=op(%3A|:)NO00OSL/);
  await expect(page).toHaveURL(/trn=Diesel(\+|%20)multiple(\+|%20)unit/);
  await expect(page.getByRole('heading', { name: /plans? found/ })).toBeVisible();
  // Once a journey has been asked, the Plan screen no longer offers it.
  await page.goto('/#env=uat');
  await expect(page.getByRole('heading', { name: 'Where from, where to, with what?' })).toBeVisible();
  await expect(page.getByRole('region', { name: 'New here? See an example' })).toHaveCount(0);
});

test('the worked example also shows why a route can fail, with the electric train', async ({ page }) => {
  await open(page);
  await page.getByRole('region', { name: 'New here? See an example' }).getByRole('button', { name: 'why a route can fail' }).click();
  await expect(page).toHaveURL(/screen=plans/);
  await expect(page).toHaveURL(/trn=Passenger(\+|%20)EMU/);
});

test('example trains carry ERA concepts, as the planner compares them (#411)', () => {
  const trains = JSON.parse(readFileSync(new URL('../src/api/fixtures/example-trains.json', import.meta.url), 'utf8'));
  for (const tr of trains as { vehicles: { values: Record<string, unknown> }[] }[]) {
    for (const v of tr.vehicles) {
      for (const k of ['wheelSetGauge', 'energySupplySystem', 'gaugingProfile']) {
        const vals = v.values[k] as unknown[] | undefined;
        if (vals) for (const x of vals) expect(String(x)).toMatch(/^http:\/\/data\.europa\.eu\/949\/concepts\//);
      }
      expect(v.values.length, 'length is trainLength').toBeUndefined();
    }
  }
});
