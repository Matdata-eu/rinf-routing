// The map before MapLibre has loaded (#400). The side panel draws at once, on this stand-in, and
// MapLibre loads alongside. Like the stand-in without WebGL (no-map.ts, #328) every method works and
// answers "nothing there yet"; unlike it, what screens ask of the map (sources, layers, listeners,
// a view to fit) is kept and done on the real map, in the same order, once that exists. From then
// on the stand-in passes everything straight to the real map, so screens keep the object they got.
import type { RRMap } from './index';
import type * as maplibregl from 'maplibre-gl';
import { loadMapLib, mapLibIfLoaded } from './lib';

type Call = { key: PropertyKey; args: unknown[] };
const PENDING = Symbol('pending');

interface Pending {
  [PENDING]: true;
  real: RRMap | null;
  queue: Call[];
  after: ((m: RRMap) => void)[];
}

const state = new WeakMap<object, Pending>();

/** True while the map is the stand-in that waits for MapLibre. */
export const isPending = (map: unknown): boolean => {
  const s = map ? state.get(map as object) : undefined;
  return !!s && !s.real;
};

/** Runs fn with the real map: now if there is one, else once it is there. Not on a map without WebGL. */
const isNoMapReal = (m: unknown) => !!(m as { noMap?: boolean }).noMap;

export function afterMap(map: unknown, fn: (m: RRMap) => void): void {
  const s = map ? state.get(map as object) : undefined;
  if (!s) { if (!(map as { noMap?: boolean })?.noMap) fn(map as RRMap); return; }
  if (s.real) { if (!isNoMapReal(s.real)) fn(s.real); } else s.after.push(fn);
}

/** A stand-in for the map, drawn into `container` once `attach` hands it the real one. */
export function pendingMap(container: HTMLElement): { map: RRMap; attach(real: RRMap): void } {
  const s: Pending = { [PENDING]: true, real: null, queue: [], after: [] };
  // MapLibre's container class from the start: what screens put on the map (legend, route strip) is
  // laid out as it will be on the real map, so nothing moves when it arrives.
  container.classList.add('maplibregl-map');
  const canvas = document.createElement('canvas');
  // Answers while waiting: nothing drawn yet. Methods not listed are kept for the real map and
  // return the stand-in, so chained calls work.
  const now: Record<PropertyKey, (...a: unknown[]) => unknown> = {
    getContainer: () => container,
    getCanvas: () => canvas,
    getSource: () => undefined,
    getLayer: () => undefined,
    getStyle: () => undefined,
    hasImage: () => false,
    queryRenderedFeatures: () => [],
    getZoom: () => 0,
    isStyleLoaded: () => false,
    loaded: () => false,
    areTilesLoaded: () => false,
    getBounds: () => undefined,
    getCenter: () => undefined,
  };
  const map = new Proxy({} as RRMap, {
    get(_, key) {
      if (s.real) {
        const v = (s.real as unknown as Record<PropertyKey, unknown>)[key];
        return typeof v === 'function' ? (v as (...a: unknown[]) => unknown).bind(s.real) : v;
      }
      // Not a thenable (`await map` would never settle) and no symbol methods.
      if (key === 'then' || typeof key === 'symbol') return undefined;
      if (key in now) return now[key];
      if (key === 'noMap') return undefined; // a map is coming: not the stand-in without WebGL
      return (...args: unknown[]) => { s.queue.push({ key, args }); return map; };
    },
  });
  state.set(map, s);
  return {
    map,
    attach(real) {
      s.real = real;
      for (const { key, args } of s.queue.splice(0)) {
        (real as unknown as Record<PropertyKey, (...a: unknown[]) => unknown>)[key as string](...args);
      }
      // MapLibre failed to load and the no-WebGL map stands in: nothing to draw on (#400 review).
      const after = s.after.splice(0);
      if (!isNoMapReal(real)) for (const fn of after) fn(real);
    },
  };
}

/** A marker on the map: placed now on a real map, once the map is there on the stand-in, and never
 *  without WebGL. remove() works in every case. */
export function addMarker(map: maplibregl.Map, make: (lib: typeof maplibregl) => maplibregl.Marker): { remove(): void } {
  let m: maplibregl.Marker | null = null;
  let gone = false;
  afterMap(map, (real) => {
    const place = (lib: typeof maplibregl) => { if (!gone) m = make(lib).addTo(real); };
    const lib = mapLibIfLoaded();
    if (lib) place(lib); else void loadMapLib().then(place);
  });
  return { remove() { gone = true; m?.remove(); m = null; } };
}
