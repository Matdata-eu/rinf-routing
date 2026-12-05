import { expect, mockPlanner, test } from './fixtures';
import type { Page } from '@playwright/test';

/** A staged journey from a link: main train plus the EMU as alternative, traction change allowed.
 *  The planner answers 501, so the staged example plans stand in. */
async function openStaged(page: Page) {
  await mockPlanner(page);
  await page.goto('/#env=uat&screen=plans&from=op:BE00ANR&to=op:IT00MIS&trn=Container+train+600+m+(example)&alt=Passenger+EMU%252C+6+cars+(example)&hnd=tc');
  await expect(page.getByRole('heading', { name: '3 plans found' })).toBeVisible();
}

test('a staged plan shows its legs and handover in the plan card and on the map', async ({ page }) => {
  await openStaged(page);
  const card = page.getByRole('article', { name: 'Plan 1' });
  const legs = card.getByRole('list', { name: 'Legs of plan 1' });
  await expect(legs.getByRole('listitem')).toHaveText([
    /Leg 1: Container train 600 m \(example\) · 280 km · about 4 h 00/,
    /Traction change at Bettembourg \(Bettembourg marshalling yard\): Passenger EMU, 6 cars \(example\) takes over/,
    /Leg 2: Passenger EMU, 6 cars \(example\) · 653 km/,
  ]);
  await expect(card).toContainText('1 handover');
  // Plans that do not change trains have no timeline.
  await expect(page.getByRole('article', { name: 'Plan 2' }).getByRole('list', { name: /Legs of/ })).toHaveCount(0);
  await expect(page.locator('#map')).toHaveAttribute('data-handovers', '1');
});

test('an ordinary journey still gets the ordinary example plans', async ({ page }) => {
  await mockPlanner(page);
  await page.goto('/#env=uat&screen=plans&from=op:BE00ANR&to=op:IT00MIS&trn=Container+train+600+m+(example)');
  await expect(page.getByRole('heading', { name: '4 plans found' })).toBeVisible();
  await expect(page.getByRole('list', { name: /Legs of/ })).toHaveCount(0);
});
