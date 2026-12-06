// The performance budget (#279, docs/performance.md): builds nothing itself; reads dist/.
//  1. JavaScript and CSS per chunk, gzipped, against perf/budget.json.
//  2. Lighthouse (mobile: Moto G Power, slow 4G, 4x CPU slowdown, simulated) on the main screens,
//     served by perf/server.mjs with a stand-in planner; LCP, TBT, CLS and the score against the
//     budget. Each screen runs up to RUNS times and the best value of each metric counts (#329):
//     slowness from a busy runner only ever adds time, so the best run is the steadiest measure.
//     A screen stops early once one run is within budget.
// Prints a Markdown table (for the PR or the job summary) and exits 1 when over budget.
import { readdir, readFile, appendFile } from 'node:fs/promises';
import { gzipSync } from 'node:zlib';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import lighthouse from 'lighthouse';
import * as chromeLauncher from 'chrome-launcher';
import { serve } from './server.mjs';

const here = fileURLToPath(new URL('.', import.meta.url));
const budget = JSON.parse(await readFile(join(here, 'budget.json'), 'utf8'));
const RUNS = Number(process.env.PERF_RUNS ?? 3);
const out = [];
let over = 0;
const kb = (n) => `${(n / 1024).toFixed(1)} kB`;
const ok = (fine) => { if (!fine) over++; return fine ? '' : ' ❌'; };

// 1. Bundle, from Vite's manifest: what the first page loads (the entry and its static imports),
// each screen loaded on demand, the styles and MapLibre's worker.
const dist = join(here, '..', 'dist');
const manifest = JSON.parse(await readFile(join(dist, '.vite', 'manifest.json'), 'utf8'));
const gz = async (f) => gzipSync(await readFile(join(dist, f))).length;
const entry = Object.keys(manifest).find((k) => manifest[k].isEntry);
const initial = new Set();
const walk = (k) => { if (initial.has(k)) return; initial.add(k); for (const i of manifest[k].imports ?? []) walk(i); };
walk(entry);
// The map (MapLibre and src/map) loads after the first screen is drawn (#400): what it adds on top.
const mapChunks = new Set();
const walkMap = (k) => { if (initial.has(k) || mapChunks.has(k)) return; mapChunks.add(k); for (const i of manifest[k].imports ?? []) walkMap(i); };
for (const k of Object.keys(manifest)) if (manifest[k].isDynamicEntry && (k === 'src/map/index.ts' || k.includes('node_modules/maplibre-gl/'))) walkMap(k);
const sum = async (fs) => (await Promise.all(fs.map(gz))).reduce((x, y) => x + y, 0);
const rows = [
  ['JavaScript on first load', await sum([...initial].map((k) => manifest[k].file)), budget.bundle.initialJs],
  ['CSS', await sum([...new Set([...initial].flatMap((k) => manifest[k].css ?? []))]), budget.bundle.css],
  ['MapLibre and the map (after the panel)', await sum([...mapChunks].map((k) => manifest[k].file)), budget.bundle.mapAfterPanel],
  ...await Promise.all(Object.entries(manifest).filter(([k, v]) => v.isDynamicEntry && !mapChunks.has(k)).map(async ([k, v]) => [`${k.replace(/^src\//, '')} (on demand)`, await gz(v.file), k.includes('/i18n/locales/') ? budget.bundle.locale : budget.bundle.lazyScreen])),
  ['MapLibre worker', await sum((await readdir(join(dist, 'assets'))).filter((f) => /worker.*\.m?js$/.test(f)).map((f) => `assets/${f}`)), budget.bundle.mapWorker],
];
out.push('### Bundle (gzipped)', '', '| What | Size | Budget |', '| --- | ---: | ---: |');
for (const [what, size, limit] of rows) out.push(`| ${what} | ${kb(size)} | ${kb(limit * 1024)}${ok(size <= limit * 1024)} |`);
out.push('');

// 2. Lighthouse.
const server = await serve();
const base = `http://127.0.0.1:${server.address().port}`;
const chromePath = process.env.CHROME_PATH ?? process.env.PW_EXECUTABLE ?? (await import('@playwright/test')).chromium.executablePath();
// The map needs WebGL. Without a GPU, newer Chrome (159 on the CI runner) only falls back to
// SwiftShader when told to; without it MapLibre fails, the app stops before /api/meta, and
// Lighthouse times an empty page (score 100). Playwright passes the same flag for the e2e tests.
const chrome = await chromeLauncher.launch({ chromePath, chromeFlags: ['--headless=new', '--no-sandbox', '--disable-gpu', '--enable-unsafe-swiftshader'] });
const within = (x) => x.score >= b.minScore && x.lcp <= b.maxLcpMs && x.tbt <= b.maxTbtMs && x.cls <= b.maxCls && x.kb <= b.maxTransferKb;
const best = (runs) => ({ score: Math.max(...runs.map((x) => x.score)), ...Object.fromEntries(['lcp', 'tbt', 'cls', 'kb'].map((k) => [k, Math.min(...runs.map((x) => x[k]))])) });
const b = budget.lighthouse;
out.push('### Lighthouse, mobile (best of up to ' + RUNS + ' runs)', '', '| Screen | Score | LCP | TBT | CLS | First load |', '| --- | ---: | ---: | ---: | ---: | ---: |');
const broken = [];
let env;
try {
  for (const [name, path] of Object.entries(budget.screens)) {
    const runs = [];
    for (let i = 0; i < RUNS; i++) {
      const r = await lighthouse(base + path, {
        port: chrome.port, output: 'json', logLevel: 'error', onlyCategories: ['performance'],
        // Base map tiles come from the internet: left out, so the numbers measure the app.
        blockedUrlPatterns: ['*.openstreetmap.org', '*.openrailwaymap.org'],
      });
      const a = r.lhr.audits;
      // A run only counts when the app ran: Lighthouse saw no fatal error and the page asked the
      // planner for /api/meta, which the app does first. Otherwise the numbers time an empty page.
      const urls = (a['network-requests']?.details?.items ?? []).map((x) => x.url);
      const consoleErrors = (a['errors-in-console']?.details?.items ?? []).map((x) => x.description);
      if (i === 0) {
        env ??= `${r.lhr.environment.hostUserAgent}; benchmark index ${r.lhr.environment.benchmarkIndex}; throttling ${r.lhr.configSettings.throttlingMethod}`;
        console.error(`[perf] ${name}: ${urls.length} requests, ${consoleErrors.length} console errors${consoleErrors.length ? `: ${consoleErrors.join(' | ')}` : ''}`);
      }
      if (r.lhr.runtimeError || !urls.some((u) => new URL(u).pathname === '/api/meta')) {
        broken.push(`${name}: ${r.lhr.runtimeError ? `${r.lhr.runtimeError.code} ${r.lhr.runtimeError.message}` : `the app did not run (${urls.length} requests: ${urls.slice(0, 8).join(', ')}; console: ${consoleErrors.join(' | ') || 'none'})`}`);
        break;
      }
      runs.push({ score: r.lhr.categories.performance.score * 100, lcp: a['largest-contentful-paint'].numericValue, tbt: a['total-blocking-time'].numericValue, cls: a['cumulative-layout-shift'].numericValue,
        // What a first-time visitor downloads for this screen, compressed, map tiles left out (#396).
        kb: a['total-byte-weight'].numericValue / 1024 });
      if (within(best(runs))) break;
    }
    if (!runs.length) { over++; out.push(`| ${name} | not measured ❌ | | | | |`); continue; }
    const m = best(runs);
    out.push(`| ${name} | ${Math.round(m.score)}${ok(m.score >= b.minScore)} | ${(m.lcp / 1000).toFixed(1)} s${ok(m.lcp <= b.maxLcpMs)} | ${Math.round(m.tbt)} ms${ok(m.tbt <= b.maxTbtMs)} | ${m.cls.toFixed(3)}${ok(m.cls <= b.maxCls)} | ${Math.round(m.kb)} kB${ok(m.kb <= b.maxTransferKb)} |`);
  }
} finally {
  await chrome.kill();
  server.close();
}
if (broken.length) out.push('', '**Lighthouse did not measure the app:**', '', ...broken.map((x) => `- ${x}`));
out.push('', `Measured with ${env}.`);
out.push('', `Budget: score ≥ ${b.minScore}, LCP ≤ ${(b.maxLcpMs / 1000).toFixed(1)} s, TBT ≤ ${b.maxTbtMs} ms, CLS ≤ ${b.maxCls}, first load ≤ ${b.maxTransferKb} kB (perf/budget.json).`);
const text = out.join('\n');
console.log(text);
if (process.env.GITHUB_STEP_SUMMARY) await appendFile(process.env.GITHUB_STEP_SUMMARY, `${text}\n`);
if (over) { console.error(`\n${over} over budget.`); process.exit(1); }
