import { expect, mockPlanner, test } from './fixtures';
import type { Page } from '@playwright/test';

/** Antwerpen to Milano (example plans), plan 2 (Simplon): seven segments, C between Brig and Domodossola. */
async function openDetail(page: Page) {
  await mockPlanner(page);
  await page.goto('/#env=uat');
  await page.getByRole('combobox', { name: 'From' }).fill('Antwerpen');
  await page.getByRole('combobox', { name: 'From' }).press('Enter');
  await page.getByRole('combobox', { name: 'To' }).fill('Milano');
  await page.getByRole('combobox', { name: 'To' }).press('Enter');
  await page.getByLabel('With', { exact: true }).selectOption('example-container');
  await page.getByRole('button', { name: 'Find routes' }).click();
  await page.getByRole('link', { name: 'Why C? Findings and data of plan 2' }).click();
}

test('strip along the route: segments by level and distance, keyboard and pointer show findings and mark the map', async ({ page }) => {
  await openDetail(page);
  const strip = page.getByRole('region', { name: 'Along the route' });
  const segs = strip.getByRole('group', { name: '7 segments, start to end' }).getByRole('button');
  await expect(segs).toHaveCount(7);
  await expect(segs.nth(4)).toHaveAccessibleName('Brig – Domodossola, km 907 to 945: C, Operational, 1 finding');
  await expect(segs.nth(4)).toHaveAttribute('aria-current', 'true');
  await expect(segs.nth(4)).toHaveAttribute('tabindex', '0');
  await expect(segs.nth(0)).toHaveAttribute('tabindex', '-1');
  // Scaled by distance: Antwerpen – Liège is 125.4 of 1,090.5 km.
  const w = await segs.nth(0).evaluate((el) => el.style.width);
  expect(parseFloat(w)).toBeCloseTo((125.4 / 1090.5) * 100, 2);
  await expect(strip.locator('.strip-countries span')).toHaveText(['BE', 'DE', 'CH', 'IT']);
  await expect(strip.locator('.tick-label').first()).toHaveText('Antwerpen');

  // The worst segment opens: its finding, what changes there, and what would help (from the report).
  const info = strip.locator('.strip-info');
  await expect(info).toContainText('Brig – Domodossola');
  await expect(info).toContainText('The maximum train length is 550 m and the train is 600 m.');
  await expect(info).toContainText('Changes here: Max train length from here.');
  await expect(info).toContainText('What would help here: Plan the train differently: shorter, slower or with another stop. Find a route that avoids this segment.');

  // Keyboard: one tab stop, arrows move, the map marks the segment without zooming; Enter zooms.
  await segs.nth(4).focus();
  await page.keyboard.press('ArrowRight');
  await expect(segs.nth(5)).toBeFocused();
  await expect(info).toContainText('Domodossola – Novara');
  await expect(info).toContainText('Changes here: Braking performance from here; Max train length no longer.');
  await expect(page.locator('#map')).toHaveAttribute('data-marked', '944.6-1034');
  await page.keyboard.press('Home');
  await expect(segs.nth(0)).toBeFocused();
  await expect(info).toContainText('Every rule passes here.');
  await page.keyboard.press('End');
  await expect(segs.nth(6)).toBeFocused();
  await expect(segs.nth(6)).toHaveAttribute('tabindex', '0');

  // Pointer.
  await segs.nth(1).hover();
  await expect(info).toContainText('Liège – Aachen');
  await expect(info).toContainText('RINF has no gauging profile for this track.');
  await expect(info).toContainText('Ask Infrabel to publish the value in RINF.');
  await expect(page.locator('#map')).toHaveAttribute('data-marked', '125.4-171.7');

  // Leaving the plan detail removes the strip.
  await page.getByRole('link', { name: /All 4 plans/ }).click();
  await expect(page.getByRole('region', { name: 'Along the route' })).toHaveCount(0);
});

for (const theme of ['light', 'dark'] as const) {
  test(`strip along the route: ${theme} screenshot at 1440 px`, async ({ page }, info) => {
    await page.addInitScript((t) => localStorage.setItem('rr.theme', t), theme);
    await openDetail(page);
    await expect(page.getByRole('region', { name: 'Along the route' })).toBeVisible();
    await page.screenshot({ path: info.outputPath(`route-strip-${theme}.png`) });
  });
}
