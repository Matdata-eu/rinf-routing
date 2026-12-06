import { expect, isPlanner, mockPlanner, test } from './fixtures';
import type { Page } from '@playwright/test';

/** Answers /api/trains/combine like the planner: the train's length summed, the gauge from the vehicles. */
async function planner(page: Page) {
  await mockPlanner(page);
  const bodies: Record<string, unknown>[] = [];
  await page.route((u) => isPlanner(u) && u.pathname === '/api/trains/combine', async (r) => {
    const t = r.request().postDataJSON();
    bodies.push(t);
    const len = t.groups.reduce((s: number, g: { vehicle: string; count: number }) => s + (t.vehicles.find((v: { id: string }) => v.id === g.vehicle)?.values?.trainLength ?? 0) * g.count, 0);
    const lead = t.groups.find((g: { roles?: string[] }) => g.roles?.includes('leading_cab')) ?? t.groups[0];
    return r.fulfill({ json: { train: t.id, values: [
      { key: 'wheelSetGauge', value: [1435], set_by: t.vehicles.map((v: { id: string }) => v.id) },
      { key: 'trainLength', value: Math.round(len * 10) / 10, set_by: t.vehicles.map((v: { id: string }) => v.id) },
      { key: 'trainProtection', value: null, set_by: [] },
      { key: 'leadingCab', value: lead.vehicle, set_by: [lead.vehicle] },
    ] } });
  });
  await page.route((u) => isPlanner(u) && u.pathname === '/api/eratv', (r) => r.fulfill({ json: { lookup: true, stored: 0, ready: true, source: 'eratv' } }));
  await page.goto('/#screen=trains');
  return bodies;
}

test('train builder: compose a train, see the combined values, save it for the Plan screen', async ({ page }) => {
  const bodies = await planner(page);
  await page.getByRole('button', { name: 'New train' }).click();
  await page.getByLabel('Name').fill('Container shuttle');
  const add = page.getByLabel('Add a vehicle');
  await add.selectOption({ label: 'Electric locomotive, 4 axles' });
  await add.selectOption({ label: "Container wagon Sgns 60'" });
  const groups = page.getByRole('list', { name: 'Vehicles, front to back' });
  await expect(groups.getByRole('listitem')).toHaveCount(2);
  await expect(groups.getByRole('listitem').first()).toContainText('Electric locomotive');
  await expect(page.getByLabel('Leading cab').first()).toBeChecked();
  await expect(page.locator('#g0-kind')).toHaveValue('traction');
  await expect(page.locator('#g1-kind')).toHaveValue('load');

  // The row is drawn again once the second vehicle is in; fill it only then, and check the value
  // before Enter, so a redraw during the fill can't leave 301 (#465).
  const count = page.locator('#g1-count');
  await expect(count).toHaveValue('1');
  await count.fill('30');
  await expect(count).toHaveValue('30');
  await count.press('Enter');
  await expect(page.locator('figcaption')).toContainText('31 vehicles · about 610.6 m');
  const table = page.getByRole('table', { name: 'The train’s value per rule' });
  await expect(table.getByRole('row', { name: /Train length 610.6/i })).toBeVisible();
  await expect(table.getByRole('row', { name: /Train protection/i })).toContainText('not checked: a vehicle has no value');
  await expect(page.getByText('3 of 4 rules')).toBeVisible();
  const last = bodies.at(-1)!;
  expect(last).not.toHaveProperty('env'); // a Train has no env field
  expect(last).toMatchObject({ label: 'Container shuttle', groups: [{ count: 1, kind: 'traction', roles: ['leading_cab'] }, { count: 30, kind: 'load' }] });

  await page.getByRole('button', { name: 'Save train' }).click();
  await expect(page.getByRole('status').filter({ hasText: 'Saved “Container shuttle”' })).toBeVisible();
  await page.getByRole('link', { name: 'Plan', exact: true }).click();
  await expect(page.getByLabel('With', { exact: true }).locator('option', { hasText: 'Container shuttle' })).toHaveCount(1);
});

test('train builder: reorder with the keyboard and the buttons, reverse, and one leading cab', async ({ page }) => {
  await planner(page);
  await page.getByRole('combobox', { name: 'Open a train' }).selectOption({ label: 'Container train 600 m (example)' });
  const items = page.getByRole('list', { name: 'Vehicles, front to back' }).getByRole('listitem');
  await expect(items).toHaveCount(2);
  await items.nth(1).focus();
  await page.keyboard.press('Alt+ArrowUp');
  await expect(items.first()).toContainText('Container wagon');
  await expect(page.locator('li[data-group="0"]')).toBeFocused();
  // The combined values come back later and redraw the builder: the focus stays on the row.
  await page.waitForTimeout(600);
  await expect(page.getByText('Combining the vehicles…')).toHaveCount(0);
  await expect(page.locator('li[data-group="0"]')).toBeFocused();
  await expect(page.getByText('The leading cab is not at the front of the train.')).toBeVisible();

  await page.getByRole('button', { name: /Move Electric locomotive.* towards the front/ }).click();
  await expect(items.first()).toContainText('Electric locomotive');
  await expect(page.getByText('The leading cab is not at the front of the train.')).toBeHidden();

  await page.getByRole('button', { name: '⇄ Reverse' }).click();
  await expect(items.first()).toContainText('Container wagon');

  // Ticking another group's leading cab moves it there: a train has one.
  await page.locator('#g0-leading_cab').check();
  await expect(page.locator('#g1-leading_cab')).not.toBeChecked();
  await expect(page.locator('#g0-leading_cab')).toBeFocused();
});

test('train builder: drawing folds long runs and marks the cab, pantograph and tail', async ({ page }, info) => {
  await planner(page);
  await page.getByRole('combobox', { name: 'Open a train' }).selectOption({ label: 'Container train 600 m (example)' });
  await expect(page.locator('.tv.cab')).toHaveCount(1);
  await expect(page.locator('.tv-panto')).toHaveCount(1);
  await expect(page.locator('.tv.fold')).toHaveText('… 27 more');
  await expect(page.locator('.tv.tail')).toHaveCount(1);
  await page.screenshot({ path: info.outputPath('train-builder-1440.png') });
});

test('train builder: a planner error is said, and the train still saves', async ({ page }) => {
  await mockPlanner(page);
  await page.route((u) => isPlanner(u) && u.pathname === '/api/trains/combine', (r) => r.fulfill({ status: 422, json: {} }));
  await page.goto('/#screen=trains');
  await page.getByRole('combobox', { name: 'Open a train' }).selectOption({ label: 'Passenger EMU, 6 cars (example)' });
  await expect(page.getByRole('alert')).toContainText('The planner did not accept this train');
  await page.getByRole('button', { name: 'Save train' }).click();
  await expect(page.getByRole('combobox', { name: 'Open a train' })).toHaveValue(/^own:/);
  await page.getByRole('button', { name: 'Delete this train' }).click();
  await expect(page.getByRole('heading', { name: 'Your trains (0)' })).toBeVisible();
});

test('train builder: derive the same load with each of my other locomotives', async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem('rr.vehicles', JSON.stringify([
    { id: 'my-vectron', label: 'Vectron AC loco', values: { length: 19 } },
    { id: 'my-66', label: 'Class 66 diesel loco', values: { length: 21 } },
    { id: 'my-wagon', label: 'Tank wagon', values: { length: 15 } },
  ])));
  await planner(page);
  await page.getByRole('button', { name: 'New train' }).click();
  await page.getByLabel('Name').fill('Container shuttle');
  const add = page.getByLabel('Add a vehicle');
  await add.selectOption({ label: 'Electric locomotive, 4 axles' });
  await add.selectOption({ label: "Container wagon Sgns 60'" });
  await page.locator('#g1-count').fill('20');
  await page.locator('#g1-count').press('Enter');
  await expect(page.getByRole('listitem', { name: /Electric locomotive.*traction/ })).toBeVisible();

  await page.getByText('Derive trains: this load with my other locomotives').click();
  const locos = page.getByRole('group', { name: 'Locomotives' });
  await expect(locos.getByRole('checkbox')).toHaveCount(2); // not the wagon, not this train's own loco
  await locos.getByLabel('Class 66 diesel loco').uncheck();
  await page.getByRole('button', { name: 'Create the trains' }).click();
  await expect(page.getByRole('status').filter({ hasText: 'Created' })).toHaveText('Created 1 train: Container shuttle with Vectron AC loco. They are offered on the Plan screen.');
  await expect(page.getByRole('button', { name: 'Create the trains' })).toBeFocused();

  const trains = await page.evaluate(() => JSON.parse(localStorage.getItem('rr.trains') ?? '[]'));
  expect(trains).toHaveLength(1);
  expect(trains[0]).toMatchObject({
    label: 'Container shuttle with Vectron AC loco',
    groups: [{ vehicle: 'my-vectron', count: 1, kind: 'traction', roles: ['leading_cab'] }, { count: 20, kind: 'load' }],
  });
  expect(trains[0].vehicles.map((v: { id: string }) => v.id).sort()).toEqual(['my-vectron', trains[0].groups[1].vehicle].sort());

  // Again: nothing doubled.
  await page.getByRole('button', { name: 'Create the trains' }).click();
  await expect(page.getByRole('status').filter({ hasText: 'No new trains' })).toHaveText('No new trains. Already there: Container shuttle with Vectron AC loco.');
});
