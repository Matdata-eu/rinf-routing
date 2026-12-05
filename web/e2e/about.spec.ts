// About, the disclaimer and What's new (#338).
import { expect, mockPlanner, test } from './fixtures';

test('the disclaimer shows on the first visit, has to be acknowledged, then the guide follows', async ({ page }) => {
  await page.addInitScript(() => { sessionStorage.setItem('rr.disclaimerTest', '1'); sessionStorage.setItem('rr.guideTest', '1'); });
  await mockPlanner(page);
  await page.goto('/');
  const d = page.getByRole('dialog', { name: 'Before you start' });
  await expect(d).toBeVisible();
  await expect(d).toContainText('do not replace the route compatibility check');
  await expect(d.getByRole('heading')).toBeFocused();
  // Escape does not dismiss it.
  await page.keyboard.press('Escape');
  await expect(d).toBeVisible();
  await expect(page.getByRole('dialog', { name: 'Where from, where to' })).toHaveCount(0);
  await d.getByRole('button', { name: 'I understand' }).click();
  await expect(d).toHaveCount(0);
  await expect(page.getByRole('dialog', { name: 'Where from, where to' })).toBeVisible();
  await page.getByRole('button', { name: 'Close the guide' }).click();

  await page.reload();
  await expect(page.locator('#screen-title')).toBeVisible();
  await expect(page.getByRole('dialog')).toHaveCount(0);
});

test('About: what it is, the disclaimer, data versions, links, licence and What\'s new', async ({ page }) => {
  await mockPlanner(page);
  await page.goto('/');
  await page.locator('header.top').getByRole('button', { name: 'About' }).click();
  await expect(page).toHaveURL(/screen=about/);
  // About is a dialog over the screen, opened from the icon at the top right (no navigation link).
  const dialog = page.getByRole('dialog', { name: 'About RINF Routing' });
  await expect(dialog).toBeVisible();
  await expect(page.getByRole('navigation', { name: 'Screens' }).getByRole('link', { name: 'About' })).toHaveCount(0);
  await expect(dialog).toContainText('Matdata');
  await expect(page.locator('#about-disclaimer')).toContainText('do not replace the route compatibility check');
  const data = page.locator('#about-data');
  await expect(data).toContainText('ERATV');
  await expect(data).toContainText('curated');
  await expect(data).toContainText('PROD: data version 2026-11-28');
  await expect(data).toContainText('UAT: data version 2026-12-02');
  const links = page.locator('#about-links');
  await expect(links.getByRole('link', { name: 'RINF Atlas' })).toHaveAttribute('href', 'https://rinf-atlas.matdata.eu');
  // Closed source (#421): evaluation only, and no link into the private repository.
  await expect(links).toContainText('RINF Routing is offered for evaluation only, not for production use.');
  await expect(links).not.toContainText('Licence');
  await expect(page.locator('#panel a[href*="github.com"]')).toHaveCount(0);
  await links.getByRole('link', { name: 'Accessibility' }).click();
  await expect(page).toHaveURL(/screen=help.*topic=accessibility/);
  await expect(page.locator('#help-accessibility')).toContainText('WCAG 2.1 level AA');
  await page.goBack();
  await links.getByRole('link', { name: 'What stays in this browser' }).click();
  await expect(page).toHaveURL(/screen=help.*topic=privacy/);
  await page.goBack();

  // What's new lists changes from CHANGELOG.md, short, with a link to the rest.
  const news = page.locator('#about-news');
  await expect(news.getByRole('heading', { level: 4 }).first()).toBeVisible();
  const items = news.locator('li');
  expect(await items.count()).toBeGreaterThan(0);
  expect(await items.count()).toBeLessThanOrEqual(24);
  await expect(items.first()).toHaveAttribute('data-kind', /\w+/);
  expect(await items.first().textContent()).not.toMatch(/#\d+|`|^Web:/);
});

test('What\'s new: a dot on About after an update, gone once About is opened; none on a first visit', async ({ page }) => {
  await mockPlanner(page);
  await page.goto('/');
  const about = page.locator('header.top').getByRole('button', { name: /^About/ });
  await expect(about).toBeVisible();
  await expect(about.locator('.news-dot')).toHaveCount(0);

  // As if the last visit saw an older release.
  await page.evaluate(() => localStorage.setItem('rr.newsSeen', 'an older release'));
  await page.reload();
  await expect(about.locator('.news-dot')).toBeVisible();
  await expect(about).toHaveAccessibleName('About (new changes)');
  await about.click();
  await expect(page.getByRole('heading', { name: 'About RINF Routing' })).toBeVisible();
  await expect(about.locator('.news-dot')).toHaveCount(0);
  await expect(about).toHaveAccessibleName('About');
  await page.reload();
  await expect(about.locator('.news-dot')).toHaveCount(0);
});
