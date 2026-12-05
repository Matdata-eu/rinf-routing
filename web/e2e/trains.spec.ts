import { expect, isPlanner, mockPlanner, test } from './fixtures';
import type { Page, Route } from '@playwright/test';

const TYPE = {
  typeId: '12-091-0001-4-001',
  summary: {
    name: 'Example electric locomotive', category: 'Locomotive', manufacturer: 'Example Works', maxDesignSpeed: 160,
    configurations: ['1435mm / AC 15kV-16.7Hz', '1435mm / AC 25kV-50Hz'],
    authorisations: [{ title: 'Authorisation DE', areaOfUse: ['DE'], status: 'Valid' }],
  },
  coverage: 0.82, fetchedAt: '2026-12-01T10:00:00Z', source: 'eratv',
  url: 'https://eratv.era.europa.eu/Eratv/Home/View/12-091-0001-4-001',
};

/** ERATV answers: `lookup` on or off, one stored type, and a lookup that is queued, then running, then done. */
async function eratv(page: Page, { lookup = true } = {}) {
  await mockPlanner(page);
  const seen: string[] = [];
  let polls = 0;
  await page.route((u) => isPlanner(u) && u.pathname.startsWith('/api/eratv'), (r: Route) => {
    const u = new URL(r.request().url());
    seen.push(`${r.request().method()} ${u.pathname}${u.search}`);
    const p = u.pathname;
    if (p === '/api/eratv') return r.fulfill({ json: { lookup, stored: 1, ready: true, source: 'eratv' } });
    if (p === '/api/eratv/types') return r.fulfill({ json: [{ typeId: TYPE.typeId, name: TYPE.summary.name, manufacturer: 'Example Works', category: 'Locomotive' }] });
    if (p.endsWith('/fetch')) return lookup ? r.fulfill({ json: { id: 'req-1', typeId: TYPE.typeId, status: 'queued' } }) : r.fulfill({ status: 503, json: {} });
    if (p === '/api/eratv/requests/req-1') return r.fulfill({ json: { id: 'req-1', typeId: TYPE.typeId, status: polls++ ? 'done' : 'running' } });
    if (p === '/api/eratv/upload') return r.fulfill({ json: { id: null, typeId: TYPE.typeId, status: 'done' } });
    if (p === `/api/eratv/types/${TYPE.typeId}`) return r.fulfill({ json: TYPE });
    return r.fulfill({ status: 404, json: {} });
  });
  await page.goto('/#screen=trains');
  return seen;
}

test('trains: look a type up in ERATV and add each configuration as a vehicle', async ({ page }) => {
  const seen = await eratv(page);
  await page.getByRole('searchbox', { name: 'ERATV type' }).fill('https://eratv.era.europa.eu/Eratv/Home/View/12-091-0001-4-001');
  await page.getByRole('button', { name: 'Look up' }).click();
  const result = page.getByRole('article', { name: 'ERATV type 12-091-0001-4-001' });
  await expect(result).toContainText('Example electric locomotive');
  await expect(result).toContainText('Locomotive · Example Works · 160 km/h');
  await expect(result).toContainText('82 % of ERATV’s values converted');
  expect(seen).toContain('POST /api/eratv/types/12-091-0001-4-001/fetch');
  expect(seen).toContain('GET /api/eratv/requests/req-1');

  await result.getByLabel('1435mm / AC 25kV-50Hz').uncheck();
  await result.getByRole('button', { name: 'Add 1 vehicle' }).click();
  const list = page.getByRole('region', { name: /Your vehicles/ });
  await expect(list.getByRole('heading')).toHaveText('Your vehicles (1)');
  await expect(list).toContainText('Example electric locomotive · 1435mm / AC 15kV-16.7Hz');
  await expect(list).toContainText('ERATV 12-091-0001-4-001');

  await page.reload();
  await expect(page.getByRole('region', { name: /Your vehicles/ })).toContainText('Example electric locomotive · 1435mm / AC 15kV-16.7Hz');
  const saved = await page.evaluate(() => JSON.parse(localStorage.getItem('rr.vehicles') ?? '[]'));
  expect(saved[0]).toMatchObject({ eratv: '12-091-0001-4-001', values: {} });

  await page.getByRole('button', { name: /Remove Example electric locomotive/ }).click();
  await expect(page.getByRole('region', { name: /Your vehicles/ }).getByRole('heading')).toHaveText('Your vehicles (0)');
});

test('trains: types loaded before are offered and open with one click', async ({ page }) => {
  await eratv(page);
  await page.getByRole('list', { name: 'Types loaded before' }).getByRole('button', { name: /Example electric locomotive/ }).click();
  await expect(page.getByRole('article', { name: 'ERATV type 12-091-0001-4-001' })).toBeVisible();
});

test('trains: a malformed Type ID says what to enter', async ({ page }) => {
  await eratv(page);
  await page.getByRole('searchbox', { name: 'ERATV type' }).fill('12-34');
  await page.getByRole('searchbox', { name: 'ERATV type' }).press('Enter');
  await expect(page.getByRole('alert')).toContainText('Enter a Type ID such as 11-256-0001-3-002-001');
});

test('trains: with lookups turned off, the XML export is uploaded instead', async ({ page }) => {
  const seen = await eratv(page, { lookup: false });
  await expect(page.getByText('Looking types up in ERATV is turned off here')).toBeVisible();
  await page.getByRole('searchbox', { name: 'ERATV type' }).fill('12-091-0001-4-001');
  await page.getByRole('button', { name: 'Look up' }).click();
  await expect(page.getByRole('alert')).toContainText('Upload the type’s XML export instead.');
  await expect(page.getByRole('link', { name: 'Open 12-091-0001-4-001 in ERATV' })).toBeVisible();
  await page.locator('input[type=file][accept^=".xml"]').setInputFiles({ name: 'type.xml', mimeType: 'application/xml', buffer: Buffer.from('<x/>') });
  await expect(page.getByRole('article', { name: 'ERATV type 12-091-0001-4-001' })).toBeVisible();
  expect(seen).toContain('POST /api/eratv/upload?filename=type.xml');
});

test('trains: an ERATV lookup ERATV refused says why in plain words, not the planner\'s text (#411)', async ({ page }) => {
  await eratv(page);
  await page.route((u) => u.pathname === '/api/eratv/requests/req-1', (r) => r.fulfill({ json: { id: 'req-1', typeId: TYPE.typeId, status: 'failed', reason: 'captcha', message: 'HTTP 403 from eratv.era.europa.eu: challenge page' } }));
  await page.getByRole('searchbox', { name: 'ERATV type' }).fill('12-091-0001-4-001');
  await page.getByRole('button', { name: 'Look up' }).click();
  await expect(page.getByText('ERATV asked for a human check, which this app cannot answer.')).toBeVisible();
  await expect(page.getByText(/HTTP 403/)).toHaveCount(0);
});
