// A value that is only an estimate without another one (#330, rr:estimateWithout from PR 326):
// the vehicle editor says so from the /api/meta fields, not from the rule's key.
import { expect, META, mockPlanner, test } from './fixtures';
import type { Meta } from '../src/api/types';

const NOTE = 'Without the mass per metre this is an estimate: the line category check uses the axle load only.';
const meta = {
  ...META,
  rules: [
    { iri: 'http://w3id.org/rinf-routing/rules#axleLoad', key: 'axleLoad', label: 'Axle load', category: 'technical', derogable: true,
      estimate_without: 'massPerMetre', estimate_note: NOTE,
      vehicle: [{ key: 'axleLoad', path: 'http://data.europa.eu/949/staticAxleLoadNormalPayload', label: 'Axle load', datatype: 'decimal', unit: 't', multiple: false, group: 'Load' }] },
    { iri: 'http://w3id.org/rinf-routing/rules#massPerMetre', key: 'massPerMetre', label: 'Mass per metre', category: 'technical', derogable: true,
      vehicle: [{ key: 'massPerMetre', path: 'http://w3id.org/rinf-routing/ns#massPerMetre', label: 'Mass per metre', datatype: 'decimal', unit: 't/m', multiple: false, group: 'Load' }] },
  ],
} as unknown as Meta;

test('an axle load without mass per metre is marked an estimate until that value is entered', async ({ page }) => {
  await mockPlanner(page, meta);
  await page.goto('/#screen=trains');
  await page.getByRole('button', { name: 'New vehicle' }).click();
  await page.getByLabel('Name', { exact: true }).fill('Wagon');
  await page.getByLabel('Name', { exact: true }).press('Tab');
  const axle = page.locator('details.vcard[data-key="axleLoad"]');
  await axle.locator('summary').first().click();
  // Empty: nothing to warn about.
  await expect(axle.locator('.estimate-note')).toHaveCount(0);
  await axle.getByLabel('Axle load').fill('22.5');
  await axle.getByLabel('Axle load').press('Enter');
  await expect(axle.locator('.estimate-note')).toHaveText(`Estimate: ${NOTE}`);
  await expect(axle.locator('summary .estimate-tag')).toHaveText('Estimate');
  await expect(axle.getByLabel('Axle load')).toHaveAccessibleDescription(new RegExp(`Estimate: ${NOTE.slice(0, 20)}`));

  const mass = page.locator('details.vcard[data-key="massPerMetre"]');
  await mass.locator('summary').first().click();
  await mass.getByLabel('Mass per metre').fill('6.4');
  await mass.getByLabel('Mass per metre').press('Enter');
  await expect(axle.locator('.estimate-note')).toHaveCount(0);
  await expect(axle.locator('.estimate-tag')).toHaveCount(0);
  // The other rule has no estimate fields: never a note there.
  await expect(mass.locator('.estimate-note')).toHaveCount(0);
});
