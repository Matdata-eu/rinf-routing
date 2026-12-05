// Writes the licences of the npm packages the web app ships (#421): the runtime dependencies of
// package.json and theirs, as installed in node_modules, plus the bundled fonts' licence. Dev
// dependencies (Vite, TypeScript, Playwright) build the app but are not in it.
//
//   node scripts/third-party.mjs > dist/THIRD_PARTY_LICENSES.txt
//
// Reads only node_modules, so it needs nothing else.
import { existsSync, readdirSync, readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const web = join(dirname(fileURLToPath(import.meta.url)), '..');
const LICENCE_FILE = /^(licen[cs]e|copying|notice)/i;

function find(name, from) {
  // Node's lookup: the nearest node_modules up from the package that needs it.
  for (let dir = from; ; dir = dirname(dir)) {
    const p = join(dir, 'node_modules', name, 'package.json');
    if (existsSync(p)) return dirname(p);
    if (dir === dirname(dir)) return null;
  }
}

const seen = new Map();
function walk(name, from) {
  const dir = find(name, from);
  if (!dir || seen.has(dir)) return;
  const pkg = JSON.parse(readFileSync(join(dir, 'package.json'), 'utf8'));
  seen.set(dir, pkg);
  for (const dep of Object.keys(pkg.dependencies ?? {})) walk(dep, dir);
}

const own = JSON.parse(readFileSync(join(web, 'package.json'), 'utf8'));
for (const dep of Object.keys(own.dependencies ?? {})) walk(dep, web);

const out = ['Third-party software in the RINF Routing web app', 'npm packages bundled into the app, and its fonts, with their licences.', ''];
const entries = [...seen.entries()].sort(([, a], [, b]) => a.name.localeCompare(b.name));
for (const [dir, pkg] of entries) {
  const licence = typeof pkg.license === 'string' ? pkg.license : pkg.license?.type ?? 'not stated';
  const repo = typeof pkg.repository === 'string' ? pkg.repository : pkg.repository?.url;
  out.push('='.repeat(78), `${pkg.name} ${pkg.version}`, `Licence: ${licence}`);
  if (repo) out.push(`Source: ${repo}`);
  for (const f of readdirSync(dir).filter((f) => LICENCE_FILE.test(f)).sort()) {
    out.push('', `--- ${f}`, readFileSync(join(dir, f), 'utf8').trimEnd());
  }
  out.push('');
}
const ofl = join(web, 'src', 'fonts', 'OFL.txt');
if (existsSync(ofl)) out.push('='.repeat(78), 'Fonts in src/fonts', 'Licence: OFL-1.1', '', readFileSync(ofl, 'utf8').trimEnd(), '');
process.stdout.write(out.join('\n') + '\n');
