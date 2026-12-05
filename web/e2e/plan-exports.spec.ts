import { readFile } from 'node:fs/promises';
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
  await expect(page.getByRole('group', { name: 'Take this plan out' })).toBeVisible();
}

async function downloaded(page: Page, button: string): Promise<{ name: string; text: string }> {
  const [dl] = await Promise.all([page.waitForEvent('download'), page.getByRole('button', { name: button }).click()]);
  return { name: dl.suggestedFilename(), text: await readFile((await dl.path())!, 'utf8') };
}

test('plan exports: CSV has one row per finding and one per clean segment, safe against formulas', async ({ page }) => {
  await openDetail(page);
  const { name, text } = await downloaded(page, 'Download CSV');
  expect(name).toMatch(/^plan-2-.+\.csv$/);
  expect(text.charCodeAt(0)).toBe(0xfeff);
  const lines = text.slice(1).trimEnd().split('\r\n');
  expect(lines[0]).toBe('segment,from_place,to_place,from_km,to_km,country,infrastructure_manager,network,segment_level,rule_key,rule,result,finding_level,category,derogable,infrastructure_value,train_value,set_by,message,elements');
  const brig = lines.find((l) => l.startsWith('5,Brig,Domodossola'))!;
  expect(brig).toContain(',C,');
  expect(brig).toContain('The maximum train length is 550 m and the train is 600 m.');
  // Every segment is there: a finding row, or a "pass" row.
  const segments = new Set(lines.slice(1).map((l) => l.split(',')[0]));
  expect(segments.size).toBe(7);
  expect(text.toLowerCase()).not.toContain('driver');

  // A value that a spreadsheet would run as a formula is written as text; numbers stay numbers.
  const cells = await page.evaluate(async (mod) => {
    const { csvCell } = await import(mod);
    return ['=HYPERLINK("x")', '+1+1', '@SUM(A1)', '-5', -5, 'a,b', 1234.5678].map(csvCell);
  }, '/src/state/plan-export.ts');
  expect(cells).toEqual(['"\'=HYPERLINK(""x"")"', "'+1+1", "'@SUM(A1)", '-5', '-5', '"a,b"', '1234.568']);
});

test('plan exports: GeoJSON has one line per segment with its level', async ({ page }) => {
  await openDetail(page);
  const { name, text } = await downloaded(page, 'Download GeoJSON');
  expect(name).toMatch(/^plan-2-.+\.geojson$/);
  const fc = JSON.parse(text);
  expect(fc.type).toBe('FeatureCollection');
  expect(fc.features).toHaveLength(7);
  expect(fc.features.map((f: { properties: { level: string } }) => f.properties.level)[4]).toBe('C');
  const brig = fc.features[4];
  expect(brig.geometry.type).toBe('LineString');
  expect(brig.geometry.coordinates.length).toBeGreaterThan(1);
  expect(brig.properties).toMatchObject({ plan: 2, segment: 5, name: 'Brig – Domodossola', from_place: 'Brig', to_place: 'Domodossola' });
  expect(text.toLowerCase()).not.toContain('driver');
});

test('plan exports: the print view holds the plan, the train and the data, in light colours in dark mode', async ({ page }) => {
  await page.emulateMedia({ colorScheme: 'dark' });
  await page.addInitScript(() => { (window as unknown as { printed: number }).printed = 0; window.print = () => { (window as unknown as { printed: number }).printed++; }; });
  await openDetail(page);
  const sheet = page.locator('.print-sheet');
  await expect(sheet).toHaveCount(0);
  await page.getByRole('button', { name: 'Print or save as PDF' }).click();
  await expect.poll(() => page.evaluate(() => (window as unknown as { printed: number }).printed)).toBe(1);
  await expect(sheet).toHaveCount(1);
  await expect(sheet).toBeHidden(); // only when printing

  await page.emulateMedia({ media: 'print', colorScheme: 'dark' });
  await expect(sheet).toBeVisible();
  await expect(page.locator('#app, body > header').first()).toBeHidden();
  await expect(sheet.locator('h1')).toHaveText(/Via/);
  await expect(sheet).toContainText('Container train');
  await expect(sheet).toContainText('Brig – Domodossola');
  await expect(sheet).toContainText('The maximum train length is 550 m and the train is 600 m.');
  await expect(sheet).toContainText('RINF UAT');
  await expect(sheet.getByRole('heading', { name: 'Datasets' })).toBeVisible();
  await expect(sheet.locator('.ps-bar span')).toHaveCount(7);
  const colours = await sheet.evaluate((el) => [getComputedStyle(el).color, getComputedStyle(el).backgroundColor, getComputedStyle(document.body).backgroundColor]);
  expect(colours).toEqual(['rgb(16, 39, 63)', 'rgb(255, 255, 255)', 'rgb(255, 255, 255)']);
  expect((await sheet.textContent())!.toLowerCase()).not.toContain('driver');

  // After printing the sheet goes away; Ctrl+P builds it again.
  await page.evaluate(() => dispatchEvent(new Event('afterprint')));
  await expect(sheet).toHaveCount(0);
  await page.evaluate(() => dispatchEvent(new Event('beforeprint')));
  await expect(sheet).toHaveCount(1);
});

test('plan exports: the files hold the same codes and values whatever the language (#278)', async ({ browser }) => {
  const files = async (lang: string | null) => {
    const page = await browser.newPage();
    if (lang) await page.addInitScript((l) => localStorage.setItem('rr.lang', l), lang);
    await mockPlanner(page);
    await page.goto('/#screen=plans&env=uat&from=op:BE00ANR&to=op:IT00MIS&acc=B,C&trn=Container+train+600+m+(example)');
    await page.locator('.plan-card a.more').nth(1).click();
    const buttons = page.locator('.exports button');
    const get = async (i: number) => {
      const [dl] = await Promise.all([page.waitForEvent('download'), buttons.nth(i).click()]);
      return readFile((await dl.path())!, 'utf8');
    };
    const out = { csv: await get(1), geo: JSON.parse(await get(2)).features };
    await page.close();
    return out;
  };
  const english = await files(null);
  const pseudo = await files('en-XA');
  expect(pseudo.csv).not.toContain('⟦');
  expect(pseudo.csv).toBe(english.csv);
  expect(pseudo.geo).toEqual(english.geo);
  // Codes, not words: the network level, yes/no, and an empty message on a pass row.
  expect(english.csv).toMatch(/,(micro|sol|border|connector),[A-E],/);
  expect(english.csv).toMatch(/,(yes|no),/);
});
