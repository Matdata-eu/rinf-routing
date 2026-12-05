import { expect, mockPlanner, test } from './fixtures';

// Option IRIs the rules renamed (PR 193): a train stored before the change sends the new ones.
const OLD = 'http://w3id.org/rinf-routing/ns#FireCategoryB';
const NEW = 'http://data.europa.eu/949/concepts/rolling-stock-fire/eratv/20';

test('migrate: a stored train with an old fire category sends the new IRI', async ({ page }) => {
  const requests = await mockPlanner(page);
  const train = { id: 's1', label: 'Old freight', vehicles: [{ id: 'v1', label: 'Wagon', values: { fireCategory: OLD, wheelSetGauge: ['x', OLD] } }], groups: [{ vehicle: 'v1', count: 3 }] };
  await page.addInitScript((t) => localStorage.setItem('rr.trains', JSON.stringify([t])), train);
  await page.goto('/#env=uat');
  for (const [name, text] of [['From', 'Antwerpen'], ['To', 'Milano']]) {
    await page.getByRole('combobox', { name }).fill(text);
    await expect(page.getByRole('option').first()).toBeVisible();
    await page.getByRole('combobox', { name }).press('Enter');
  }
  await page.getByLabel('With', { exact: true }).selectOption({ label: 'Old freight' });
  await page.getByRole('button', { name: 'Find routes' }).click();
  await expect(page).toHaveURL(/screen=plans/);
  await expect.poll(() => requests.some((r) => r.url.pathname === '/api/journeys')).toBe(true);
  const sent = requests.find((r) => r.url.pathname === '/api/journeys')!.body as { trains: { vehicles: { values: Record<string, unknown> }[] }[] };
  expect(sent.trains[0].vehicles[0].values).toEqual({ fireCategory: NEW, wheelSetGauge: ['x', NEW] });
});

test('migrate: a stored train with an old safe consist length choice sends ERA\'s scl code (#308)', async ({ page }) => {
  const requests = await mockPlanner(page);
  const RR = 'http://w3id.org/rinf-routing/ns#';
  const SCL = 'http://data.europa.eu/949/concepts/safe-consist-length/';
  const train = { id: 's2', label: 'Old loco', vehicles: [
    { id: 'v1', label: 'Loco', values: { safeConsistLength: [`${RR}SafeConsistLengthSil4`] } },
    { id: 'v2', label: 'Other loco', values: { safeConsistLength: [`${RR}SafeConsistLengthSil2`, `${RR}SafeConsistLengthNone`] } },
  ], groups: [{ vehicle: 'v1', count: 1 }, { vehicle: 'v2', count: 1 }] };
  await page.addInitScript((t) => localStorage.setItem('rr.trains', JSON.stringify([t])), train);
  await page.goto('/#env=uat');
  for (const [name, text] of [['From', 'Antwerpen'], ['To', 'Milano']]) {
    await page.getByRole('combobox', { name }).fill(text);
    await expect(page.getByRole('option').first()).toBeVisible();
    await page.getByRole('combobox', { name }).press('Enter');
  }
  await page.getByLabel('With', { exact: true }).selectOption({ label: 'Old loco' });
  await page.getByRole('button', { name: 'Find routes' }).click();
  await expect.poll(() => requests.some((r) => r.url.pathname === '/api/journeys')).toBe(true);
  const sent = requests.find((r) => r.url.pathname === '/api/journeys')!.body as { trains: { vehicles: { values: Record<string, unknown> }[] }[] };
  expect(sent.trains[0].vehicles.map((v) => v.values)).toEqual([{ safeConsistLength: [`${SCL}04`] }, { safeConsistLength: [`${SCL}02`, `${SCL}00`] }]);
});

test('migrate: a stored train drops the braking inputs of #353 (#349)', async ({ page }) => {
  const requests = await mockPlanner(page);
  const RR = 'http://w3id.org/rinf-routing/ns#';
  const train = { id: 's3', label: 'Old braked', values: { brakedMassPercentage: 80, brakePosition: `${RR}BrakePositionG`, brakeResponseTime: 3 },
    vehicles: [{ id: 'v1', label: 'Wagon', values: { brakedMass: 40, brakedMassPercentage: 85, fireCategory: `${RR}FireCategoryB` } }],
    groups: [{ vehicle: 'v1', count: 2 }] };
  await page.addInitScript((t) => localStorage.setItem('rr.trains', JSON.stringify([t])), train);
  await page.goto('/#env=uat');
  for (const [name, text] of [['From', 'Antwerpen'], ['To', 'Milano']]) {
    await page.getByRole('combobox', { name }).fill(text);
    await expect(page.getByRole('option').first()).toBeVisible();
    await page.getByRole('combobox', { name }).press('Enter');
  }
  await page.getByLabel('With', { exact: true }).selectOption({ label: 'Old braked' });
  await page.getByRole('button', { name: 'Find routes' }).click();
  await expect.poll(() => requests.some((r) => r.url.pathname === '/api/journeys')).toBe(true);
  const sent = requests.find((r) => r.url.pathname === '/api/journeys')!.body as { trains: { values?: Record<string, unknown>; vehicles: { values: Record<string, unknown> }[] }[] };
  expect(sent.trains[0].values).toEqual({ brakeResponseTime: 3 });
  expect(sent.trains[0].vehicles[0].values).toEqual({ fireCategory: NEW });
});
