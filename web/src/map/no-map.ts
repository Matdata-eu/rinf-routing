// The app without a map (#328): a browser without WebGL (blocked GPU, some remote desktops)
// cannot draw MapLibre's map. The panel screens still work: this stands in for the map,
// does nothing, and the map area says why it is empty.
import * as maplibregl from 'maplibre-gl';
import type { RRMap } from './index';
import { h } from '../ui/dom';
import { t } from '../i18n';

/** Whether this browser gives a WebGL 2 context, which MapLibre needs. */
export function hasWebGL2(): boolean {
  try {
    return !!document.createElement('canvas').getContext('webgl2');
  } catch {
    return false;
  }
}

/** True for the stand-in: screens that only work on the map say so instead. */
export const isNoMap = (map: unknown) => !!(map as { noMap?: boolean })?.noMap;

/** Puts a marker on the map; without a map it stays off (a Marker needs the map's transform). */
export function addMarker(map: maplibregl.Map, m: maplibregl.Marker): maplibregl.Marker {
  return isNoMap(map) ? m : m.addTo(map);
}

export function noMap(container: HTMLElement): RRMap {
  container.classList.add('no-map');
  container.replaceChildren(h('div', { class: 'no-map-note', role: 'status' }, h('b', {}, t('map.none')), ' ', t('map.noneHelp')));
  const canvas = document.createElement('canvas');
  const world = new maplibregl.LngLatBounds([-180, -85], [180, 85]);
  const fixed: Record<PropertyKey, unknown> = {
    noMap: true,
    getContainer: () => container,
    getCanvas: () => canvas,
    getSource: () => undefined,
    getLayer: () => undefined,
    hasImage: () => false,
    queryRenderedFeatures: () => [],
    getBounds: () => world,
    getZoom: () => 0,
    isStyleLoaded: () => false,
    loaded: () => false,
    areTilesLoaded: () => false,
  };
  // Every other method (on, once, addLayer, fitBounds, setEnv, ...) does nothing; events never fire.
  const proxy: RRMap = new Proxy({} as RRMap, {
    // Not a thenable (`await map` would never settle) and no symbol methods (iterator, toPrimitive).
    get: (_, key) => (key in fixed ? fixed[key] : key === 'then' || typeof key === 'symbol' ? undefined : () => proxy),
  });
  return proxy;
}
