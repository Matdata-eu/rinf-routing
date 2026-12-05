// A plan for another date says what differs from today (#297, planner #294): FX-15's section
// Charlie-Xray opens on 2099-01-01. The answer has the planner's shape for FX-15 (2099-06-01),
// with a changed value and a closed section added by the tests below.
import { readFileSync } from 'node:fs';
import { expect, META, mockPlanner, test } from './fixtures';
import type { Page } from '@playwright/test';
import type { Meta } from '../src/api/types';

const FX15 = JSON.parse(readFileSync(new URL('./data/fx15-journeys.json', import.meta.url), 'utf8'));
const B = 'http://example.org/fixtureland/';
const meta = { ...META, rules: [{ iri: 'http://w3id.org/rinf-routing/rules#maxAxleLoad', key: 'maxAxleLoad', label: 'Axle load', category: 'technical', derogable: true, mitigation: ['other_route'] }] } as unknown as Meta;
const link = '/#env=uat&screen=detail&plan=p-fx15&from=op:BE00ANR&to=op:IT00MIS&trn=Container+train+600+m+(example)';

async function open(page: Page, answer: unknown, date = '2099-06-01') {
  await mockPlanner(page, meta, () => ({ status: 200, json: answer }));
  await page.goto(`${link}${date ? `&date=${date}` : ''}`);
  await expect(page.locator('.detail-head')).toBeVisible();
}

test('a plan for 2099 lists the new section, and Show puts it on the map', async ({ page }) => {
  await open(page, FX15);
  const box = page.getByRole('region', { name: /What differs on .*1 Jun 2099.* from today/ });
  await expect(box).toBeVisible();
  const items = box.getByRole('list', { name: 'Changes along this plan' }).getByRole('listitem');
  await expect(items).toHaveText([/New: sol-C-X.*valid from 1 Jan 2099\..*Show/, /New: track-C-X.*valid from 1 Jan 2099\..*Show/]);
  await expect(items.first().getByRole('link', { name: /sol-C-X/ })).toHaveAttribute('title', `${B}sol-C-X`);
  await items.first().getByRole('button', { name: 'Show' }).click();
  await expect(page.locator('#map')).toHaveAttribute('data-marked', '20-30');
  // No closed sections: no map layer, no list.
  await expect(box.getByRole('list', { name: 'Gone on that date' })).toHaveCount(0);
  await expect(page.locator('#map')).not.toHaveAttribute('data-closed', /.*/);
  // The plan card counts them.
  await page.getByRole('link', { name: /All 1 plans|All plans/ }).first().click();
  await expect(page.getByRole('article', { name: 'Plan 1' })).toContainText('2 changes since today');
});

test('a changed value shows today\'s and the date\'s, and closed sections are listed and drawn', async ({ page }) => {
  const answer = structuredClone(FX15);
  answer.plans[0].changes.push({ kind: 'changed', element: `${B}track-A-B-2099`, today_element: `${B}track-A-B`, leg: 0, segment: 0, key: 'maxAxleLoad', value: '20', today_value: '22.5', result: 'fail', today_result: 'pass', valid_from: '2099-01-01', valid_until: null });
  answer.closed_today = [{ kind: 'closed', element: `${B}sol-A-I`, today_element: null, leg: null, segment: null, key: null, value: null, today_value: null, result: null, today_result: null, valid_from: null, valid_until: '2098-12-31' }];
  await open(page, answer);
  const box = page.getByRole('region', { name: /What differs on/ });
  await expect(box.getByRole('list', { name: 'Changes along this plan' }).getByRole('listitem').nth(2))
    .toHaveText(/axle load changes on track-A-B-2099.*: today 22\.5 \(Passes\), on that date 20 \(Fails\)\./i);
  await expect(box).toContainText("One element of today's shortest route is gone on that date, so no plan can use it.");
  await expect(box.getByRole('list', { name: 'Gone on that date' }).getByRole('listitem')).toHaveText([/sol-A-I.*valid until 31 Dec 2098\./]);
  await expect(page.locator('#map')).toHaveAttribute('data-closed', '1');
  // Leaving the plan takes the closed sections off the map.
  await page.goto(`${link.replace('screen=detail&plan=p-fx15&', 'screen=plan&')}&date=2099-06-01`);
  await expect(page.locator('#map')).not.toHaveAttribute('data-closed', /.*/);
});

test('nothing shows when both lists are empty, as for today', async ({ page }) => {
  const answer = { ...structuredClone(FX15), date: null };
  answer.plans[0].changes = [];
  await open(page, answer, '');
  await expect(page.locator('.summary')).toBeVisible();
  await expect(page.getByRole('region', { name: /What differs/ })).toHaveCount(0);
});
