import 'maplibre-gl/dist/maplibre-gl.css';
import './style.css';
import { createMap } from './map';
import { mountShell } from './shell';
import { createLinkStore } from './state/url';

// Screens live in src/screens/, one module each; shared widgets in src/ui/; link state in
// src/state/url.ts (docs/urls.md).
const store = createLinkStore();
const { mapEl } = mountShell(document.getElementById('app')!, store);
createMap(mapEl);
