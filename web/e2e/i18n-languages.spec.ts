import { expect, mockPlanner, test } from './fixtures';
import type { Page } from '@playwright/test';
import de from '../src/i18n/locales/de';
import fr from '../src/i18n/locales/fr';
import nl from '../src/i18n/locales/nl';

// One smoke test per language (#448): the app draws in it, from the browser's language or the
// picker, and the longer German labels still fit a phone.
const LANGS = { de, fr, nl } as const;

async function open(page: Page, lang: string, hash = '') {
  await page.addInitScript((l) => localStorage.setItem('rr.lang', l), lang);
  await mockPlanner(page);
  await page.goto(`/${hash}`);
}

for (const [code, m] of Object.entries(LANGS)) {
  test(`${code}: the top bar, Plan, Help and About`, async ({ page }) => {
    await open(page, code);
    await expect(page.locator('html')).toHaveAttribute('lang', code);
    await expect(page.getByRole('heading', { name: m['plan.title'] })).toBeVisible();
    await expect(page.getByRole('navigation', { name: m['app.screens'] }).getByRole('link')).toHaveText(
      [m['screen.plan'], m['screen.plans'], m['screen.network'], m['screen.trains'], m['screen.drivers']]);
    await expect(page.getByRole('button', { name: m['plan.find'] })).toBeVisible();
    // Help, from its icon, and the picker in it.
    await page.locator('header.top .top-help').click();
    await expect(page.getByRole('dialog', { name: m['help.title'] })).toBeVisible();
    await expect(page.getByRole('dialog').getByRole('combobox', { name: m['app.language'] })).toHaveValue(code);
    await page.keyboard.press('Escape');
    await page.locator('header.top .top-about').click();
    await expect(page.getByRole('dialog', { name: m['about.title'] })).toBeVisible();
    // Legal text stays in English (Mathias, 2026-12-05).
    await expect(page.getByRole('dialog')).toContainText('offered for evaluation only');
  });
}

test('the browser\'s language is used, and English when it is not offered', async ({ browser }) => {
  for (const [locale, lang] of [['nl-BE', 'nl'], ['fr-CH', 'fr'], ['de-AT', 'de'], ['es-ES', 'en']]) {
    const context = await browser.newContext({ locale });
    const page = await context.newPage();
    await mockPlanner(page);
    await page.goto('/');
    await expect(page.locator('html'), locale).toHaveAttribute('lang', lang);
    await context.close();
  }
});

test('de at 360 px: the longer labels fit, on every screen without a journey', async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 740 });
  await open(page, 'de');
  for (const s of ['plan', 'network', 'trains', 'drivers', 'help', 'about']) {
    await page.goto(`/#screen=${s}`);
    await expect(page.locator('#screen-title')).toBeVisible();
    await expect(page.getByRole('group', { name: de['app.envGroup'] }).getByRole('button')).toHaveCount(2);
    expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth), `${s}: no sideways scrolling`).toBeLessThanOrEqual(0);
    // The top bar keeps its three rows: brand and icons, the environment, the screens.
    const bar = await page.locator('header.top').boundingBox();
    expect(bar!.height, `${s}: top bar height`).toBeLessThan(170);
  }
  await page.goto('/#screen=drivers');
  await page.getByRole('button', { name: de['drv.new'] }).click();
  expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth), 'driver editor').toBeLessThanOrEqual(0);
});
