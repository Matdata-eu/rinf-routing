import { expect, isPlanner, META, mockPlanner, test } from './fixtures';
import type { Meta } from '../src/api/types';

const ERA = 'http://data.europa.eu/949/';
const ESS = `${ERA}concepts/energy-supply-systems/`;
const meta: Meta = {
  ...META,
  rules: [
    { iri: 'r:axle', key: 'axleLoad', label: 'Axle load', category: 'technical', derogable: true,
      vehicle: [{ key: 'axleLoad', path: `${ERA}staticAxleLoadNormalPayload`, label: 'Axle load', datatype: 'decimal', unit: 't', era_factor: 0.001, multiple: false, group: 'Load' }] },
    { iri: 'r:ess', key: 'energySupplySystem', label: 'Power supply', category: 'technical', derogable: false,
      vehicle: [{ key: 'energySupplySystem', path: `${ERA}energySupplySystem`, label: 'Power supply', datatype: 'concept', multiple: true, group: 'Energy',
        values: [{ iri: `${ESS}AC15`, label: 'AC 15 kV 16.7 Hz' }, { iri: `${ESS}AC25`, label: 'AC 25 kV 50 Hz' }] }] },
    { iri: 'r:current', key: 'maxTrainCurrent', label: 'Maximum train current', category: 'technical', derogable: false,
      vehicle: [{ key: 'maxTrainCurrent', path: `${ERA}maxTrainCurrent`, label: 'Maximum current', datatype: 'integer', unit: 'A', multiple: false, group: 'Energy' }] },
    { iri: 'r:quiet', key: 'quiet', label: 'Quiet', category: 'operational', derogable: false,
      vehicle: [{ key: 'quiet', path: 'http://w3id.org/rinf-routing/ns#quiet', label: 'Quiet vehicle', datatype: 'boolean', multiple: false, group: 'Equipment' }] },
  ],
} as Meta;

// One type, two configurations. The axle load is the type's; each configuration has its own
// power supply and its own maximum current, and a parameter set for the gauge alone applies to both.
const TTL = `PREFIX era: <${ERA}>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
<${ERA}vehicleTypes/12-091-0001-4-001> a era:VehicleType ;
  rdfs:label "Example electric locomotive" ;
  era:staticAxleLoadNormalPayload 21500 ;
  era:energySupplySystem <${ESS}AC15>, <${ESS}AC25> ;
  era:configDependentParameter [ era:hasVehicleTypeConfiguration [ rdfs:label "1435mm" ] ; era:wheelDiameter 1250 ] ,
    [ era:hasVehicleTypeConfiguration [ rdfs:label "1435mm / AC 15kV-16.7Hz" ; era:forEnergySupplySystem <${ESS}AC15> ] ; era:maxTrainCurrent 900 ] ,
    [ era:hasVehicleTypeConfiguration [ rdfs:label "1435mm / AC 25kV-50Hz" ; era:forEnergySupplySystem <${ESS}AC25> ] ; era:maxTrainCurrent 400 ] .
`;
const TYPE = {
  typeId: '12-091-0001-4-001',
  summary: { name: 'Example electric locomotive', configurations: ['1435mm / AC 15kV-16.7Hz', '1435mm / AC 25kV-50Hz'] },
  ttl: TTL, fetchedAt: '2026-12-01T10:00:00Z', source: 'eratv', url: 'https://eratv.era.europa.eu/Eratv/Home/View/12-091-0001-4-001',
};

test('adding from ERATV fills each configuration’s values, marked ERATV until changed', async ({ page }) => {
  await mockPlanner(page, meta);
  await page.route((u) => isPlanner(u) && u.pathname.startsWith('/api/eratv'), (r) => {
    const p = new URL(r.request().url()).pathname;
    if (p === '/api/eratv') return r.fulfill({ json: { lookup: true, stored: 1, ready: true, source: 'eratv' } });
    if (p === '/api/eratv/types') return r.fulfill({ json: [{ typeId: TYPE.typeId, name: TYPE.summary.name }] });
    if (p.endsWith('/fetch')) return r.fulfill({ json: { id: null, typeId: TYPE.typeId, status: 'done' } });
    if (p === `/api/eratv/types/${TYPE.typeId}`) return r.fulfill({ json: TYPE });
    return r.fulfill({ status: 404, json: {} });
  });
  await page.goto('/#screen=trains');
  await page.getByRole('list', { name: 'Types loaded before' }).getByRole('button', { name: /Example electric locomotive/ }).click();
  await page.getByRole('article', { name: `ERATV type ${TYPE.typeId}` }).getByRole('button', { name: 'Add 2 vehicles' }).click();
  await expect(page.getByRole('status').filter({ hasText: 'Added 2 vehicles.' })).toContainText('6 values filled in from ERATV: check them, and complete the rest.');

  const saved = await page.evaluate(() => JSON.parse(localStorage.getItem('rr.vehicles') ?? '[]'));
  expect(saved.map((v: { values: unknown }) => v.values)).toEqual([
    { axleLoad: 21.5, energySupplySystem: [`${ESS}AC15`], maxTrainCurrent: 900 },
    { axleLoad: 21.5, energySupplySystem: [`${ESS}AC25`], maxTrainCurrent: 400 },
  ]);
  expect(saved[0].fromEratv).toEqual(['axleLoad', 'energySupplySystem', 'maxTrainCurrent']);
  await expect(page.locator('.vehicle-list li').first()).toContainText('3 of 4 rules can be checked');

  // In the editor: ERATV's values are marked, and lose the mark once the user changes them.
  await page.getByRole('button', { name: 'Edit Example electric locomotive · 1435mm / AC 15kV-16.7Hz' }).click();
  const axle = page.locator('details.vcard[data-key="axleLoad"]');
  await expect(axle.locator('.eratv-tag')).toHaveText('ERATV');
  await expect(page.locator('details.vcard[data-key="quiet"] .eratv-tag')).toHaveCount(0);
  await axle.locator('summary').first().click();
  await axle.getByLabel('Axle load').fill('22');
  await axle.getByLabel('Axle load').press('Enter');
  await expect(axle.locator('.eratv-tag')).toHaveCount(0);
  await expect(axle.locator('.vcard-state')).toHaveText('22 t');
  const after = await page.evaluate(() => JSON.parse(localStorage.getItem('rr.vehicles') ?? '[]'));
  expect(after[0].fromEratv).toEqual(['energySupplySystem', 'maxTrainCurrent']);

  // In a train, only what the planner takes goes along (its Vehicle forbids other fields).
  const combine: unknown[] = [];
  await page.route((u) => isPlanner(u) && u.pathname === '/api/trains/combine', (r) => { combine.push(r.request().postDataJSON()); return r.fulfill({ json: { train: 't', values: [] } }); });
  await page.getByRole('button', { name: 'Done' }).click();
  await page.getByRole('button', { name: 'New train' }).click();
  await page.getByLabel('Add a vehicle').selectOption({ label: 'Example electric locomotive · 1435mm / AC 15kV-16.7Hz' });
  await expect.poll(() => combine.length).toBeGreaterThan(0);
  const v = (combine.at(-1) as { vehicles: Record<string, unknown>[] }).vehicles[0];
  expect(Object.keys(v).sort()).toEqual(['eratv', 'id', 'label', 'values']);
});

test('ERA units: Turtle export writes the ERA unit (kg) and import reads it back in t', async ({ page }) => {
  await page.goto('/');
  const out = await page.evaluate(async (mod) => {
    const { toTurtle, parseFile } = await import(mod);
    const params = [{ key: 'axleLoad', path: 'http://data.europa.eu/949/staticAxleLoadNormalPayload', datatype: 'decimal', multiple: false, era_factor: 0.001 }];
    const { text } = toTurtle([{ id: 'v1', label: 'Wagon', values: { axleLoad: 22.5 } }], params);
    return { text, back: parseFile(text, params).vehicles[0].values };
  }, '/src/state/transfer.ts');
  expect(out.text).toContain('era:staticAxleLoadNormalPayload "22500"^^xsd:decimal');
  expect(out.back).toEqual({ axleLoad: 22.5 });
});

test('the declared stopping distance comes from the braking profiles, the longest of them (#348)', async ({ page }) => {
  await page.goto('/');
  const out = await page.evaluate(async (mod) => {
    const { eratvValues } = await import(mod);
    const ERA = 'http://data.europa.eu/949/';
    const ttl = `PREFIX era: <${ERA}>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
<${ERA}vehicleTypes/x> a era:VehicleType ;
  era:emergencyBrakeProfile [ era:profileStoppingDistance 980 ; era:profileDeceleration 1.1 ] ,
    [ era:profileStoppingDistance 1040 ; era:profileDeceleration 1.0 ] ;
  era:configDependentParameter [ era:hasVehicleTypeConfiguration [ rdfs:label "A" ] ; era:maxSpeed 160 ] ,
    [ era:hasVehicleTypeConfiguration [ rdfs:label "B" ] ; era:emergencyBrakeProfile [ era:profileStoppingDistance 1500 ] ] .`;
    const wagon = `PREFIX era: <${ERA}>
<${ERA}vehicleTypes/y> a era:VehicleType ; era:maxSpeed 100 .`;
    const params = [{ key: 'emergencyStoppingDistance', path: `${ERA}profileStoppingDistance`, datatype: 'decimal', multiple: false }];
    return { a: eratvValues(ttl, params, 'A'), b: eratvValues(ttl, params, 'B'), none: eratvValues(wagon, params, null) };
  }, '/src/state/eratv-values.ts');
  // the longest of the type's profiles; configuration B's own profile counts for B only
  expect(out.a).toEqual({ emergencyStoppingDistance: 1040 });
  expect(out.b).toEqual({ emergencyStoppingDistance: 1500 });
  expect(out.none).toEqual({});
});

test('a nested value follows the param’s combine_by', async ({ page }) => {
  await page.goto('/');
  const out = await page.evaluate(async (mod) => {
    const { eratvValues } = await import(mod);
    const ERA = 'http://data.europa.eu/949/';
    const ttl = `PREFIX era: <${ERA}>
<${ERA}vehicleTypes/x> a era:VehicleType ;
  era:profile [ era:distance 980 ; era:current 300 ; era:fits <${ERA}a>, <${ERA}b> ; era:ok true ] ,
    [ era:distance 1040 ; era:current 500 ; era:fits <${ERA}b> ; era:ok false ] .`;
    const p = (key: string, combine_by: string, datatype = 'decimal', multiple = false) =>
      ({ key, path: `${ERA}${key}`, datatype, multiple, combine_by });
    return {
      all: eratvValues(ttl, [p('distance', 'max'), p('current', 'sum'), p('fits', 'intersection', 'concept', true), p('ok', 'all', 'boolean')], null),
      min: eratvValues(ttl, [p('distance', 'min')], null),
    };
  }, '/src/state/eratv-values.ts');
  // sum says how vehicles add up, not one vehicle's own values: the largest
  expect(out.all).toEqual({ distance: 1040, current: 500, fits: ['http://data.europa.eu/949/b'], ok: false });
  expect(out.min).toEqual({ distance: 980 });
});
