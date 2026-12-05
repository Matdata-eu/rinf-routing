// Braking inputs for the whole train (#353, rules from PR 351): λ worked out by the planner or
// entered, and the brake position.
import { expect, isPlanner, META, mockPlanner, test } from './fixtures';
import type { Meta } from '../src/api/types';

const RR = 'http://w3id.org/rinf-routing/ns#';

test('λ shows what the planner worked out, can be entered, and the brake position is saved', async ({ page }) => {
  await mockPlanner(page);
  const bodies: { values?: Record<string, unknown> }[] = [];
  let lambda: number | null = 65.6;
  await page.route((u) => isPlanner(u) && u.pathname === '/api/trains/combine', (r) => {
    const tr = r.request().postDataJSON();
    bodies.push(tr);
    const entered = tr.values?.brakedMassPercentage;
    return r.fulfill({ json: { train: tr.id, values: [{ key: 'brakedMassPercentage', value: entered ?? lambda, set_by: [] }] } });
  });
  await page.route((u) => isPlanner(u) && u.pathname === '/api/eratv', (r) => r.fulfill({ json: { lookup: true, stored: 0, ready: true, source: 'eratv' } }));
  await page.goto('/#screen=trains');
  await page.getByRole('combobox', { name: 'Open a train' }).selectOption({ label: 'Passenger EMU, 6 cars (example)' });
  const field = page.getByRole('spinbutton', { name: 'Braked mass percentage (λ)' });
  await expect(field).toHaveValue('');
  await expect(field).toHaveAttribute('placeholder', '65.6');
  await expect(field).toHaveAccessibleDescription(/Worked out from the vehicles: 65.6 %/);

  await field.fill('0');
  await field.press('Tab');
  await expect(page.locator('#train-lambda-err')).toHaveText('Write a percentage above 0, at most 250.');
  await field.fill('80');
  await field.press('Tab');
  await expect.poll(() => bodies.at(-1)?.values?.brakedMassPercentage).toBe(80);
  await expect(page.getByRole('spinbutton', { name: 'Braked mass percentage (λ)' })).toHaveAccessibleDescription(/Entered for the train/);

  const pos = page.getByRole('combobox', { name: 'Brake position' });
  await expect(pos).toHaveValue('');
  await pos.selectOption({ label: 'G (goods)' });
  await expect.poll(() => bodies.at(-1)?.values?.brakePosition).toBe(`${RR}BrakePositionG`);
  await page.getByRole('button', { name: 'Save train' }).click();
  const saved = () => page.evaluate(() => JSON.parse(localStorage.getItem('rr.trains') ?? '[]')[0]?.values);
  expect(await saved()).toEqual({ brakedMassPercentage: 80, brakePosition: `${RR}BrakePositionG` });

  // a vehicle without the values: no λ, and the field says why
  lambda = null;
  await page.getByRole('spinbutton', { name: 'Braked mass percentage (λ)' }).fill('');
  await page.getByRole('spinbutton', { name: 'Braked mass percentage (λ)' }).press('Tab');
  await expect(page.getByRole('spinbutton', { name: 'Braked mass percentage (λ)' })).toHaveAccessibleDescription(/not every vehicle has a braked mass/);
});

const ERA = 'http://data.europa.eu/949/';
const INPUTS_META = {
  ...META,
  inputs: [
    { key: 'brakedMass', path: `${ERA}withBrakedMass`, label: 'Braked mass', datatype: 'decimal', unit: 't', multiple: false, group: 'Speed and braking', scope: 'all', order: 216 },
    { key: 'brakedMassPercentage', path: `${ERA}withBrakedMassPercentage`, label: 'Braked mass percentage', datatype: 'decimal', unit: '%', multiple: false, group: 'Speed and braking', scope: 'all', order: 217 },
    { key: 'brakePosition', path: `${RR}brakePosition`, label: 'Brake position', datatype: 'concept', multiple: false, group: 'Speed and braking', scope: 'train', order: 218,
      values: [{ iri: `${RR}BrakePositionG`, label: 'G (goods)' }, { iri: `${RR}BrakePositionP`, label: 'P (passenger)' }, { iri: `${RR}BrakePositionR`, label: 'R (rapid)' }] },
  ],
} as Meta;

test('the vehicle editor has the braked mass and percentage, not the train’s brake position', async ({ page }) => {
  await mockPlanner(page, INPUTS_META);
  await page.goto('/#screen=trains');
  await page.getByRole('button', { name: 'New vehicle' }).click();
  await expect(page.locator('details.vcard[data-key="brakedMass"]')).toBeVisible();
  await expect(page.locator('details.vcard[data-key="brakePosition"]')).toHaveCount(0);
  const card = page.locator('details.vcard[data-key="brakedMassPercentage"]');
  await card.locator('summary').first().click();
  await expect(card).toContainText('No check reads this value yet');
  await card.getByLabel('Braked mass percentage').fill('85');
  await card.getByLabel('Braked mass percentage').press('Enter');
  await expect(card.locator('.vcard-state')).toHaveText('85 %');
});
