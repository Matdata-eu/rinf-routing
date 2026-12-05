import { expect, mockPlanner, test } from './fixtures';

test('help lists its topics, and a link opens one topic', async ({ page }) => {
  await mockPlanner(page);
  await page.goto('/#screen=help');
  await expect(page.getByRole('heading', { name: 'Help', exact: true })).toBeVisible();
  const toc = page.getByRole('navigation', { name: 'Help topics' });
  await expect(toc.getByRole('link')).toHaveCount(7);
  await toc.getByRole('link', { name: /drivers/i }).click();
  await expect(page).toHaveURL(/topic=drivers/);
  await expect(page.locator('#help-drivers-title')).toBeFocused();

  // A deep link lands on its section.
  await page.goto('/#screen=help&topic=privacy');
  await expect(page.locator('#help-privacy-title')).toBeFocused();
  await expect(page.locator('#help-privacy')).toContainText('browser');
});

test('the "?" at the top opens help about the screen in view', async ({ page }) => {
  await mockPlanner(page);
  await page.goto('/#screen=drivers');
  await expect(page.getByRole('heading', { name: 'Drivers', exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'New driver' }).click();
  const code = page.getByRole('textbox', { name: 'Code' });
  await code.fill('xyz-typed');
  await page.getByRole('button', { name: /^Help: / }).click();
  await expect(page).toHaveURL(/screen=help/);
  await expect(page).toHaveURL(/topic=drivers/);
  await expect(page.locator('#help-drivers-title')).toBeFocused();
  // Help is a dialog over the screen; closing it goes back to that screen, as it was.
  const dialog = page.getByRole('dialog', { name: 'Help' });
  await expect(dialog).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(dialog).toBeHidden();
  await expect(page).toHaveURL(/screen=drivers/);
  await expect(page.getByRole('heading', { name: 'Drivers', exact: true })).toBeVisible();
  await expect(code).toHaveValue('xyz-typed');
  // The same after × and About.
  await page.locator('header.top').getByRole('button', { name: 'About' }).click();
  await page.getByRole('button', { name: 'Close' }).click();
  await expect(page.getByRole('dialog')).toHaveCount(0);
  await expect(code).toHaveValue('xyz-typed');
});

test('the first-run guide shows once, steps through, and comes back from help', async ({ page }) => {
  await page.addInitScript(() => sessionStorage.setItem('rr.guideTest', '1'));
  await mockPlanner(page);
  await page.goto('/');
  const guide = page.getByRole('dialog', { name: 'Where from, where to' });
  await expect(guide).toBeVisible();
  await expect(guide).toContainText('Step 1 of 3');
  await expect(guide.getByRole('button', { name: 'Back' })).toBeDisabled();
  await guide.getByRole('button', { name: 'Next' }).click();
  await expect(page.getByRole('dialog', { name: 'With which train' })).toBeVisible();
  await page.getByRole('button', { name: 'Next' }).click();
  const last = page.getByRole('dialog', { name: 'Reading a plan' });
  await expect(last).toContainText('Step 3 of 3');
  await last.getByRole('button', { name: 'Start planning' }).click();
  await expect(page.getByRole('dialog')).toHaveCount(0);

  // Seen: not again on the next visit.
  await page.reload();
  await expect(page.getByRole('heading', { name: 'Where from, where to, with what?' })).toBeVisible();
  await expect(page.getByRole('dialog')).toHaveCount(0);

  // Help opens it again; Escape closes it.
  await page.goto('/#screen=help');
  await page.getByRole('button', { name: 'Show the first-run guide' }).click();
  await expect(page.getByRole('dialog', { name: 'Where from, where to' })).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(page.getByRole('dialog')).toHaveCount(0);
});

test('closing the guide early also counts as seen; a shared link is not covered by it', async ({ page }) => {
  await page.addInitScript(() => sessionStorage.setItem('rr.guideTest', '1'));
  await mockPlanner(page);
  await page.goto('/#screen=trains');
  await expect(page.getByRole('heading', { name: 'Trains', exact: true })).toBeVisible();
  await expect(page.getByRole('dialog')).toHaveCount(0);
  await page.goto('/#screen=plan');
  await page.reload();
  await page.getByRole('button', { name: 'Close the guide' }).click();
  await expect(page.getByRole('dialog')).toHaveCount(0);
  expect(await page.evaluate(() => localStorage.getItem('rr.guideSeen'))).toBe('1');
});
