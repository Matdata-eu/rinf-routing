// Without WebGL the map cannot start; the app still runs, and says why the map is empty (#328).
import { expect, mockPlanner, test } from './fixtures';

test.beforeEach(async ({ page }) => {
  // A browser with WebGL turned off: no WebGL context for any canvas.
  await page.addInitScript(() => {
    const get = HTMLCanvasElement.prototype.getContext;
    HTMLCanvasElement.prototype.getContext = function (this: HTMLCanvasElement, kind: string, ...rest: unknown[]) {
      return /webgl/i.test(kind) ? null : (get as (...a: unknown[]) => unknown).call(this, kind, ...rest);
    } as typeof get;
  });
});

test('without WebGL the panel screens work and the map area says why it is empty', async ({ page }) => {
  const requests = await mockPlanner(page);
  await page.goto('/#env=uat');
  await expect(page.locator('#map .no-map-note')).toHaveText(/No map in this browser\. The map needs WebGL/);
  await expect.poll(() => requests.some((r) => r.url.pathname === '/api/meta')).toBe(true);
  await expect(page.getByRole('button', { name: 'UAT' })).toBeVisible();

  // Plan a journey: the plans are listed in the panel.
  for (const [name, text] of [['From', 'Antwerpen'], ['To', 'Milano']]) {
    await page.getByRole('combobox', { name }).fill(text);
    await expect(page.getByRole('listbox', { name: `${name} suggestions` }).getByRole('option').first()).toBeVisible();
    await page.getByRole('combobox', { name }).press('Enter');
  }
  await page.getByLabel('With', { exact: true }).selectOption('example-container');
  await page.getByRole('button', { name: 'Find routes' }).click();
  await expect(page.getByRole('heading', { name: '4 plans found' })).toBeVisible();
  await page.getByRole('link', { name: 'Why C? Findings and data of plan 2' }).click();
  await expect(page.getByRole('tab', { name: /Findings/ })).toBeVisible();

  // Trains and Help, which never needed the map.
  await page.goto('/#env=uat&screen=trains');
  await expect(page.getByRole('combobox', { name: 'Open a train' })).toBeVisible();
  await page.goto('/#env=uat&screen=help');
  await expect(page.locator('#screen-title')).toBeVisible();

  // The network view draws on the map: it says so instead of asking the planner.
  await page.goto('/#env=uat&screen=network');
  await expect(page.getByText('The network view draws on the map, which needs WebGL.')).toBeVisible();
  expect(requests.some((r) => r.url.pathname === '/api/network/levels')).toBe(false);
});
