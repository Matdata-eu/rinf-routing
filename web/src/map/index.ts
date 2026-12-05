// The map: the RINF network from TripleTrail's vector tiles over OpenStreetMap and
// OpenRailwayMap backgrounds, as in RINF Atlas (rinf-atlas web/src/map.ts @ 46923b5).
// Journey layers are added by the screens that draw them.
import * as maplibregl from 'maplibre-gl';
// MapLibre 6 loads its worker relative to its own module URL, which bundling breaks
// (rinf-atlas web/src/map.ts @ 46923b5).
import workerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?url';
import { isDark, onThemeChange } from '../state/theme';
import { h } from '../ui/dom';
import { FACILITY_LAYER, facilitiesOnMap, facilityLayer, facilitySource } from './facilities-layer';
import { t } from '../i18n';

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
  { id: 'rinf', get label() { return t('map.rinf'); }, layers: ['rinf-sol', 'rinf-op'], visible: true },
  { id: 'orm', label: 'OpenRailwayMap', // i18n-ok: a name
    layers: ['orm'], visible: false },
  { id: 'osm', label: 'OpenStreetMap', // i18n-ok: a name
    layers: ['osm'], visible: true },
  { id: 'facilities', get label() { return t('map.facilities'); }, layers: [FACILITY_LAYER], visible: true },
];
const shown = (id: string) => (TOGGLES.find((x) => x.id === id)!.visible ? ('visible' as const) : ('none' as const));

/** Colours that change with the theme: a dimmed basemap and a lighter network in dark. */
function themed(dark: boolean) {
  return dark
    ? { osm: { 'raster-saturation': -0.5, 'raster-brightness-max': 0.72, 'raster-contrast': 0.1 }, sol: '#8a9bb0', opFill: '#0f1e2e', opStroke: '#c9d6e3' }
    : { osm: { 'raster-saturation': -0.35, 'raster-brightness-max': 1, 'raster-contrast': 0 }, sol: '#4a5868', opFill: '#ffffff', opStroke: '#10273f' };
}

/** Runs fn once the style can take changes. After the first load, 'load' never fires again, so a
 *  style that is busy (layers just removed) is waited for with 'idle'. */
export function whenStyle(map: maplibregl.Map, fn: () => void) {
  if (map.isStyleLoaded()) fn();
  else map.once('idle', fn);
}

export type RRMap = maplibregl.Map & { setEnv(env: string): void };

/** Placeholders for links in attributions: the message is escaped, then the links go in. */
const LINK = '\u0001';
const LINK2 = '\u0002';
const esc = (s: string) => s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');

/** MapLibre's own control labels, from the catalogue. */
const mapLocale = () => ({
  'AttributionControl.ToggleAttribution': t('map.ctl.toggleAttribution'),
  'AttributionControl.MapFeedback': t('map.ctl.mapFeedback'),
  'Map.Title': t('map.ctl.map'),
  'Marker.Title': t('map.ctl.marker'),
  'NavigationControl.ResetBearing': t('map.ctl.resetBearing'),
  'NavigationControl.ZoomIn': t('map.ctl.zoomIn'),
  'NavigationControl.ZoomOut': t('map.ctl.zoomOut'),
  'Popup.Close': t('map.ctl.closePopup'),
});

export function createMap(container: HTMLElement): RRMap {
  const th = themed(isDark());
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
          attribution: esc(t('map.attrOsm', { link: LINK })).replace(LINK, '<a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>'),
        },
        orm: {
          type: 'raster',
          tiles: ['a', 'b', 'c'].map((s) => `https://${s}.tiles.openrailwaymap.org/standard/{z}/{x}/{y}.png`),
          tileSize: 256,
          maxzoom: 19,
          attribution: esc(t('map.attrOrm', { link: LINK })).replace(LINK, '<a href="https://www.openrailwaymap.org/">OpenRailwayMap</a>'),
        },
        rinf: {
          type: 'vector',
          tiles: [NO_TILES],
          minzoom: 0,
          maxzoom: 14,
          attribution: esc(t('map.attrRinf', { era: LINK, tt: LINK2 })).replace(LINK, '<a href="https://www.era.europa.eu/">ERA</a>').replace(LINK2, '<a href="https://github.com/Matdata-eu/tripletrail">TripleTrail</a>'),
        },
        facilities: facilitySource,
      },
      layers: [
        { id: 'osm', type: 'raster', source: 'osm', paint: th.osm, layout: { visibility: shown('osm') } },
        { id: 'orm', type: 'raster', source: 'orm', layout: { visibility: shown('orm') } },
        {
          id: 'rinf-sol', type: 'line', source: 'rinf', 'source-layer': SOL,
          layout: { 'line-cap': 'round', 'line-join': 'round', visibility: shown('rinf') },
          paint: { 'line-color': th.sol, 'line-width': ['interpolate', ['linear'], ['zoom'], 4, 1, 10, 2.5, 15, 4] },
        },
        {
          id: 'rinf-op', type: 'circle', source: 'rinf', 'source-layer': OP, minzoom: 7,
          layout: { visibility: shown('rinf') },
          paint: {
            'circle-color': th.opFill, 'circle-stroke-color': th.opStroke,
            'circle-radius': ['interpolate', ['linear'], ['zoom'], 7, 2, 12, 4.5],
            'circle-stroke-width': ['interpolate', ['linear'], ['zoom'], 7, 0.8, 12, 1.5],
          },
        },
        facilityLayer(shown('facilities')),
      ],
    },
    center: [10, 50],
    zoom: 4,
    attributionControl: { compact: true },
    locale: mapLocale(),
  });
  // No compass on a phone: two fingers turn the map, and the small map keeps its room.
  map.addControl(new maplibregl.NavigationControl({ showCompass: !narrow() }), 'top-right');
  map.addControl(new LayerControl(), 'top-right');
  // MapLibre opens the compact attribution at first; on a phone it stays the "i" button.
  if (narrow()) map.once('load', () => map.getContainer().querySelector('.maplibregl-ctrl-attrib')?.classList.remove('maplibregl-compact-show'));
  onThemeChange((dark) => {
    const c = themed(dark);
    const apply = () => {
      for (const [k, v] of Object.entries(c.osm)) map.setPaintProperty('osm', k as keyof typeof c.osm, v);
      map.setPaintProperty('rinf-sol', 'line-color', c.sol);
      map.setPaintProperty('rinf-op', 'circle-color', c.opFill);
      map.setPaintProperty('rinf-op', 'circle-stroke-color', c.opStroke);
    };
    whenStyle(map, apply);
  });
  let env = '';
  const facilities = facilitiesOnMap(map);
  return Object.assign(map, {
    /** Points the RINF network layers and the handover places at another environment. */
    setEnv(next: string) {
      if (next === env) return;
      env = next;
      facilities.setEnv(env);
      const apply = () => (map.getSource('rinf') as maplibregl.VectorTileSource).setTiles([env ? networkTilesUrl(env) : NO_TILES]);
      whenStyle(map, apply);
    },
  });
}

/** A phone-sized map (#339): the layer list starts folded and the attribution as its "i" button,
 *  so the small map is not covered by its own controls. */
const narrow = () => matchMedia('(max-width: 720px)').matches;

/** Checkboxes for the base layers; a real <fieldset>, so it works with the keyboard. Folds away
 *  under its "Layers" summary, folded from the start on a phone. */
class LayerControl implements maplibregl.IControl {
  private el?: HTMLElement;
  onAdd(map: maplibregl.Map): HTMLElement {
    this.el = h('details', { class: 'maplibregl-ctrl maplibregl-ctrl-group layer-ctrl', open: !narrow() },
      h('summary', {}, t('map.layers')),
      h('fieldset', {},
      h('legend', { class: 'sr-only' }, t('map.layers')),
      ...TOGGLES.map((tg) => {
        const box = h('input', { type: 'checkbox', id: `layer-${tg.id}` }) as HTMLInputElement;
        box.checked = tg.visible;
        box.addEventListener('change', () => {
          for (const id of tg.layers) map.setLayoutProperty(id, 'visibility', box.checked ? 'visible' : 'none');
        });
        return h('label', { for: `layer-${tg.id}` }, box, ' ', tg.id === 'orm' || tg.id === 'osm' ? h('span', { translate: 'no' }, tg.label) : tg.label);
      })),
    );
    return this.el;
  }
  onRemove(): void {
    this.el?.remove();
  }
}
