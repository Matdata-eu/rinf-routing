import { expect, mockPlanner, test } from './fixtures';

test('phone: navigation, switch and map all reachable at 390 px', async ({ page }, info) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await mockPlanner(page);
  await page.goto('/');
  await expect(page.getByRole('group', { name: 'RINF environment' }).getByRole('button')).toHaveCount(2);
  await expect(page.getByRole('link', { name: 'Drivers' })).toBeVisible();
  await expect(page.locator('.maplibregl-canvas')).toBeVisible();
  await page.screenshot({ path: info.outputPath('shell-390.png') });
});

test('phone: Plans screen with example plans at 390 px', async ({ page }, info) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await mockPlanner(page);
  await page.goto('/#env=uat');
  await page.getByRole('list', { name: 'Example journeys' }).getByRole('button', { name: /Antwerpen-Noord/ }).click();
  await page.getByRole('button', { name: 'Find routes' }).click();
  await expect(page.getByRole('article')).toHaveCount(4);
  await page.screenshot({ path: info.outputPath('plans-390.png') });
});
