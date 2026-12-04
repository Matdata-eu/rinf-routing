// The map: the RINF network from TripleTrail's vector tiles over OpenStreetMap and
// OpenRailwayMap backgrounds, as in RINF Atlas (rinf-atlas web/src/map.ts @ 46923b5).
// Journey layers are added by the screens that draw them.
import * as maplibregl from 'maplibre-gl';
// MapLibre 6 loads its worker relative to its own module URL, which bundling breaks
// (rinf-atlas web/src/map.ts @ 46923b5).
import workerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?url';
import { h } from '../ui/dom';

maplibregl.setWorkerUrl(workerUrl);

/** TripleTrail collections drawn as the RINF network; each is a source layer of the tiles. */
export const SOL = 'section-of-line';
export const OP = 'operational-point';

/** TripleTrail's tiles for one environment, read through the web server's /tt/{env}/ proxy. */
export function networkTilesUrl(env: string): string {
  const base = new URL(`/tt/${encodeURIComponent(env)}`, location.href).href;
  return `${base}/tiles/all/{z}/{x}/{y}.mvt?collection=${SOL}&collection=${OP}`;
}
/** Before the environment is known: an empty tile, never a URL on an unknown base. */
const NO_TILES = 'data:application/x-protobuf;base64,';

interface Toggle {
  id: string;
  label: string;
  layers: string[];
  visible: boolean;
}

export const TOGGLES: Toggle[] = [
  { id: 'rinf', label: 'RINF network', layers: ['rinf-sol', 'rinf-op'], visible: true },
  { id: 'orm', label: 'OpenRailwayMap', layers: ['orm'], visible: false },
  { id: 'osm', label: 'OpenStreetMap', layers: ['osm'], visible: true },
];
const shown = (id: string) => (TOGGLES.find((t) => t.id === id)!.visible ? ('visible' as const) : ('none' as const));

export type RRMap = maplibregl.Map & { setEnv(env: string): void };

export function createMap(container: HTMLElement): RRMap {
  const map = new maplibregl.Map({
    container,
    style: {
      version: 8,
      sources: {
        osm: {
          type: 'raster',
          tiles: ['https://tile.openstreetmap.org/{z}/{x}/{y}.png'],
          tileSize: 256,
          maxzoom: 19,
          attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
        },
        orm: {
          type: 'raster',
          tiles: ['a', 'b', 'c'].map((s) => `https://${s}.tiles.openrailwaymap.org/standard/{z}/{x}/{y}.png`),
          tileSize: 256,
          maxzoom: 19,
          attribution: 'Rail overlay: &copy; <a href="https://www.openrailwaymap.org/">OpenRailwayMap</a> (CC-BY-SA 2.0)',
        },
        rinf: {
          type: 'vector',
          tiles: [NO_TILES],
          minzoom: 0,
          maxzoom: 14,
          attribution: 'RINF &copy; <a href="https://www.era.europa.eu/">ERA</a>, served by <a href="https://github.com/Matdata-eu/tripletrail">TripleTrail</a>',
        },
      },
      layers: [
        { id: 'osm', type: 'raster', source: 'osm', paint: { 'raster-saturation': -0.35 }, layout: { visibility: shown('osm') } },
        { id: 'orm', type: 'raster', source: 'orm', layout: { visibility: shown('orm') } },
        {
          id: 'rinf-sol', type: 'line', source: 'rinf', 'source-layer': SOL,
          layout: { 'line-cap': 'round', 'line-join': 'round', visibility: shown('rinf') },
          paint: { 'line-color': '#4a5868', 'line-width': ['interpolate', ['linear'], ['zoom'], 4, 1, 10, 2.5, 15, 4] },
        },
        {
          id: 'rinf-op', type: 'circle', source: 'rinf', 'source-layer': OP, minzoom: 7,
          layout: { visibility: shown('rinf') },
          paint: {
            'circle-color': '#fff', 'circle-stroke-color': '#10273f',
            'circle-radius': ['interpolate', ['linear'], ['zoom'], 7, 2, 12, 4.5],
            'circle-stroke-width': ['interpolate', ['linear'], ['zoom'], 7, 0.8, 12, 1.5],
          },
        },
      ],
    },
    center: [10, 50],
    zoom: 4,
    attributionControl: { compact: true },
  });
  map.addControl(new maplibregl.NavigationControl(), 'top-right');
  map.addControl(new LayerControl(), 'top-right');
  let env = '';
  return Object.assign(map, {
    /** Points the RINF network layers at another environment's TripleTrail dataset. */
    setEnv(next: string) {
      if (next === env) return;
      env = next;
      const apply = () => (map.getSource('rinf') as maplibregl.VectorTileSource).setTiles([env ? networkTilesUrl(env) : NO_TILES]);
      if (map.isStyleLoaded()) apply();
      else map.once('load', apply);
    },
  });
}

/** Checkboxes for the base layers; a real <fieldset>, so it works with the keyboard. */
class LayerControl implements maplibregl.IControl {
  private el?: HTMLElement;
  onAdd(map: maplibregl.Map): HTMLElement {
    this.el = h('fieldset', { class: 'maplibregl-ctrl maplibregl-ctrl-group layer-ctrl' },
      h('legend', {}, 'Layers'),
      ...TOGGLES.map((t) => {
        const box = h('input', { type: 'checkbox', id: `layer-${t.id}` }) as HTMLInputElement;
        box.checked = t.visible;
        box.addEventListener('change', () => {
          for (const id of t.layers) map.setLayoutProperty(id, 'visibility', box.checked ? 'visible' : 'none');
        });
        return h('label', { for: `layer-${t.id}` }, box, ` ${t.label}`);
      }),
    );
    return this.el;
  }
  onRemove(): void {
    this.el?.remove();
  }
}
