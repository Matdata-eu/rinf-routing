import 'maplibre-gl/dist/maplibre-gl.css';
import './style.css';
import { createMap } from './map';
import { mountShell } from './shell';
import { createLinkStore } from './state/url';

// Screens live in src/screens/, one module each; shared widgets in src/ui/; link state in
// src/state/url.ts (docs/urls.md).
const store = createLinkStore();
const shell = mountShell(document.getElementById('app')!, store);
const map = createMap(shell.mapEl);
// The RINF network layers follow the environment switch; empty until /api/meta names one.
map.setEnv(store.get().env);
store.subscribe((s) => map.setEnv(s.env));
shell.start(map);
