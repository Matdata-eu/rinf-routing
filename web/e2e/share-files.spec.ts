import { expect, isPlanner, META, mockPlanner, test } from './fixtures';
import type { Page } from '@playwright/test';
import fs from 'node:fs';
import type { Meta } from '../src/api/types';

const ESS = 'http://data.europa.eu/949/concepts/energy-supply-systems/AC25';
const COMBINED = [
  { key: 'wheelSetGauge', value: [1435], set_by: ['loco', 'wagon'] },
  { key: 'energySupplySystem', value: [ESS], set_by: ['loco'] },
  { key: 'trainLength', value: 610.6, set_by: ['loco', 'wagon'] },
  { key: 'hasEtcs', value: true, set_by: ['loco'] },
  { key: 'leadingCab', value: 'loco', set_by: ['loco'] }, // names a vehicle: not in the link
  { key: 'trainProtection', value: null, set_by: [] }, // not checked: not in the link
];

async function withCombine(page: Page, meta: Meta = META) {
  const requests = await mockPlanner(page, meta);
  await page.route((u) => isPlanner(u) && u.pathname === '/api/trains/combine', (r) => r.fulfill({ json: { train: 'example-container', values: COMBINED } }));
  return requests;
}

test('a journey goes into the link, and the link opens it in another browser with the whole train', async ({ page, browser }) => {
  await withCombine(page);
  await page.goto('/');
  await page.getByRole('button', { name: /^Antwerpen-Noord to Milano Smistamento/ }).click();
  await page.locator('#opt-accept_exceptional_transport').check();
  await page.getByRole('button', { name: 'Find routes' }).click();
  await expect(page).toHaveURL(/screen=plans/);
  const url = new URL(page.url());
  const hash = url.hash;
  expect(hash).toContain('from=op:BE00ANR');
  expect(hash).toContain('to=op:IT00MIS');
  expect(hash).toContain('acc=B,C,D');
  expect(hash).toContain('trn=Container+train+600+m+(example)');
  expect(hash).toMatch(/&train=A[Q-f][A-Za-z0-9_-]+$/); // version byte 1, then deflate, base64url
  expect(hash).not.toMatch(/driver|loco|wagon/); // nothing readable, no vehicle ids

  // Someone else opens it: nothing saved, the journey is asked with the same train.
  const other = await browser.newPage();
  const asked = await withCombine(other);
  await other.goto(url.pathname + hash);
  await expect(other.getByText('Antwerpen-Noord · BE · BE00ANR to Milano Smistamento · IT · IT00MIS, Container train 600 m (example)')).toBeVisible();
  const journey = asked.find((r) => r.url.pathname === '/api/journeys')!.body as Record<string, any>;
  expect(journey.origin).toEqual({ iri: 'http://data.europa.eu/949/functionalInfrastructure/operationalPoints/BE00ANR' });
  expect(journey.options).toEqual({ accept_missing_data: true, accept_operational: true, accept_exceptional_transport: true });
  const ex = JSON.parse(fs.readFileSync(new URL('../src/api/fixtures/example-trains.json', import.meta.url), 'utf8'))[0] as { label: string; vehicles: { id: string }[]; groups: { vehicle: string }[] };
  expect(journey.trains[0]).toEqual({
    id: 'shared-train', label: ex.label,
    vehicles: ex.vehicles.map((v, i) => ({ ...v, id: `v${i + 1}` })),
    groups: [{ ...ex.groups[0], vehicle: 'v1' }, { ...ex.groups[1], vehicle: 'v2' }],
  });

  // The Plan screen shows the shared train, and keeps it on request.
  await other.getByRole('link', { name: 'Change' }).click();
  await expect(other.getByLabel('From', { exact: true })).toHaveValue(/Antwerpen-Noord/);
  await expect(other.locator('#train')).toHaveValue('shared-train');
  await expect(other.locator('#train option:checked')).toHaveText('Shared: Container train 600 m (example) (not saved)');
  await other.getByRole('button', { name: 'Save it to my trains' }).click();
  await expect(other.locator('#train option:checked')).toHaveText('Container train 600 m (example)');
  const kept = await other.evaluate(() => JSON.parse(localStorage.getItem('rr.trains') ?? '[]'));
  expect(kept).toHaveLength(1);
  expect(kept[0].groups).toHaveLength(2);
  await other.close();
});

test('a link without a readable train asks for a train this browser has', async ({ page }) => {
  await mockPlanner(page);
  await page.goto('/#screen=plans&from=op:BE00ANR&to=4.35/50.85&trn=Not+here');
  await expect(page.getByText('This link names the train “Not here”, which this browser does not have')).toBeVisible();
  await page.goto('/#screen=plans&from=op:BE00ANR&to=4.35/50.85&trn=Not+here&train=AQtampered');
  await expect(page.getByText('This link names the train “Not here”, which this browser does not have')).toBeVisible();
  // A map position and a train by name both come back.
  await page.goto('/#screen=plans&from=op:BE00ANR&to=4.35/50.85&trn=Passenger+EMU,+6+cars+(example)');
  await expect(page.getByText(/to Map point 50\.8500 \/ 4\.3500, Passenger EMU/)).toBeVisible();
});

test('places, lists and trains survive the link encoding', async ({ page }) => {
  await mockPlanner(page);
  await page.goto('/');
  const back = await page.evaluate(async ([codec, link]) => {
    const c = await import(codec);
    const t = await import(link);
    const train = {
      id: 'mine', label: 'Mine',
      vehicles: [{ id: 'a', label: 'Loco, "big"; 100%', eratv: '12-345-6789-0-001', values: { g: [1435], s: 'x,y', b: true } }, { id: 'b', label: 'Wagon', values: {} }],
      groups: [{ vehicle: 'a', count: 2, kind: 'traction', roles: ['leading_cab', 'pantograph_raised'] }, { vehicle: 'b', count: 30, kind: 'load' }],
      values: { maxSpeed: 100 },
    };
    const packed = await t.encodeTrain(train);
    return {
      items: c.splitItems(c.joinItems(['x,y', 'semi;colon', '100%'])),
      place: c.parsePlace(c.placeItem({ lon: 4.123456, lat: 50.5 })),
      train: await t.decodeTrain(packed, 'Mine', 'shared-train'),
      wrongVersion: await t.decodeTrain(`Ag${packed.slice(2)}`, 'Mine', 'x'), // version byte 2
    };
  }, ['/src/state/link-codec.ts', '/src/state/train-link.ts']);
  expect(back.items).toEqual(['x,y', 'semi;colon', '100%']);
  expect(back.place).toEqual({ lon: 4.12346, lat: 50.5 });
  expect(back.train).toEqual({
    id: 'shared-train', label: 'Mine',
    vehicles: [{ id: 'v1', label: 'Loco, "big"; 100%', eratv: '12-345-6789-0-001', values: { g: [1435], s: 'x,y', b: true } }, { id: 'v2', label: 'Wagon', values: {} }],
    groups: [{ vehicle: 'v1', count: 2, kind: 'traction', roles: ['leading_cab', 'pantograph_raised'] }, { vehicle: 'v2', count: 30, kind: 'load' }],
    values: { maxSpeed: 100 },
  });
  expect(back.wrongVersion).toBeNull();
});

const PARAM_META: Meta = {
  ...META,
  rules: [
    { iri: 'http://w3id.org/rinf-routing/rules#gauge', key: 'wheelSetGauge', label: 'Track gauge', category: 'technical', derogable: false,
      vehicle: [{ key: 'wheelSetGauge', path: 'http://data.europa.eu/949/wheelSetGauge', label: 'Wheelset gauge', datatype: 'integer', multiple: false, group: 'Gauge' }] },
    { iri: 'http://w3id.org/rinf-routing/rules#ess', key: 'energySupplySystem', label: 'Energy supply', category: 'technical', derogable: false,
      vehicle: [{ key: 'energySupplySystem', path: 'http://data.europa.eu/949/energySupplySystem', label: 'Energy supply system', datatype: 'concept', multiple: true, group: 'Energy' }] },
    { iri: 'http://w3id.org/rinf-routing/rules#len', key: 'length', label: 'Length', category: 'operational', derogable: false,
      vehicle: [{ key: 'length', path: 'http://data.europa.eu/949/lengthOfVehicle', label: 'Length', datatype: 'decimal', unit: 'm', multiple: false, group: 'Gauge' }] },
  ],
} as unknown as Meta; // RuleInfo.vehicle comes with #90

const VEHICLES = [
  { id: 'v1', label: 'Loco "Vectron", 4 axles', note: 'From a test', values: { wheelSetGauge: 1435, energySupplySystem: [ESS, 'http://data.europa.eu/949/concepts/energy-supply-systems/DC3'], length: 18.98, maxSpeed: 160 } },
  { id: 'v2', label: 'Wagon', values: { wheelSetGauge: 1435, length: 19.7 } },
];
const TRAINS = [{ id: 't1', label: 'Loco and 2 wagons', vehicles: [VEHICLES[0], VEHICLES[1]].map(({ note: _, ...v }) => v), groups: [{ vehicle: 'v1', count: 1, kind: 'traction', roles: ['leading_cab'] }, { vehicle: 'v2', count: 2, kind: 'load' }] }];

async function openTrains(page: Page, store = true) {
  await page.goto('/#screen=trains');
  if (store) {
    await page.evaluate(([v, t]) => { localStorage.setItem('rr.vehicles', v); localStorage.setItem('rr.trains', t); }, [JSON.stringify(VEHICLES), JSON.stringify(TRAINS)]);
    await page.reload();
  }
  await expect(page.getByRole('heading', { name: 'Files' })).toBeVisible();
}

const stored = (page: Page) => page.evaluate(() => ({ v: JSON.parse(localStorage.getItem('rr.vehicles') ?? '[]'), t: JSON.parse(localStorage.getItem('rr.trains') ?? '[]') }));
const clear = (page: Page) => page.evaluate(() => { localStorage.removeItem('rr.vehicles'); localStorage.removeItem('rr.trains'); });

test('trains and vehicles round-trip through a JSON file', async ({ page }) => {
  await withCombine(page);
  await openTrains(page);
  const dl = page.waitForEvent('download');
  await page.getByRole('button', { name: 'Export as JSON' }).click();
  const file = await dl;
  expect(file.suggestedFilename()).toMatch(/^rinf-routing-trains-\d{4}-\d{2}-\d{2}\.json$/);
  const path = await file.path();
  await expect(page.getByRole('status').filter({ hasText: 'Exported 1 train and 2 vehicles.' })).toBeVisible();

  await clear(page);
  await page.reload();
  await page.getByLabel('Import a file').setInputFiles(path);
  await expect(page.getByRole('status').filter({ hasText: 'Imported 1 train and 2 vehicles' })).toBeVisible();
  expect(await stored(page)).toEqual({ v: VEHICLES, t: TRAINS });
  await expect(page.getByRole('heading', { name: 'Your vehicles (2)' })).toBeVisible();
  await expect(page.getByRole('combobox', { name: 'Open a train' }).locator('option', { hasText: 'Loco and 2 wagons' })).toHaveCount(1);

  // The same file again adds nothing.
  await page.getByLabel('Import a file').setInputFiles(path);
  await expect(page.getByRole('status').filter({ hasText: 'Nothing new' })).toContainText('3 entries you already had were left as is.');
  expect((await stored(page)).v).toHaveLength(2);
});

test('vehicles round-trip through Turtle as era:VehicleType', async ({ page }) => {
  await withCombine(page, PARAM_META);
  await openTrains(page);
  const dl = page.waitForEvent('download');
  await page.getByRole('button', { name: 'Export vehicles as Turtle' }).click();
  const file = await dl;
  expect(file.suggestedFilename()).toMatch(/\.ttl$/);
  await expect(page.getByRole('status')).toContainText('Left out, no ERA property known: maxSpeed.');
  const ttl = fs.readFileSync(await file.path(), 'utf8');
  expect(ttl).toContain('<urn:rinf-routing:vehicle:v1>\n    a era:VehicleType ;\n    rdfs:label "Loco \\"Vectron\\", 4 axles" ;');
  expect(ttl).toContain('era:wheelSetGauge "1435"^^xsd:integer');
  expect(ttl).toContain('era:energySupplySystem <http://data.europa.eu/949/concepts/energy-supply-systems/AC25>, <http://data.europa.eu/949/concepts/energy-supply-systems/DC3>');

  await clear(page);
  await page.reload();
  await page.getByLabel('Import a file').setInputFiles({ name: 'vehicles.ttl', mimeType: 'text/turtle', buffer: Buffer.from(ttl) });
  await expect(page.getByRole('status').filter({ hasText: 'Imported 2 vehicles' })).toBeVisible();
  const { maxSpeed: _, ...noSpeed } = VEHICLES[0].values;
  expect((await stored(page)).v).toEqual([{ ...VEHICLES[0], values: noSpeed }, VEHICLES[1]]);
});

test('import reads RINF Atlas vehicles, ERA Turtle with nested values, and says what is wrong', async ({ page }) => {
  await withCombine(page, PARAM_META);
  await openTrains(page, false);
  const input = page.getByLabel('Import a file');
  await input.setInputFiles({ name: 'atlas.json', mimeType: 'application/json', buffer: Buffer.from(JSON.stringify({
    format: 'rinf-atlas-vehicle-profiles', version: 2, profiles: [{ id: 'p1', name: 'Atlas EMU', values: { wheelSetGauge: 1435 } }], trains: [{ id: 'x' }],
  })) });
  await expect(page.getByRole('status')).toContainText('Imported 1 vehicle from “atlas.json”. Not imported: 1 RINF Atlas train');

  await input.setInputFiles({ name: 'era.ttl', mimeType: 'text/turtle', buffer: Buffer.from(`PREFIX era: <http://data.europa.eu/949/>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
<http://data.europa.eu/949/vehicleTypes/X1> a era:VehicleType ; rdfs:label "ERA type" ;
  era:configDependentParameter [ era:wheelSetGauge 1435 ; era:energySupplySystem <${ESS}> ] .`) });
  await expect(page.getByRole('status')).toContainText('Imported 1 vehicle');
  const v = (await stored(page)).v.find((x: { label: string }) => x.label === 'ERA type');
  expect(v.values).toEqual({ wheelSetGauge: 1435, energySupplySystem: [ESS] });

  await input.setInputFiles({ name: 'broken.json', mimeType: 'application/json', buffer: Buffer.from('{"vehicles": [') });
  await expect(page.getByRole('alert').filter({ hasText: 'broken.json' })).toHaveText('“broken.json” could not be imported: it is not valid JSON.');
  await input.setInputFiles({ name: 'empty.ttl', mimeType: 'text/turtle', buffer: Buffer.from('PREFIX era: <http://data.europa.eu/949/>\n') });
  await expect(page.getByRole('alert').filter({ hasText: 'empty.ttl' })).toContainText('no era:VehicleType found');
});
