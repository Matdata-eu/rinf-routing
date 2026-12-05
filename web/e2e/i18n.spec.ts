import { globSync } from 'node:fs';
import { expect, META, mockPlanner, test } from './fixtures';
import type { Meta } from '../src/api/types';
import { scan } from './i18n-scan';
import type { Locator, Page } from '@playwright/test';

// Translatable UI (#259, docs/i18n.md).

/** Files whose text is not in the catalogue yet. Each conversion PR removes its files; #259 is
 *  done when the list is empty. A file listed here that has no text left fails the test, so the
 *  list only shrinks. */
const NOT_YET = [
  'src/map/facilities-layer.ts',
  'src/map/index.ts',
  'src/screens/compare.ts',
  'src/screens/drivers.ts',
  'src/screens/network.ts',
  'src/state/drivers.ts',
  'src/ui/datasets.ts',
  'src/ui/driver-cover.ts',
];

const SOURCES = globSync('src/**/*.ts').filter((f) => !f.startsWith('src/i18n/') && f !== 'src/api/types.ts' && !f.endsWith('.d.ts')).sort();

test('no user-facing text in the code outside the message catalogue', () => {
  const found = SOURCES.filter((f) => !NOT_YET.includes(f)).flatMap(scan);
  expect(found.map((x) => `${x.file}:${x.line}  ${JSON.stringify(x.text)}`), 'Put these in src/i18n/en.ts and use t() or rich(); see docs/i18n.md').toEqual([]);
  const done = NOT_YET.filter((f) => !SOURCES.includes(f) || scan(f).length === 0);
  expect(done, 'These files have no text left: take them off NOT_YET').toEqual([]);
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
  await expect(page.locator('#screen-title')).toHaveText(/^⟦.*⟧$/);
  await expect(page.locator('.env-switch button')).toHaveCount(2);
  expect(await untranslated(page.locator('header.top, .skip, #panel'))).toEqual([]);
  await page.locator('#panel .row button').first().click();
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

test('pseudo-locale: Plans, the diagnosis and Plan detail', async ({ page }) => {
  await pseudo(page);
  await page.goto('/#screen=plans&env=uat&from=op:BE00ANR&to=op:IT00MIS&acc=B,C&trn=Container+train+600+m+(example)');
  await expect(page.locator('.plan-card').first()).toBeVisible();
  expect(await untranslated(page.locator('#panel, .map-legend'))).toEqual([]);
  await page.locator('.plan-card a.more').nth(1).click();
  await expect(page.locator('[role=tab]').first()).toBeVisible();
  await page.locator('.finding-more summary').first().click();
  // The Drivers tab is converted with the drivers screen.
  expect(await untranslated(page.locator('#panel, .route-strip'), '#detail-tab-2-panel')).toEqual([]);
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
  // No German yet: English.
  await expect(page.locator('html')).toHaveAttribute('lang', 'en');
  const picker = page.getByRole('combobox', { name: 'Language' });
  await expect(picker).toHaveValue('en');
  await expect(picker.getByRole('option')).toHaveText(['English', '[Pseudo]']);
  await picker.selectOption('en-XA');
  await expect(page.locator('#screen-title')).toHaveText('⟦Hélp⟧');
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
