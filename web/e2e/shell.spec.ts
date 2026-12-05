import { expect, isPlanner, META, mockPlanner, test, unfold } from './fixtures';

test('shell shows every screen in the navigation and switches between them', async ({ page }) => {
  await mockPlanner(page);
  await page.goto('/');
  const nav = page.getByRole('navigation', { name: 'Screens' });
  await expect(nav.getByRole('link')).toHaveText(['Plan', 'Plans', 'Network', 'Trains', 'Drivers', 'Help', 'About']);
  await expect(nav.getByRole('link', { name: 'Plan', exact: true })).toHaveAttribute('aria-current', 'page');

  await nav.getByRole('link', { name: 'Trains' }).click();
  await expect(page.getByRole('heading', { name: 'Trains', exact: true })).toBeFocused();
  await expect(page).toHaveURL(/screen=trains/);
  await page.goBack();
  await expect(nav.getByRole('link', { name: 'Plan', exact: true })).toHaveAttribute('aria-current', 'page');
});

const envSwitch = (page: import('@playwright/test').Page) => page.getByRole('group', { name: 'RINF environment' });

test('environment switch is filled from /api/meta and labelled with the data version', async ({ page }) => {
  await mockPlanner(page);
  await page.goto('/');
  const sw = envSwitch(page);
  await expect(sw.getByRole('button')).toHaveText(['PROD', 'UAT']);
  await expect(sw.getByRole('button', { name: 'PROD' })).toHaveAttribute('aria-pressed', 'true');
  await expect(sw.getByRole('button', { name: 'PROD' })).toHaveAccessibleDescription('data 2026-11-28');
  await expect(page).toHaveURL(/env=prod/);
  await expect(page.getByRole('status')).toBeHidden();

  await sw.getByRole('button', { name: 'UAT' }).click();
  await expect(page).toHaveURL(/env=uat/);
  await expect(sw.getByRole('button', { name: 'UAT' })).toHaveAttribute('aria-pressed', 'true');
  await expect(page.getByText('data 2026-12-02', { exact: true })).toBeVisible();
  await expect(page.getByRole('status')).toContainText('You are on RINF UAT');
  await expect(page.locator('html')).toHaveAttribute('data-env', 'uat');
});

test('environment in the link is kept, and an unknown one falls back to the first listed', async ({ page }) => {
  await mockPlanner(page);
  await page.goto('/#screen=network&env=uat');
  await expect(envSwitch(page).getByRole('button', { name: 'UAT' })).toHaveAttribute('aria-pressed', 'true');
  await expect(page.getByRole('heading', { name: 'Network' })).toBeVisible();

  await page.goto('/#env=nope');
  await page.reload();
  await expect(envSwitch(page).getByRole('button', { name: 'PROD' })).toHaveAttribute('aria-pressed', 'true');
  await expect(page).toHaveURL(/env=prod/);
});

test('every planner request carries the chosen environment', async ({ page }) => {
  const requests = await mockPlanner(page);
  await page.goto('/#env=uat');
  await expect(envSwitch(page).getByRole('button', { name: 'UAT' })).toHaveAttribute('aria-pressed', 'true');
  const status = await page.evaluate(async (mod) => {
    const { api } = await import(mod);
    await api.meta();
    return api.journeys({ origin: { iri: 'x' }, destination: { iri: 'y' }, trains: [] } as never).catch((e: { status: number }) => e.status);
  }, '/src/api/client.ts');
  expect(status).toBe(501);
  // /api/meta lists the environments and goes without one; every other call carries it.
  const metas = requests.filter((r) => r.url.pathname === '/api/meta');
  expect(metas.every((r) => !r.url.searchParams.has('env'))).toBe(true);
  const post = requests.find((r) => r.method === 'POST')!;
  expect(post.body).toMatchObject({ env: 'uat' });
});

test('planner unreachable: clear message, switch disabled, retry recovers', async ({ page }) => {
  let down = true;
  await mockPlanner(page, 'down');
  await page.goto('/');
  const alert = page.getByRole('alert');
  await expect(alert).toContainText('The planner cannot be reached');
  await expect(page.getByText('Planner not reachable')).toBeVisible();
  await expect(envSwitch(page).getByRole('button')).toHaveCount(0);

  await page.unroute(isPlanner);
  down = false;
  await mockPlanner(page, META);
  await alert.getByRole('button', { name: 'Try again' }).click();
  await expect(alert).toBeHidden();
  await expect(envSwitch(page).getByRole('button')).toHaveCount(2);
  expect(down).toBe(false);
});

test('no environments listed: says what to do', async ({ page }) => {
  await mockPlanner(page, { ...META, environments: [] });
  await page.goto('/');
  await expect(page.getByRole('alert')).toContainText('lists no RINF environments');
});

test('keyboard: skip link, home, screens, then the environment switch', async ({ page }) => {
  await mockPlanner(page);
  await page.goto('/');
  await expect(envSwitch(page).getByRole('button')).toHaveCount(2);
  const order = [
    page.getByRole('link', { name: 'Skip to content' }),
    page.getByRole('link', { name: 'RINF Routing' }),
    ...['Plan', 'Plans', 'Network', 'Trains', 'Drivers', 'Help', 'About'].map((name) => page.getByRole('link', { name, exact: true })),
    envSwitch(page).getByRole('button', { name: 'PROD' }),
    envSwitch(page).getByRole('button', { name: 'UAT' }),
  ];
  for (const el of order) {
    await page.keyboard.press('Tab');
    await expect(el).toBeFocused();
  }
  await page.keyboard.press('Enter');
  await expect(page).toHaveURL(/env=uat/);
});

test('keyboard: the skip link moves focus and keeps the screen and environment', async ({ page }) => {
  const requests = await mockPlanner(page);
  await page.goto('/#screen=network&env=uat');
  await expect(envSwitch(page).getByRole('button', { name: 'UAT' })).toHaveAttribute('aria-pressed', 'true');
  await page.keyboard.press('Tab');
  await expect(page.getByRole('link', { name: 'Skip to content' })).toBeFocused();
  await page.keyboard.press('Enter');
  await expect(page.getByRole('heading', { name: 'Network' })).toBeFocused();
  await expect(page).toHaveURL(/#screen=network&env=uat$/);
  await expect(envSwitch(page).getByRole('button', { name: 'UAT' })).toHaveAttribute('aria-pressed', 'true');
  const status = await page.evaluate(async (mod) => (await import(mod)).api.journeys({ origin: {}, destination: {}, trains: [] } as never).catch((e: { status: number }) => e.status), '/src/api/client.ts');
  expect(status).toBe(501);
  expect(requests.find((r) => r.method === 'POST')!.body).toMatchObject({ env: 'uat' });
});

test('map: RINF network from TripleTrail over OpenStreetMap, OpenRailwayMap as an option', async ({ page }) => {
  await mockPlanner(page);
  await page.goto('/');
  await unfold(page.locator('details.layer-ctrl'));
  const layers = page.getByRole('group', { name: 'Layers' });
  await expect(layers.getByLabel('RINF network')).toBeChecked();
  await expect(layers.getByLabel('OpenStreetMap')).toBeChecked();
  await expect(layers.getByLabel('OpenRailwayMap')).not.toBeChecked();
  await layers.getByLabel('OpenRailwayMap').check();
  await layers.getByLabel('RINF network').uncheck();
  await expect(layers.getByLabel('RINF network')).not.toBeChecked();
  await expect(page.locator('.maplibregl-canvas')).toBeVisible();
});

test('map: RINF network tiles come from TripleTrail for the chosen environment', async ({ page }) => {
  await mockPlanner(page);
  const prod = page.waitForRequest((r) => /\/tt\/prod\/tiles\/all\/\d+\/\d+\/\d+\.mvt\?collection=section-of-line&collection=operational-point$/.test(r.url()));
  await page.goto('/');
  await prod;
  const uat = page.waitForRequest((r) => /\/tt\/uat\/tiles\/all\//.test(r.url()));
  await envSwitch(page).getByRole('button', { name: 'UAT' }).click();
  await uat;
});

test('RINF Atlas look: self-hosted IBM Plex, amber bar under the top bar, Atlas icon', async ({ page }) => {
  const hosts = new Set<string>();
  page.on('request', (r) => hosts.add(new URL(r.url()).host));
  await mockPlanner(page);
  await page.goto('/');
  await expect(envSwitch(page).getByRole('button')).toHaveCount(2);
  expect(await page.evaluate(async () => (await document.fonts.load('600 14px "IBM Plex Sans"')).length)).toBeGreaterThan(0);
  expect([...hosts].filter((x) => /fonts\.(googleapis|gstatic)\.com/.test(x))).toEqual([]);
  await expect(page.getByRole('banner')).toHaveCSS('border-bottom', '2px solid rgb(245, 183, 0)');
  await expect(page.locator('link[rel="icon"][type="image/svg+xml"]')).toHaveAttribute('href', '/favicon.svg');
});

test('screenshot at 1440 px', async ({ page }, info) => {
  await mockPlanner(page);
  await page.goto('/#env=uat');
  await expect(envSwitch(page).getByRole('button', { name: 'UAT' })).toHaveAttribute('aria-pressed', 'true');
  await page.screenshot({ path: info.outputPath('shell-1440.png') });
});
