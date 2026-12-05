import 'maplibre-gl/dist/maplibre-gl.css';
import './style.css';
import type { RRMap } from './map';
import { hasWebGL2, noMap } from './map/no-map';
import { pendingMap } from './map/pending';
import { loadMapLib } from './map/lib';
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
if (!hasWebGL2()) {
  start(noMap(shell.mapEl));
} else {
  // The panel does not wait for MapLibre (#400): the first screen draws on a stand-in at once, and
  // what it asks of the map is done on the real one when MapLibre has loaded.
  const pending = pendingMap(shell.mapEl);
  start(pending.map);
  shell.mapEl.setAttribute('aria-busy', 'true');
  Promise.all([loadMapLib(), import('./map')]).then(([, { createMap }]) => {
    let real: RRMap;
    try {
      real = createMap(shell.mapEl);
    } catch (e) {
      console.warn('The map could not start, so the app runs without it:', e);
      real = noMap(shell.mapEl);
    }
    shell.mapEl.removeAttribute('aria-busy');
    pending.attach(real);
  }, (e) => {
    console.warn('The map could not load, so the app runs without it:', e);
    shell.mapEl.removeAttribute('aria-busy');
    pending.attach(noMap(shell.mapEl));
  });
}

function start(map: RRMap) {
  // The RINF network layers follow the environment switch; empty until /api/meta names one.
  map.setEnv(store.get().env);
  store.subscribe((s) => map.setEnv(s.env));
  shell.start(map);
}
