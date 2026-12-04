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
