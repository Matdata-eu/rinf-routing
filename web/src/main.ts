import 'maplibre-gl/dist/maplibre-gl.css';
import './style.css';
import * as maplibregl from 'maplibre-gl';
import { api } from './api/client';

// Screens live in src/screens/ (plan, plans, plan-detail, train, vehicle, network, drivers),
// one module each; shared widgets in src/ui/; link state in src/state/url.ts (docs/urls.md).
const map = new maplibregl.Map({
  container: 'map',
  style: {
    version: 8,
    sources: {
      osm: {
        type: 'raster',
        tiles: ['https://tile.openstreetmap.org/{z}/{x}/{y}.png'],
        tileSize: 256,
        attribution: '© OpenStreetMap contributors',
      },
    },
    layers: [{ id: 'osm', type: 'raster', source: 'osm' }],
  },
  center: [10, 50],
  zoom: 4,
});
map.addControl(new maplibregl.NavigationControl(), 'top-right');

const panel = document.getElementById('panel')!;
panel.innerHTML = '<h1>RINF Routing</h1><p>Where from, where to, with what.</p>';
api.meta().then(
  (m) => panel.insertAdjacentHTML('beforeend', `<p class="muted">Planner ${m.version}</p>`),
  () => panel.insertAdjacentHTML('beforeend', '<p class="muted">Planner not reachable.</p>'),
);
