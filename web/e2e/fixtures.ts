import { test as base, type Page } from '@playwright/test';
import type { Meta, Place } from '../src/api/types';
import PLACES from '../src/api/fixtures/places.json' with { type: 'json' };

const fold = (s: string) => s.normalize('NFD').replace(/\p{M}/gu, '').toLowerCase();
/** GET /api/places over the example places: codes, then names that start with the text, then the rest. */
export function findPlaces(q: string, limit = 10): Place[] {
  const t = fold(q.trim());
  const rank = (p: Place) => (fold(p.uopid ?? '') === t ? 0 : fold(p.uopid ?? '').startsWith(t) ? 1 : fold(p.label).startsWith(t) ? 2 : 3);
  return (PLACES as Place[]).filter((p) => fold(p.label).includes(t) || fold(p.uopid ?? '').startsWith(t)).sort((a, b) => rank(a) - rank(b)).slice(0, limit);
}

export const META: Meta = {
  version: '0.1.0',
  api_version: '1.0.0',
  environments: [
    { id: 'prod', label: 'PROD', data_version: '2026-11-28' },
    { id: 'uat', label: 'UAT', data_version: '2026-12-02' },
  ],
  rules: [],
};

const PNG = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+ip1sAAAAASUVORK5CYII=', 'base64');

/** Planner calls only: Vite serves the app's own modules under /src/api/ too. */
export const isPlanner = (u: URL) => u.pathname.startsWith('/api/');

/** Answers /api/meta with `meta` (or fails it), records every planner request, and keeps map tiles offline. */
export type JourneyAnswer = { status: number; json?: unknown; delayMs?: number; headers?: Record<string, string> };

export async function mockPlanner(page: Page, meta: Meta | 'down' = META, journeys: () => JourneyAnswer = () => ({ status: 501, json: { detail: 'not implemented' } })) {
  const requests: { method: string; url: URL; body: unknown }[] = [];
  // The first-run guide (#257) has its own test: elsewhere it is seen already.
  await page.addInitScript(() => { if (!sessionStorage.getItem('rr.guideTest')) localStorage.setItem('rr.guideSeen', '1'); });
  // The same for the first-run disclaimer (#338).
  await page.addInitScript(() => { if (!sessionStorage.getItem('rr.disclaimerTest')) localStorage.setItem('rr.disclaimer', '2026-12-05'); });
  await page.route(/tile\.openstreetmap\.org|tiles\.openrailwaymap\.org/, (r) => r.fulfill({ body: PNG, contentType: 'image/png' }));
  // TripleTrail's vector tiles: an empty tile is a valid one.
  await page.route((u) => u.pathname.startsWith('/tt/'), (r) => r.fulfill({ body: Buffer.alloc(0), contentType: 'application/vnd.mapbox-vector-tile' }));
  await page.route(isPlanner, async (r) => {
    const req = r.request();
    requests.push({ method: req.method(), url: new URL(req.url()), body: req.postDataJSON?.() ?? null });
    if (meta === 'down') return r.abort('connectionrefused');
    const path = new URL(req.url()).pathname;
    if (path === '/api/meta') return r.fulfill({ json: meta });
    if (path === '/api/places') { const u = new URL(req.url()); return r.fulfill({ json: findPlaces(u.searchParams.get('q') ?? '', Number(u.searchParams.get('limit') ?? 10)) }); }
    if (path === '/api/journeys') {
      const a = journeys();
      if (a.delayMs) await new Promise((res) => setTimeout(res, a.delayMs));
      return a.status === 0 ? r.abort('connectionrefused') : r.fulfill({ status: a.status, json: a.json ?? {}, headers: a.headers });
    }
    return r.fulfill({ status: 501, json: { detail: 'not implemented' } });
  });
  return requests;
}

export const test = base;
export { expect } from '@playwright/test';

/** Opens a <details> that starts folded on a phone (the map's layer list and legend, #339). */
export async function unfold(details: import('@playwright/test').Locator) {
  if (!(await details.evaluate((d) => (d as HTMLDetailsElement).open))) await details.locator('summary').first().click();
}

/** A point on the map at a share of its width and height, so a click lands on it at any size. */
export async function mapAt(page: import('@playwright/test').Page, fx: number, fy: number) {
  const box = (await page.locator('#map canvas').boundingBox())!;
  return { x: Math.round(box.width * fx), y: Math.round(box.height * fy) };
}

/** The first place suggestion that shows. Scoped to the suggestion lists, since the options of a
 *  <select> (the language picker in the top bar) also have role option. */
export const suggestion = (page: Page) => page.locator('ul.suggest[role="listbox"]:visible [role="option"]').first();
