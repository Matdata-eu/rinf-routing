// The map: OpenStreetMap base with the OpenRailwayMap overlay, as in RINF Atlas
// (rinf-atlas web/src/map.ts @ 46923b5). Journey layers are added by the screens that draw them.
import * as maplibregl from 'maplibre-gl';
// MapLibre 6 loads its worker relative to its own module URL, which bundling breaks
// (rinf-atlas web/src/map.ts @ 46923b5).
import workerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?url';
import { h } from './ui/dom';

maplibregl.setWorkerUrl(workerUrl);

export interface BaseLayer {
  id: 'osm' | 'orm';
  label: string;
  visible: boolean;
}

export const BASE_LAYERS: BaseLayer[] = [
  { id: 'osm', label: 'OpenStreetMap', visible: true },
  { id: 'orm', label: 'OpenRailwayMap', visible: true },
];

export function createMap(container: HTMLElement): maplibregl.Map {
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
      },
      layers: BASE_LAYERS.map((l) => ({ id: l.id, type: 'raster' as const, source: l.id, layout: { visibility: l.visible ? ('visible' as const) : ('none' as const) } })),
    },
    center: [10, 50],
    zoom: 4,
    attributionControl: { compact: true },
  });
  map.addControl(new maplibregl.NavigationControl(), 'top-right');
  map.addControl(new LayerControl(), 'top-right');
  return map;
}

/** Checkboxes for the base layers; a real <fieldset>, so it works with the keyboard. */
class LayerControl implements maplibregl.IControl {
  private el?: HTMLElement;
  onAdd(map: maplibregl.Map): HTMLElement {
    this.el = h('fieldset', { class: 'maplibregl-ctrl maplibregl-ctrl-group layer-ctrl' },
      h('legend', {}, 'Layers'),
      ...BASE_LAYERS.map((l) => {
        const box = h('input', { type: 'checkbox', id: `layer-${l.id}` }) as HTMLInputElement;
        box.checked = l.visible;
        box.addEventListener('change', () => map.setLayoutProperty(l.id, 'visibility', box.checked ? 'visible' : 'none'));
        return h('label', { for: `layer-${l.id}` }, box, ` ${l.label}`);
      }),
    );
    return this.el;
  }
  onRemove(): void {
    this.el?.remove();
  }
}
