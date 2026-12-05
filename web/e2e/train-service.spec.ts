// Passenger or freight for the whole train (#320, rule service from PR 319).
import { expect, isPlanner, mockPlanner, test } from './fixtures';
import type { Page } from '@playwright/test';

const FREIGHT = 'http://w3id.org/rinf-routing/ns#FreightService';
const PASSENGER = 'http://w3id.org/rinf-routing/ns#PassengerService';

async function open(page: Page, stored: unknown[] = []) {
  await mockPlanner(page);
  const bodies: { values?: Record<string, unknown> }[] = [];
  await page.route((u) => isPlanner(u) && u.pathname === '/api/trains/combine', (r) => {
    const t = r.request().postDataJSON();
    bodies.push(t);
    return r.fulfill({ json: { train: t.id, values: [{ key: 'service', value: t.values?.service ? [t.values.service] : null, set_by: [] }] } });
  });
  await page.route((u) => isPlanner(u) && u.pathname === '/api/eratv', (r) => r.fulfill({ json: { lookup: true, stored: 0, ready: true, source: 'eratv' } }));
  if (stored.length) await page.addInitScript((t) => localStorage.setItem('rr.trains', JSON.stringify(t)), stored);
  await page.goto('/#screen=trains');
  return bodies;
}
const saved = (page: Page) => page.evaluate(() => JSON.parse(localStorage.getItem('rr.trains') ?? '[]'));

test('a train with load groups starts as freight, said so, and the choice is saved and sent', async ({ page }) => {
  const bodies = await open(page);
  await page.getByRole('combobox', { name: 'Open a train' }).selectOption({ label: 'Container train 600 m (example)' });
  const service = page.getByRole('combobox', { name: 'Service' });
  await expect(service).toHaveValue(FREIGHT);
  await expect(service).toHaveAccessibleDescription('Freight, because the train has load groups. Change it if this is a passenger train.');
  await expect.poll(() => bodies.at(-1)?.values?.service).toBe(FREIGHT);
  await page.getByRole('button', { name: 'Save train' }).click();
  expect((await saved(page))[0].values).toEqual({ service: FREIGHT });

  // Picking another service is the user's, and stays.
  await service.selectOption(PASSENGER);
  await expect(service).toHaveAccessibleDescription(/Rules for one service only do not concern the other/);
  await page.getByRole('button', { name: 'Save train' }).click();
  expect((await saved(page))[0].values).toEqual({ service: PASSENGER });
  await service.selectOption('');
  await page.getByRole('button', { name: 'Save train' }).click();
  expect((await saved(page))[0].values ?? {}).toEqual({});
  await expect(service).toHaveValue('');
});

test('a passenger EMU is not guessed, and a stored train without a service is guessed but kept until saved', async ({ page }) => {
  const old = { id: 's1', label: 'Old freight', vehicles: [{ id: 'v1', label: 'Loco', values: {} }, { id: 'v2', label: 'Wagon', values: {} }], groups: [{ vehicle: 'v1', count: 1, kind: 'traction', roles: ['leading_cab'] }, { vehicle: 'v2', count: 10, kind: 'load' }] };
  await open(page, [old]);
  await page.getByRole('combobox', { name: 'Open a train' }).selectOption({ label: 'Passenger EMU, 6 cars (example)' });
  await expect(page.getByRole('combobox', { name: 'Service' })).toHaveValue('');
  // The stored train shows freight as a guess; until it is saved, it is kept as it was.
  await page.getByRole('combobox', { name: 'Open a train' }).selectOption({ label: 'Old freight' });
  await expect(page.getByRole('combobox', { name: 'Service' })).toHaveValue(FREIGHT);
  expect((await saved(page))[0].values).toBeUndefined();
});

test('a freight train over the length limit is told to ask for a special permission', async ({ page }) => {
  const answer = JSON.parse(JSON.stringify((await import('../src/api/fixtures/journey-antwerpen-milano.json', { with: { type: 'json' } })).default));
  const f = answer.plans[1].legs[0].segments[4].findings[0];
  Object.assign(f, { key: 'trainLength', mitigation: ['special_permission', 'other_route'], message: 'The track allows freight trains up to 550 m without special permission and the train is 600 m.' });
  await mockPlanner(page, undefined, () => ({ status: 200, json: answer }));
  await page.goto('/#env=uat&screen=detail&plan=simplon&from=op:BE00ANR&to=op:IT00MIS&trn=Container+train+600+m+(example)');
  await expect(page.getByRole('list', { name: 'What you can do' }).first()).toContainText('Ask SBB Infrastructure for a special permission.');
});
