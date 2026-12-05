// A static server for the built app (dist/) with a stand-in planner, for the performance budget
// (#279, docs/performance.md). It answers the planner the way the e2e tests do (e2e/fixtures.ts):
// /api/meta, place search and the network levels; journeys answer 501, so Plans and Plan detail
// show the example plans. Map tiles from TripleTrail are empty tiles.
import { createServer } from 'node:http';
import { gzipSync } from 'node:zlib';
import { readFile } from 'node:fs/promises';
import { extname, join, normalize } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = fileURLToPath(new URL('.', import.meta.url));
const dist = join(here, '..', 'dist');
const json = async (f) => JSON.parse(await readFile(join(here, '..', 'src', 'api', 'fixtures', f), 'utf8'));
const PLACES = await json('places.json');
const LEVELS = await json('network-levels-fixtureland.json');
const META = {
  version: '0.1.0',
  environments: [{ id: 'prod', label: 'PROD', data_version: '2026-11-28' }, { id: 'uat', label: 'UAT', data_version: '2026-12-02' }],
  rules: [],
};
const TYPES = { '.html': 'text/html', '.js': 'text/javascript', '.mjs': 'text/javascript', '.css': 'text/css', '.woff2': 'font/woff2', '.svg': 'image/svg+xml', '.png': 'image/png', '.json': 'application/json' };

export function serve(port = 0) {
  const server = createServer(async (req, res) => {
    const url = new URL(req.url, 'http://x');
    // Compressed like nginx.conf (gzip on for text).
    const send = (status, body, type = 'application/json', extra = {}) => {
      const zip = /gzip/.test(req.headers['accept-encoding'] ?? '') && /text|javascript|json|svg/.test(type) && body.length > 1024;
      res.writeHead(status, { 'content-type': type, ...extra, ...(zip ? { 'content-encoding': 'gzip' } : {}) });
      res.end(zip ? gzipSync(body) : body);
    };
    if (url.pathname === '/api/meta') return send(200, JSON.stringify(META));
    if (url.pathname === '/api/places') {
      const q = (url.searchParams.get('q') ?? '').toLowerCase();
      return send(200, JSON.stringify(PLACES.filter((p) => p.label.toLowerCase().includes(q)).slice(0, 10)));
    }
    if (url.pathname === '/api/network/levels') return send(200, JSON.stringify(LEVELS));
    if (url.pathname.startsWith('/api/')) return send(501, '{"detail":"not implemented"}');
    if (url.pathname.startsWith('/tt/')) return send(200, '', 'application/vnd.mapbox-vector-tile');
    const path = normalize(url.pathname).replace(/^(\.\.[/\\])+/, '');
    try {
      const file = path === '/' ? '/index.html' : path;
      const body = await readFile(join(dist, file));
      // Hashed assets are cached for good, as nginx.conf does.
      send(200, body, TYPES[extname(file)] ?? 'application/octet-stream', path.startsWith('/assets/') ? { 'cache-control': 'public, max-age=31536000, immutable' } : {});
    } catch {
      send(200, await readFile(join(dist, 'index.html')), 'text/html');
    }
  });
  return new Promise((resolve) => server.listen(port, '127.0.0.1', () => resolve(server)));
}
