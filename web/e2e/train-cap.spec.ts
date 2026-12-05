// The journey form takes at most 8 trains, the planner's limit (#260), and plans of trains the
// planner only checked along the main train's routes say so (#287).
import { expect, mockPlanner, test } from './fixtures';
import EXAMPLE from '../src/api/fixtures/journey-antwerpen-milano.json' with { type: 'json' };
import TRAINS from '../src/api/fixtures/example-trains.json' with { type: 'json' };

/** Nine saved trains besides the two examples: more than a journey can take. */
const SAVED = Array.from({ length: 9 }, (_, i) => ({ ...TRAINS[0], id: `saved-${i + 1}`, label: `Saved train ${i + 1}` }));

const request = (page: import('@playwright/test').Page) => page.evaluate(async ([plan, url]) => (await import(plan)).currentRequest((await import(url)).parseHash(location.hash)), ['/src/screens/plan.ts', '/src/state/url.ts']);

test('the other trains stop at 7, so a journey never has more than 8 trains', async ({ page }) => {
  await page.addInitScript((t) => localStorage.setItem('rr.trains', JSON.stringify(t)), SAVED);
  await mockPlanner(page);
  await page.goto('/#env=uat');
  await page.getByRole('combobox', { name: 'From' }).fill('antw');
  await page.getByRole('combobox', { name: 'From' }).press('Enter');
  await page.getByRole('combobox', { name: 'To' }).fill('IT00MIS');
  await page.getByRole('combobox', { name: 'To' }).press('Enter');
  await page.getByLabel('With', { exact: true }).selectOption({ label: 'Container train 600 m (example)' });
  await page.locator('details.staged summary').click();

  const note = page.locator('#alt-max');
  await expect(note).toHaveText('Pick up to 7: a journey takes at most 8 trains, the main train included.');
  for (let i = 1; i <= 7; i++) await page.getByLabel(`Saved train ${i}`, { exact: true }).check();
  await expect(note).toHaveText(/You picked 7 other trains, the most a journey can take \(8 with the main train\)/);
  await expect(page.getByLabel('Saved train 8', { exact: true })).toBeDisabled();
  await expect(page.getByLabel('Passenger EMU, 6 cars (example)')).toBeDisabled();
  await expect(page.getByLabel('Saved train 1', { exact: true })).toBeEnabled();

  // Unticking one frees a place again.
  await page.getByLabel('Saved train 7', { exact: true }).uncheck();
  await expect(page.getByLabel('Saved train 8', { exact: true })).toBeEnabled();
  await page.getByLabel('Saved train 8', { exact: true }).check();

  await page.getByRole('button', { name: 'Find routes' }).click();
  await expect(page).toHaveURL(/screen=plans/);
  const req = await request(page);
  expect(req.trains).toHaveLength(8);
  expect(req.trains.map((t: { id: string }) => t.id)).toEqual(['example-container', ...[1, 2, 3, 4, 5, 6, 8].map((i) => `saved-${i}`)]);
});

test('a link naming more trains keeps only the first 7 others', async ({ page }) => {
  await page.addInitScript((t) => localStorage.setItem('rr.trains', JSON.stringify(t)), SAVED);
  await mockPlanner(page);
  const alt = SAVED.map((t) => encodeURIComponent(t.label)).join(',');
  await page.goto(`/#env=uat&screen=plans&from=op:BE00ANR&to=op:IT00MIS&trn=Container+train+600+m+(example)&alt=${alt}&hnd=tc`);
  await expect(page.getByRole('heading', { name: /plans found/ })).toBeVisible();
  const req = await request(page);
  expect(req.trains).toHaveLength(8);
});

test('plans of a train only checked along the main train\'s routes are marked', async ({ page }) => {
  await page.addInitScript((t) => localStorage.setItem('rr.trains', JSON.stringify(t)), SAVED);
  const answer = structuredClone(EXAMPLE) as typeof EXAMPLE & { trains_not_searched: string[] };
  answer.plans[1].legs[0].train = 'saved-1';
  answer.trains_not_searched = ['saved-1'];
  await mockPlanner(page, undefined, () => ({ status: 200, json: answer }));
  await page.goto('/#env=uat&screen=plans&from=op:BE00ANR&to=op:IT00MIS&trn=Container+train+600+m+(example)&alt=Saved+train+1&hnd=tc');
  await expect(page.getByRole('heading', { name: '4 plans found' })).toBeVisible();

  await expect(page.locator('#not-searched')).toHaveText("Only checked along the main train's routes, not searched on its own: Saved train 1. A route only this train could take is not shown.");
  const marked = page.getByRole('article', { name: 'Plan 2' });
  await expect(marked).toContainText("Main train's route, checked for Saved train 1: this train was not searched on its own.");
  await expect(page.getByRole('article', { name: 'Plan 1' }).locator('.not-searched')).toHaveCount(0);

  // The plan's own page says it too.
  await marked.locator('a.more').click();
  await expect(page).toHaveURL(/screen=detail/);
  await expect(page.locator('.detail-head .not-searched')).toContainText('checked for Saved train 1');
});
