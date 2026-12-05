import { readFileSync } from 'node:fs';
import { META, expect, isPlanner, mockPlanner, test } from './fixtures';
import type { Page } from '@playwright/test';

// Oslo S to Bergen (rinf-routebook#55): RINF Routing's plan, opened as a route book in RINF Routebook.
// The fixture's OPs have hash IRIs like RINF's; their UOPIDs come in place_uopids and on the segments,
// as published (Oslo S with a trailing space), and Hokksund has none.
const ANSWER = JSON.parse(readFileSync(new URL('./data/oslo-bergen-journeys.json', import.meta.url), 'utf8'));
const DETAIL = '/#env=prod&screen=detail&plan=p-oslo-bergen&from=op:NO00OSL&to=op:NO00BRG&trn=Passenger+EMU%2C+6+cars+(example)&date=2099-06-01';

async function open(page: Page, routebook_url?: string) {
  await mockPlanner(page, { ...META, environments: META.environments.map((e) => ({ ...e, routebook_url: routebook_url ?? null })) });
  await page.route((u) => isPlanner(u) && u.pathname === '/api/journeys', (r) => r.fulfill({ json: ANSWER }));
  await page.goto(DETAIL);
  await expect(page.getByRole('group', { name: 'Take this plan out' })).toBeVisible();
}

test('Open in Routebook: the plan\'s route, by UOPID, in a new tab', async ({ page }) => {
  await open(page, 'https://routebook.example.org/');
  const link = page.getByRole('link', { name: 'Open in Routebook' });
  await expect(link).toHaveAttribute('target', '_blank');
  await expect(link).toHaveAttribute('rel', 'noopener');
  const url = new URL((await link.getAttribute('href'))!);
  expect(url.origin + url.pathname).toBe('https://routebook.example.org/');
  expect(Object.fromEntries(url.searchParams)).toEqual({ env: 'prod', from: 'NO00OSL', to: 'NO00BRG', via: 'NO00DRM,NO00HFS,NO00MYR' });
  // Only the route and the network: nothing about the train or drivers.
  expect(url.href).not.toMatch(/emu|train|trn|driver/i);
});

test('Open in Routebook: hidden while the planner gives no Routebook address', async ({ page }) => {
  await open(page);
  await expect(page.getByRole('button', { name: 'Download CSV' })).toBeVisible();
  await expect(page.getByRole('link', { name: 'Open in Routebook' })).toHaveCount(0);
});

test('Open in Routebook: long routes keep at most 25 via points, first and last kept', async ({ page }) => {
  await open(page, 'https://routebook.example.org/rb/');
  const via = await page.evaluate(async (mod) => {
    const { viaPoints, MAX_VIA } = await import(mod);
    const segments = Array.from({ length: 60 }, (_, i) => ({ to_place_uopid: `X${i}` }));
    return { max: MAX_VIA, via: viaPoints({ legs: [{ segments }] }, 'START', 'X59') };
  }, '/src/state/routebook-link.ts');
  expect(via.via).toHaveLength(via.max);
  expect(via.via[0]).toBe('X0');
  expect(via.via.at(-1)).toBe('X58');
  expect(new Set(via.via).size).toBe(via.max);
});
