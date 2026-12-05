// MapLibre is loaded on its own, after the side panel has drawn (#400): it is about 300 kB of the
// first page's JavaScript, and the panel does not need it. Modules that the first screen loads use
// `import type` for MapLibre and reach its classes through `ml()`, which only code that runs on a
// real map calls. Plain helpers below need no MapLibre at all.
import type * as maplibregl from 'maplibre-gl';
import type { LngLatBoundsLike, LngLatLike } from 'maplibre-gl';

type MapLib = typeof maplibregl;
let lib: MapLib | null = null;

/** Loads MapLibre (once). */
export async function loadMapLib(): Promise<MapLib> {
  lib ??= await import('maplibre-gl');
  return lib;
}

/** MapLibre if it has loaded, else null. */
export const mapLibIfLoaded = (): MapLib | null => lib;

/** MapLibre, once loaded: only for code that runs on a real map. */
export function ml(): MapLib {
  if (!lib) throw new Error("MapLibre is not loaded yet"); // i18n-ok: a programming error
  return lib;
}

/** The bounds of some points, as [[west, south], [east, north]], without MapLibre. */
export function boundsOf(pts: [number, number][]): LngLatBoundsLike {
  let [w, s] = pts[0];
  let [e, n] = pts[0];
  for (const [x, y] of pts) { w = Math.min(w, x); e = Math.max(e, x); s = Math.min(s, y); n = Math.max(n, y); }
  return [[w, s], [e, n]];
}

export type { LngLatLike };
