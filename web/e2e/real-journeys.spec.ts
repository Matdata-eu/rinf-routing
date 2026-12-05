import { readFileSync } from 'node:fs';
import { expect, mockPlanner, test } from './fixtures';
import type { JourneyResponse } from '../src/api/types';

const EXAMPLE = JSON.parse(readFileSync(new URL('../src/api/fixtures/journey-antwerpen-milano.json', import.meta.url), 'utf8')) as JourneyResponse;
const ANR = 'http://data.europa.eu/949/functionalInfrastructure/operationalPoints/BE00ANR';

/** The example plans as the planner sends them: places and infrastructure managers by IRI. */
function byIri(): JourneyResponse {
  const res = structuredClone(EXAMPLE);
  const iri = (name: string) => (name === 'Antwerpen' ? ANR : `http://example.org/fx/op-${encodeURIComponent(name)}`);
  for (const p of res.plans) for (const l of p.legs) for (const s of l.segments) {
    s.from_place = iri(s.from_place!);
    s.to_place = iri(s.to_place!);
    s.infrastructure_manager = `http://example.org/fx/im/${encodeURIComponent(s.infrastructure_manager!)}`;
  }
  return res;
}

async function plan(page: import('@playwright/test').Page) {
  const requests = await mockPlanner(page, undefined, () => ({ status: 200, json: byIri() }));
  await page.goto('/#env=uat');
  for (const [name, text] of [['From', 'Antwerpen'], ['To', 'Milano']]) {
    await page.getByRole('combobox', { name }).fill(text);
    await expect(page.getByRole('option').first()).toBeVisible();
    await page.getByRole('combobox', { name }).press('Enter');
  }
  await page.getByLabel('With', { exact: true }).selectOption('example-container');
  await page.getByRole('button', { name: 'Find routes' }).click();
  return requests;
}

test('real journeys: places are searched in the planner, for the environment in use', async ({ page }) => {
  const requests = await plan(page);
  const search = requests.filter((r) => r.url.pathname === '/api/places');
  expect(search.length).toBeGreaterThan(0);
  expect(search.at(-1)!.url.searchParams.get('q')).toBe('Milano');
  expect(search.at(-1)!.url.searchParams.get('env')).toBe('uat');
});

test('real journeys: places and infrastructure managers sent as IRIs read as names', async ({ page }) => {
  await plan(page);
  await page.getByRole('link', { name: 'Why C? Findings and data of plan 2' }).click();
  // A searched place keeps its label; another place reads as the IRI's last part; no IRI shows.
  await expect(page.locator('.seg-group h3').first()).toHaveText(/op-Brig – op-Domodossola/);
  await expect(page.locator('.pass li').first()).toContainText('Antwerpen-Noord – op-Liège');
  await expect(page.getByText('Infrastructure managers: Infrabel, DB InfraGO, SBB Infrastructure, RFI')).toBeVisible();
  await expect(page.locator('.detail')).not.toContainText('http://example.org');
  // A value missing in RINF: the help is to publish it, not the rule's remedies for a failure.
  const missing = page.locator('.seg-group', { hasText: 'op-Li' }).locator('.acts li');
  await expect(missing).toHaveText(['Ask Infrabel to publish the value in RINF.']);
});
