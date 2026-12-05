import 'maplibre-gl/dist/maplibre-gl.css';
import './style.css';
import { createMap, type RRMap } from './map';
import { hasWebGL2, noMap } from './map/no-map';
import { mountShell } from './shell';
import { createLinkStore } from './state/url';
import { initI18n } from './i18n';

// Screens live in src/screens/, one module each; shared widgets in src/ui/; link state in
// src/state/url.ts (docs/urls.md).
// The language is loaded before anything is drawn (#259, docs/i18n.md).
await initI18n();
const store = createLinkStore();
const shell = mountShell(document.getElementById('app')!, store);
// Without WebGL MapLibre cannot start: the panel screens still work, on a stand-in (#328).
// MapLibre needs WebGL 2: asked first, since a map that fails half-way keeps throwing.
let map: RRMap;
try {
  map = hasWebGL2() ? createMap(shell.mapEl) : noMap(shell.mapEl);
} catch (e) {
  console.warn('The map could not start, so the app runs without it:', e);
  map = noMap(shell.mapEl);
}
// The RINF network layers follow the environment switch; empty until /api/meta names one.
map.setEnv(store.get().env);
store.subscribe((s) => map.setEnv(s.env));
shell.start(map);
