// The stopping distance for the whole train (#349, rules from PR 362): entered as a pair with the
// speed it is from, else the emergency stopping distance declared for the vehicle types.
import { expect, isPlanner, META, mockPlanner, test } from './fixtures';
import type { Meta } from '../src/api/types';

test('the stopping distance shows the declared one, is entered as a pair and is saved', async ({ page }) => {
  await mockPlanner(page);
  const bodies: { values?: Record<string, unknown> }[] = [];
  let declared: number | null = 1040;
  await page.route((u) => isPlanner(u) && u.pathname === '/api/trains/combine', (r) => {
    const tr = r.request().postDataJSON();
    bodies.push(tr);
    return r.fulfill({ json: { train: tr.id, values: [
      { key: 'maxSpeed', value: 160, set_by: [] },
      { key: 'emergencyStoppingDistance', value: declared, set_by: [] },
    ] } });
  });
  await page.route((u) => isPlanner(u) && u.pathname === '/api/eratv', (r) => r.fulfill({ json: { lookup: true, stored: 0, ready: true, source: 'eratv' } }));
  await page.goto('/#screen=trains');
  await page.getByRole('combobox', { name: 'Open a train' }).selectOption({ label: 'Passenger EMU, 6 cars (example)' });
  const group = page.getByRole('group', { name: 'Stopping distance' });
  const dist = group.getByRole('spinbutton', { name: 'Stopping distance in metres' });
  const speed = group.getByRole('spinbutton', { name: 'Speed the stopping distance is from, in km/h' });
  await expect(dist).toHaveValue('');
  await expect(dist).toHaveAttribute('placeholder', '1040');
  await expect(speed).toHaveAttribute('placeholder', '160');
  await expect(dist).toHaveAccessibleDescription(/From the vehicles: 1,040 m from 160 km\/h/);

  // one without the other is not sent: the planner needs both
  await dist.fill('900');
  await dist.press('Tab');
  await expect(page.locator('#train-stop-err')).toHaveText('Enter the speed this distance is from too.');
  expect(bodies.some((b) => b.values?.stoppingDistance !== undefined)).toBe(false);
  await speed.fill('0');
  await speed.press('Tab');
  await expect(page.locator('#train-stop-err')).toHaveText('Write a speed in km/h above 0, at most 500.');
  await speed.fill('120');
  await speed.press('Tab');
  await expect.poll(() => bodies.at(-1)?.values).toMatchObject({ stoppingDistance: 900, stoppingDistanceSpeed: 120 });
  await expect(page.locator('#train-stop-err')).toHaveText('');
  await expect(page.getByRole('spinbutton', { name: 'Stopping distance in metres' })).toHaveAccessibleDescription(/Entered for the train/);
  await page.getByRole('button', { name: 'Save train' }).click();
  const saved = () => page.evaluate(() => JSON.parse(localStorage.getItem('rr.trains') ?? '[]')[0]?.values);
  expect(await saved()).toEqual({ stoppingDistance: 900, stoppingDistanceSpeed: 120 });

  // emptied, and a vehicle without a declared distance: the help asks for the operator's own
  declared = null;
  await page.getByRole('spinbutton', { name: 'Stopping distance in metres' }).fill('');
  await page.getByRole('spinbutton', { name: 'Stopping distance in metres' }).press('Tab');
  await expect(page.locator('#train-stop-err')).toHaveText('Enter the stopping distance from this speed too.');
  await expect.poll(() => bodies.at(-1)?.values?.stoppingDistance).toBeUndefined();
  await page.getByRole('spinbutton', { name: 'Speed the stopping distance is from, in km/h' }).fill('');
  await page.getByRole('spinbutton', { name: 'Speed the stopping distance is from, in km/h' }).press('Tab');
  await expect(page.getByRole('spinbutton', { name: 'Stopping distance in metres' })).toHaveAccessibleDescription(/from your own brake calculation \(e\.g\. from the braked-weight percentage\)/);
  await expect(page.getByRole('spinbutton', { name: 'Stopping distance in metres' })).toHaveAttribute('placeholder', '');
});

const RR = 'http://w3id.org/rinf-routing/ns#';
const INPUTS_META = {
  ...META,
  inputs: [
    { key: 'emergencyStoppingDistance', path: 'http://data.europa.eu/949/profileStoppingDistance', label: 'Declared emergency stopping distance', datatype: 'decimal', unit: 'm', multiple: false, group: 'Speed and braking', scope: 'all', order: 212, combine_by: 'max' },
    { key: 'stoppingDistance', path: `${RR}stoppingDistance`, label: 'Stopping distance', datatype: 'decimal', unit: 'm', multiple: false, group: 'Speed and braking', scope: 'train', order: 213, combine_by: 'max' },
    { key: 'stoppingDistanceSpeed', path: `${RR}stoppingDistanceSpeed`, label: 'Stopping distance from speed', datatype: 'decimal', unit: 'km/h', multiple: false, group: 'Speed and braking', scope: 'train', order: 214, combine_by: 'min' },
  ],
} as Meta;

test('the vehicle editor has the declared stopping distance, not the train’s own', async ({ page }) => {
  await mockPlanner(page, INPUTS_META);
  await page.goto('/#screen=trains');
  await page.getByRole('button', { name: 'New vehicle' }).click();
  await expect(page.locator('details.vcard[data-key="emergencyStoppingDistance"]')).toBeVisible();
  await expect(page.locator('details.vcard[data-key="stoppingDistance"]')).toHaveCount(0);
  await expect(page.locator('details.vcard[data-key="stoppingDistanceSpeed"]')).toHaveCount(0);
});
