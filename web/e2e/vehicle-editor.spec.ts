import fs from 'node:fs';
import { expect, META, mockPlanner, test } from './fixtures';
import type { Meta } from '../src/api/types';

const ESS = 'http://data.europa.eu/949/concepts/energy-supply-systems/';
const essValues = [
  { iri: `${ESS}not-electrified`, label: 'not electrified', none: true },
  ...['AC 25 kV 50 Hz', 'AC 15 kV 16.7 Hz', 'DC 3 kV', 'DC 1.5 kV', 'DC 750 V', 'DC 600 V', 'AC 12 kV 25 Hz', 'DC 1.2 kV', 'AC 6.25 kV 50 Hz']
    .map((label, i) => ({ iri: `${ESS}e${i}`, label })),
];
const RULES_META: Meta = {
  ...META,
  rules: [
    { iri: 'http://w3id.org/rinf-routing/rules#axleLoad', key: 'axleLoad', label: 'Axle load', category: 'technical', derogable: true,
      help: 'One of the track’s load capabilities allows the train’s highest axle load (t).',
      vehicle: [{ key: 'axleLoad', path: 'http://data.europa.eu/949/staticAxleLoadNormalPayload', label: 'Axle load', datatype: 'decimal', unit: 't', multiple: false, group: 'Load', comment: 'Static axle load in normal payload.' }] },
    { iri: 'http://w3id.org/rinf-routing/rules#energySupplySystem', key: 'energySupplySystem', label: 'Power supply', category: 'technical', derogable: false,
      help: 'The track’s contact line system is one the train can use.',
      vehicle: [{ key: 'energySupplySystem', path: 'http://data.europa.eu/949/energySupplySystem', label: 'Power supply', datatype: 'concept', multiple: true, group: 'Energy', values: essValues }] },
    { iri: 'http://w3id.org/rinf-routing/rules#maxTrainCurrent', key: 'maxTrainCurrent', label: 'Maximum train current', category: 'technical', derogable: false,
      help: 'The train draws no more current than the contact line allows.',
      vehicle: [{ key: 'maxTrainCurrent', path: 'http://data.europa.eu/949/maxTrainCurrent', label: 'Maximum current drawn from the contact line', datatype: 'integer', unit: 'A', multiple: false, group: 'Energy' }] },
    { iri: 'http://w3id.org/rinf-routing/rules#quiet', key: 'quiet', label: 'Quiet vehicle (TSI NOI)', category: 'operational', derogable: false,
      help: 'A quieter route asks for quiet wagons.',
      vehicle: [{ key: 'quiet', path: 'http://w3id.org/rinf-routing/ns#quiet', label: 'Quiet vehicle (TSI NOI)', datatype: 'boolean', multiple: false, group: 'Equipment the track may require' }] },
    { iri: 'http://w3id.org/rinf-routing/rules#maxTrainLength', key: 'maxTrainLength', label: 'Train length', category: 'operational', derogable: false, vehicle: [] },
  ],
} as Meta;

test('vehicle editor: cards per group, validation per field, and how many rules can check it', async ({ page }) => {
  await mockPlanner(page, RULES_META);
  await page.goto('/#screen=trains');
  await page.getByRole('button', { name: 'New vehicle' }).click();
  const name = page.getByLabel('Name', { exact: true });
  await expect(name).toBeFocused();
  await name.fill('Bi-mode loco');
  await name.press('Tab');
  await expect(page.getByRole('heading', { name: 'Vehicle: Bi-mode loco' })).toBeVisible();
  await expect(page.locator('.vgroup-title')).toHaveText(['Load', 'Energy', 'Equipment the track may require']);
  await expect(page.getByText('0 of 4 rules can be checked with this vehicle.')).toBeVisible();

  // A decimal with its unit, ERA's description, and the rule's own help.
  const axle = page.locator('details.vcard[data-key="axleLoad"]');
  await axle.locator('summary').first().click();
  await expect(axle).toContainText('Static axle load in normal payload.');
  await axle.getByText('How is this checked?').click();
  await expect(axle.locator('.how-rule')).toHaveText('Axle load · technical, derogable. One of the track’s load capabilities allows the train’s highest axle load (t).');
  await axle.getByLabel('Axle load').fill('22,5');
  await axle.getByLabel('Axle load').press('Enter');
  await expect(axle.locator('.vcard-state')).toHaveText('22.5 t');
  await expect(page.getByText('1 of 4 rules')).toBeVisible();

  // An integer refuses a fraction, says why, and keeps focus on the field.
  const amp = page.locator('details.vcard[data-key="maxTrainCurrent"]');
  await amp.locator('summary').first().click();
  const ampIn = amp.getByLabel('Maximum current drawn from the contact line');
  await ampIn.fill('1200.5');
  await ampIn.press('Enter');
  await expect(amp.locator('.err')).toHaveText('Write a whole number of A.');
  await expect(amp.getByLabel('Maximum current drawn from the contact line')).toHaveAttribute('aria-invalid', 'true');
  await expect(amp.getByLabel('Maximum current drawn from the contact line')).toBeFocused();
  await amp.getByLabel('Maximum current drawn from the contact line').fill('1200');
  await amp.getByLabel('Maximum current drawn from the contact line').press('Enter');
  await expect(amp.locator('.vcard-state')).toHaveText('1,200 A');

  // A code list: the none value says what it means, long lists filter and fold.
  const ess = page.locator('details.vcard[data-key="energySupplySystem"]');
  await ess.locator('summary').first().click();
  await expect(ess.getByRole('checkbox')).toHaveCount(8);
  await ess.getByRole('checkbox', { name: 'not electrified (also runs where the track has none)' }).check();
  await ess.getByLabel('Filter power supply').fill('15 kV');
  await expect(ess.getByRole('checkbox')).toHaveCount(1);
  await ess.getByRole('checkbox', { name: 'AC 15 kV 16.7 Hz' }).check();
  await expect(ess.locator('.vcard-state')).toHaveText('not electrified (also runs where the track has none), AC 15 kV 16.7 Hz');
  await ess.getByLabel('Filter power supply').fill('');
  await ess.getByRole('button', { name: 'Show 2 more' }).click();
  await expect(ess.getByRole('checkbox')).toHaveCount(10);

  // A boolean: not checked, yes or no.
  const quiet = page.locator('details.vcard[data-key="quiet"]');
  await quiet.locator('summary').first().click();
  await expect(quiet.getByRole('radio', { name: 'Not checked' })).toBeChecked();
  await quiet.getByRole('radio', { name: 'Yes' }).check();
  await expect(page.getByText('4 of 4 rules')).toBeVisible();

  const saved = await page.evaluate(() => JSON.parse(localStorage.getItem('rr.vehicles') ?? '[]'));
  expect(saved[0]).toMatchObject({ label: 'Bi-mode loco', values: { axleLoad: 22.5, maxTrainCurrent: 1200, energySupplySystem: [`${ESS}not-electrified`, `${ESS}e1`], quiet: true } });

  await ess.getByRole('button', { name: 'Show fewer' }).click();
  await page.getByRole('heading', { name: 'Vehicle: Bi-mode loco' }).scrollIntoViewIfNeeded();
  await page.screenshot({ path: test.info().outputPath('vehicle-editor.png') });
  await page.getByRole('button', { name: 'Done' }).click();
  await expect(page.getByRole('button', { name: 'Edit Bi-mode loco' })).toBeFocused();
  await expect(page.locator('.vehicle-list li')).toContainText('4 of 4 rules can be checked');
});

test('vehicle editor: a vehicle round-trips through Turtle export and import', async ({ page }) => {
  await mockPlanner(page, RULES_META);
  await page.goto('/#screen=trains');
  const vehicle = { id: 'v-1', label: 'Wagon', values: { axleLoad: 20, energySupplySystem: [`${ESS}e2`], maxTrainCurrent: 0, quiet: false } };
  await page.evaluate((v) => localStorage.setItem('rr.vehicles', v), JSON.stringify([vehicle]));
  await page.reload();
  await page.getByRole('button', { name: 'Edit Wagon' }).click();
  const quiet = page.locator('details.vcard[data-key="quiet"]');
  await quiet.locator('summary').first().click();
  await expect(quiet.getByRole('radio', { name: 'No', exact: true })).toBeChecked();
  await quiet.getByRole('radio', { name: 'Yes' }).check();
  await page.getByRole('button', { name: 'Done' }).click();

  const dl = page.waitForEvent('download');
  await page.getByRole('button', { name: 'Export vehicles as Turtle' }).click();
  const ttl = fs.readFileSync(await (await dl).path(), 'utf8');
  expect(ttl).toContain('<http://w3id.org/rinf-routing/ns#quiet> true');
  await page.evaluate(() => localStorage.removeItem('rr.vehicles'));
  await page.reload();
  await page.getByLabel('Import a file').setInputFiles({ name: 'wagon.ttl', mimeType: 'text/turtle', buffer: Buffer.from(ttl) });
  await expect(page.getByRole('status').filter({ hasText: 'Imported 1 vehicle' })).toBeVisible();
  const back = await page.evaluate(() => JSON.parse(localStorage.getItem('rr.vehicles') ?? '[]'));
  expect(back).toEqual([{ ...vehicle, values: { ...vehicle.values, quiet: true } }]);
  await expect(page.locator('.vehicle-list li')).toContainText('4 of 4 rules can be checked');
});
