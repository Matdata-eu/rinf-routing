// The side panel does not wait for MapLibre (#400): MapLibre is held back here, the first screen
// still draws and takes a journey, and what it asked of the map is done once MapLibre is there.
import { expect, mockPlanner, test } from './fixtures';

test('the panel works before MapLibre has loaded, and the map catches up', async ({ page }) => {
  let release!: () => void;
  const held = new Promise<void>((r) => { release = r; });
  // Vite serves MapLibre as one pre-bundled module (the build: its own chunk, loaded after the panel).
  await page.route(/\/maplibre-gl(\.js|-[\w-]+\.js)(\?|$)/, async (r) => { await held; await r.continue(); });
  await mockPlanner(page);
  await page.goto('/#env=uat');

  // The panel is there and takes input while the map waits.
  await expect(page.getByRole('heading', { name: 'Where from, where to, with what?' })).toBeVisible();
  await expect(page.locator('#map')).toHaveAttribute('aria-busy', 'true');
  await expect(page.locator('#map canvas.maplibregl-canvas')).toHaveCount(0);
  for (const [name, text] of [['From', 'Antwerpen'], ['To', 'Milano']]) {
    await page.getByRole('combobox', { name }).fill(text);
    await expect(page.getByRole('listbox', { name: `${name} suggestions` }).getByRole('option').first()).toBeVisible();
    await page.getByRole('combobox', { name }).press('Enter');
  }
  await expect(page.getByRole('combobox', { name: 'From' })).toHaveValue(/Antwerpen/);

  // MapLibre arrives: the map draws, the pins asked for before it are placed, and it takes clicks.
  release();
  await expect(page.locator('#map canvas.maplibregl-canvas')).toBeVisible();
  await expect(page.locator('#map')).not.toHaveAttribute('aria-busy', 'true');
  await expect(page.locator('.pin')).toHaveCount(2);
  await expect(page.getByRole('button', { name: 'Zoom in' })).toBeVisible();
});
