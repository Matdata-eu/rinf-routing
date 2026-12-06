import { globSync, readFileSync } from 'node:fs';
import { expect, META, mockPlanner, test } from './fixtures';
import type { Meta } from '../src/api/types';
import { scan } from './i18n-scan';
import type { Locator, Page } from '@playwright/test';

// Translatable UI (#259, docs/i18n.md).

const data = (f: string) => JSON.parse(readFileSync(new URL(`./data/${f}`, import.meta.url), 'utf8'));
const COVER = data('cover-simplon.json');
const COMPARE = data('fx-compare.json');
const LEVELS = data('network-levels.json');
const EDGE = data('network-edge.json');
const DATASETS = JSON.parse(readFileSync(new URL('../src/api/fixtures/datasets-prod.json', import.meta.url), 'utf8'));
const DRIVERS = [
  { id: 'd1', code: 'D-001', name: 'An Peeters', pool: 'Antwerp', languages: [{ lang: 'nl', level: 'native' }, { lang: 'de', level: 'B1' }] },
  { id: 'd2', code: 'D-002', pool: 'Basel', languages: [{ lang: 'de', level: 'native' }] },
  { id: 'd3', code: 'D-003', pool: 'Basel' },
];
const JOURNEY = 'env=uat&from=op:BE00ANR&to=op:IT00MIS&acc=B,C&trn=Container+train+600+m+(example)';

const SOURCES = globSync('src/**/*.ts').filter((f) => !f.startsWith('src/i18n/') && f !== 'src/api/types.ts' && !f.endsWith('.d.ts')).sort();

test('no user-facing text in the code outside the message catalogue', () => {
  const found = SOURCES.flatMap(scan);
  expect(found.map((x) => `${x.file}:${x.line}  ${JSON.stringify(x.text)}`), 'Put these in src/i18n/en.ts and use t() or rich(); see docs/i18n.md').toEqual([]);
});

/** Text and accessible names in `root` that did not come through the catalogue: under the
 *  pseudo-locale every message is ⟦bracketed⟧, so whatever is left outside brackets, outside
 *  data marked translate="no" and outside <time> (dates formatted for the language), was
 *  written into the code. */
async function untranslated(root: Locator, skip = ''): Promise<string[]> {
  return root.evaluateAll((els, skipSel) => {
    const strip = (s: string) => {
      let prev;
      do { prev = s; s = s.replace(/⟦[^⟦⟧]*⟧/g, ' '); } while (s !== prev);
      return s;
    };
    const bad: string[] = [];
    for (const el of els) {
      const copy = el.cloneNode(true) as HTMLElement;
      copy.querySelectorAll(`[translate="no"], time, svg, style, script${skipSel ? `, ${skipSel}` : ''}`).forEach((n) => n.replaceWith(' '));
      const rest = strip(copy.textContent ?? '').replace(/\s+/g, ' ').trim();
      if (/[A-Za-z]{2,}/.test(rest)) bad.push(`text: ${rest}`);
      for (const n of [el, ...el.querySelectorAll('*')]) {
        if (n.closest('[translate="no"]') || (skipSel && n.closest(skipSel))) continue;
        for (const a of ['aria-label', 'title', 'placeholder', 'alt']) {
          const v = n.getAttribute(a);
          if (v && /[A-Za-z]{2,}/.test(strip(v))) bad.push(`${a}: ${v}`);
        }
      }
    }
    return bad;
  }, skip);
}

async function pseudo(page: Page) {
  await page.addInitScript(() => localStorage.setItem('rr.lang', 'en-XA'));
  await mockPlanner(page);
}

test('pseudo-locale: the top bar, Help and the guide only show catalogue text', async ({ page }) => {
  await pseudo(page);
  await page.goto('/#screen=help');
  await expect(page.locator('#dialog-title')).toHaveText(/^⟦.*⟧$/);
  await expect(page.locator('.env-switch button')).toHaveCount(2);
  expect(await untranslated(page.locator('header.top, .skip, #panel, dialog.screen-dialog'))).toEqual([]);
  await page.locator('.screen-dialog .row button').first().click();
  await expect(page.getByRole('dialog')).toBeVisible();
  expect(await untranslated(page.getByRole('dialog'))).toEqual([]);
  // The page still says it is English: the pseudo-locale is English, disguised.
  await expect(page.locator('html')).toHaveAttribute('lang', 'en');
});

test('pseudo-locale: the Plan screen, its errors and the handover form', async ({ page }) => {
  await pseudo(page);
  await page.goto('/');
  await expect(page.locator('#screen-title')).toHaveText(/^⟦.*⟧$/);
  await page.locator('form.plan button[type=submit]').click();
  await expect(page.locator('.err-summary')).toBeVisible();
  await page.locator('details.staged > summary').click();
  await page.locator('#fac-add').click();
  await page.locator('form.plan .endpoints > .row button.link').click();
  expect(await untranslated(page.locator('#panel'))).toEqual([]);
});

test('pseudo-locale: Plans, the diagnosis, Plan detail and its driver cover', async ({ page }) => {
  await pseudo(page);
  await page.route((u) => u.pathname === '/api/drivers/cover', (r) => r.fulfill({ json: COVER }));
  await page.addInitScript((d) => localStorage.setItem('rr.drivers', JSON.stringify(d)), DRIVERS);
  await page.goto(`/#screen=plans&${JOURNEY}`);
  await expect(page.locator('.plan-card').first()).toBeVisible();
  expect(await untranslated(page.locator('#panel, .map-legend'))).toEqual([]);
  await page.locator('.plan-card a.more').nth(1).click();
  await expect(page.locator('[role=tab]').first()).toBeVisible();
  await page.locator('.finding-more summary').first().click();
  expect(await untranslated(page.locator('#panel, .route-strip'))).toEqual([]);
  await page.locator('[role=tab]').nth(2).click();
  await page.locator('.cover button.btn.pri').click();
  await expect(page.locator('.cover-leg').first()).toBeVisible();
  expect(await untranslated(page.locator('#panel'))).toEqual([]);
});

test('pseudo-locale: Compare trains', async ({ page }) => {
  await pseudo(page);
  await page.route((u) => u.pathname === '/api/journeys/compare', (r) => {
    const ids: string[] = r.request().postDataJSON().trains.map((x: { id: string }) => x.id);
    const old: string[] = COMPARE.trains.map((x: { train: string }) => x.train);
    const remap = (id: string) => ids[old.indexOf(id)] ?? id;
    return r.fulfill({ json: { ...COMPARE, trains: COMPARE.trains.map((x: { train: string }) => ({ ...x, train: remap(x.train) })), rules: COMPARE.rules.map((x: { results: Record<string, string> }) => ({ ...x, results: Object.fromEntries(Object.entries(x.results).map(([k, v]) => [remap(k), v])) })) } });
  });
  await page.goto(`/#screen=compare&${JOURNEY}`);
  await expect(page.locator('#screen-title')).toHaveText(/^⟦.*⟧$/);
  await page.locator('form.cmp-pick button[type=submit]').click();
  await expect(page.locator('#cmp-err')).not.toBeEmpty();
  await page.locator('form.cmp-pick input[type=checkbox]').nth(1).check();
  await page.locator('form.cmp-pick button[type=submit]').click();
  await expect(page.locator('.cmp-table')).toBeVisible();
  expect(await untranslated(page.locator('#panel'))).toEqual([]);
});

test('pseudo-locale: the Network view and a section', async ({ page }) => {
  await pseudo(page);
  await page.route((u) => u.pathname.startsWith('/api/network/'), (r) => r.fulfill({ json: new URL(r.request().url()).pathname === '/api/network/edge' ? EDGE : LEVELS }));
  await page.goto('/#screen=network&env=uat');
  await expect(page.locator('.net-status[data-drawn="true"]')).toBeAttached();
  expect(await untranslated(page.locator('#panel'))).toEqual([]);
  await page.locator('.maplibregl-canvas').click();
  await expect(page.locator('.net-findings')).toBeVisible();
  expect(await untranslated(page.locator('#panel'))).toEqual([]);
  // MapLibre's own controls and the layer switcher.
  expect(await untranslated(page.locator('.maplibregl-ctrl-top-right'))).toEqual([]);
});

test('pseudo-locale: About, the disclaimer and the dot for What\'s new', async ({ page }) => {
  await page.addInitScript(() => { sessionStorage.setItem('rr.disclaimerTest', '1'); localStorage.setItem('rr.newsSeen', 'an older release'); });
  await pseudo(page);
  await page.goto('/');
  await expect(page.locator('dialog.disclaimer')).toBeVisible();
  expect(await untranslated(page.locator('dialog.disclaimer'))).toEqual([]);
  await page.locator('dialog.disclaimer button').click();
  expect(await untranslated(page.locator('header.top'))).toEqual([]);
  await page.goto('/#screen=about');
  await expect(page.locator('#about-news')).toBeVisible();
  // The changes themselves are CHANGELOG.md's English text.
  expect(await untranslated(page.locator('#panel, dialog.screen-dialog'), '.news-release ul')).toEqual([]);
});

test('pseudo-locale: the datasets dialog', async ({ page }) => {
  await pseudo(page);
  await page.route((u) => u.pathname === '/api/datasets', (r) => r.fulfill({ json: DATASETS }));
  await page.goto('/');
  await page.locator('header.top button', { hasText: '2026-11-28' }).click();
  await expect(page.locator('.ds-table')).toBeVisible();
  await page.locator('.ds-about summary').click();
  expect(await untranslated(page.getByRole('dialog'))).toEqual([]);
});

test('pseudo-locale: Drivers and the driver editor', async ({ page }) => {
  await pseudo(page);
  await page.addInitScript((d) => localStorage.setItem('rr.drivers', JSON.stringify(d)), DRIVERS);
  await page.goto('/#screen=drivers');
  await expect(page.locator('#screen-title')).toHaveText(/^⟦.*⟧$/);
  expect(await untranslated(page.locator('#panel'))).toEqual([]);
  await page.locator('#drv-new').click();
  for (const id of ['drv-vehicles', 'drv-routes', 'drv-systems', 'drv-languages']) await page.locator(`#${id} > button.link`).click();
  await page.locator('form.drv-form button[type=submit]').click();
  await expect(page.locator('.err-summary')).toBeVisible();
  expect(await untranslated(page.locator('#panel'))).toEqual([]);
});

test('pseudo-locale: Trains, the vehicle editor, the train builder and Files', async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem('rr.lang', 'en-XA'));
  const ESS = 'http://data.europa.eu/949/concepts/energy-supply-systems/';
  await mockPlanner(page, {
    ...META,
    rules: [
      { iri: 'http://w3id.org/rinf-routing/rules#axleLoad', key: 'axleLoad', label: 'Axle load', category: 'technical', derogable: true, help: 'Load help.',
        vehicle: [{ key: 'axleLoad', path: 'http://data.europa.eu/949/staticAxleLoadNormalPayload', label: 'Axle load', datatype: 'decimal', unit: 't', multiple: false, group: 'Load', comment: 'Static axle load.' }] },
      { iri: 'http://w3id.org/rinf-routing/rules#energySupplySystem', key: 'energySupplySystem', label: 'Power supply', category: 'technical', derogable: false, help: 'Energy help.',
        vehicle: [{ key: 'energySupplySystem', path: 'http://data.europa.eu/949/energySupplySystem', label: 'Power supply', datatype: 'concept', multiple: true, group: 'Energy',
          values: [{ iri: `${ESS}AC10`, label: 'AC 25 kV 50 Hz' }, { iri: `${ESS}AC20`, label: 'AC 15 kV 16.7 Hz' }] }] },
    ],
  } as Meta);
  await page.goto('/#screen=trains');
  await expect(page.locator('#screen-title')).toHaveText(/^⟦.*⟧$/);
  await page.locator('#new-vehicle').click();
  for (const s of await page.locator('.vehicle-editor details.vcard > summary').all()) await s.click();
  await page.locator('.vehicle-editor details.how > summary').first().click();
  expect(await untranslated(page.locator('#panel'))).toEqual([]);
  await page.getByRole('button', { name: '⟦Ñéw tráíñ⟧' }).click();
  await expect(page.locator('#train-name')).toBeVisible();
  expect(await untranslated(page.locator('#panel'))).toEqual([]);
});

test('language: the browser\'s, else English; the picker in Help draws the app again', async ({ browser }) => {
  const context = await browser.newContext({ locale: 'de-DE' });
  const page = await context.newPage();
  await mockPlanner(page);
  await page.goto('/#screen=help');
  // German, from the browser.
  await expect(page.locator('html')).toHaveAttribute('lang', 'de');
  const picker = page.getByRole('dialog').getByRole('combobox', { name: 'Sprache' });
  await expect(picker).toHaveValue('de');
  await expect(picker.getByRole('option')).toHaveText(['English', 'Deutsch', 'Français', 'Nederlands', '[Pseudo]']);
  await picker.selectOption('en-XA');
  await expect(page.locator('#dialog-title')).toHaveText('⟦Hélp⟧');
  await expect(page).toHaveURL(/screen=help/);
  expect(await page.evaluate(() => localStorage.getItem('rr.lang'))).toBe('en-XA');
  await context.close();
});

test('messages: parameters, plurals, bold, numbers and dates', async ({ page }) => {
  await mockPlanner(page);
  await page.goto('/');
  const r = await page.evaluate(async () => {
    const path = '/src/i18n/index.ts';
    const m = await import(/* @vite-ignore */ path);
    return {
      param: m.t('guide.step', { n: 2, total: 3 }),
      one: m.t('problem.inMinutes', { n: 1 }),
      many: m.t('problem.inMinutes', { n: 1200 }),
      rich: (m.rich('help.levels.pass') as unknown[]).map((x) => (typeof x === 'string' ? x : `<${(x as Element).tagName}>${(x as Element).textContent}`)),
      km: m.km(1234.6),
      day: m.day('2026-11-28'),
      list: m.list(['A', 'B', 'C']),
      pick: [m.pickLanguage(null, ['de-AT', 'fr'], ['en', 'fr']), m.pickLanguage(null, ['de-AT'], ['en', 'de']), m.pickLanguage('fr', ['de'], ['en', 'de', 'fr']), m.pickLanguage(null, ['nl'], ['en', 'de'])],
    };
  });
  expect(r).toEqual({
    param: 'Step 2 of 3',
    one: 'in 1 minute',
    many: 'in 1,200 minutes',
    rich: ['<B>Passes', ': the track and the train fit.'],
    km: '1,235',
    day: '28 Nov 2026',
    list: 'A, B and C',
    pick: ['fr', 'de', 'fr', 'en'],
  });
});
