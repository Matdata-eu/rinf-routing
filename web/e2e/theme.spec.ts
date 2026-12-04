import { expect, mockPlanner, test } from './fixtures';
import type { Page } from '@playwright/test';

const DARK_BG = 'rgb(10, 22, 34)';
const LIGHT_BG = 'rgb(243, 245, 247)';
const bodyBg = (page: Page) => page.evaluate(() => getComputedStyle(document.body).backgroundColor);
const themeButton = (page: Page) => page.getByRole('button', { name: /^Theme:/ });

test('theme switch cycles system, light and dark, and is remembered', async ({ page }) => {
  await page.emulateMedia({ colorScheme: 'light' });
  await mockPlanner(page);
  await page.goto('/');
  const btn = themeButton(page);
  await expect(btn).toHaveAccessibleName('Theme: follows your system (click for light)');
  await expect(page.locator('html')).not.toHaveAttribute('data-theme', /.*/);

  await btn.click();
  await expect(btn).toHaveAccessibleName('Theme: light (click for dark)');
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'light');

  await btn.focus();
  await page.keyboard.press('Enter');
  await expect(btn).toHaveAccessibleName('Theme: dark (click for system)');
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark');
  expect(await bodyBg(page)).toBe(DARK_BG);

  await page.reload();
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark');
  await expect(themeButton(page)).toHaveAccessibleName('Theme: dark (click for system)');

  await themeButton(page).click();
  await expect(page.locator('html')).not.toHaveAttribute('data-theme', /.*/);
  expect(await bodyBg(page)).toBe(LIGHT_BG);
  expect(await page.evaluate(() => localStorage.getItem('rr.theme'))).toBeNull();
});

test('system theme: dark when the OS is dark, unless light is forced', async ({ page }) => {
  await page.emulateMedia({ colorScheme: 'dark' });
  await mockPlanner(page);
  await page.goto('/');
  expect(await bodyBg(page)).toBe(DARK_BG);
  await themeButton(page).click(); // -> light
  expect(await bodyBg(page)).toBe(LIGHT_BG);
});

test('no flash of the wrong theme: a forced theme applies before the app script runs', async ({ page }) => {
  await page.emulateMedia({ colorScheme: 'light' });
  await page.addInitScript(() => localStorage.setItem('rr.theme', 'dark'));
  await page.route('**/src/main.ts', (r) => r.abort()); // only index.html's own script runs
  await page.goto('/');
  // The stylesheet comes with the app script in development, so check the attribute it keys on.
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark');
});

test('dark theme: level badges keep readable contrast and the map controls follow', async ({ page }, info) => {
  await page.addInitScript(() => localStorage.setItem('rr.theme', 'dark'));
  await mockPlanner(page);
  await page.goto('/#env=uat');
  const from = page.getByRole('combobox', { name: 'From' });
  await from.fill('Antwerpen');
  await from.press('Enter');
  const to = page.getByRole('combobox', { name: 'To' });
  await to.fill('Milano');
  await to.press('Enter');
  await page.getByLabel('With', { exact: true }).selectOption('example-container');
  await page.getByRole('button', { name: 'Find routes' }).click();
  await expect(page.locator('.lv-badge').first()).toBeVisible();

  const ratios = await page.evaluate(() => {
    const lum = (c: string) => {
      const [r, g, b] = c.match(/\d+/g)!.slice(0, 3).map((v) => {
        const x = Number(v) / 255;
        return x <= 0.03928 ? x / 12.92 : ((x + 0.055) / 1.055) ** 2.4;
      });
      return 0.2126 * r + 0.7152 * g + 0.0722 * b;
    };
    return [...document.querySelectorAll('.lv-badge, .chip')].map((el) => {
      const s = getComputedStyle(el);
      const [a, b] = [lum(s.color), lum(s.backgroundColor)].sort((x, y) => y - x);
      return (a + 0.05) / (b + 0.05);
    });
  });
  expect(ratios.length).toBeGreaterThan(0);
  for (const r of ratios) expect(r).toBeGreaterThanOrEqual(4.5);

  const ctrl = await page.locator('.maplibregl-ctrl-zoom-in .maplibregl-ctrl-icon').evaluate((el) => getComputedStyle(el).filter);
  expect(ctrl).toBe('invert(1)');
  await page.waitForTimeout(500);
  await page.screenshot({ path: info.outputPath('plans-dark-1440.png') });
});
