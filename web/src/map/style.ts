import type * as maplibregl from 'maplibre-gl';

/** TripleTrail collections drawn as the RINF network; each is a source layer of the tiles. */
export const SOL = 'section-of-line';
export const OP = 'operational-point';

/** Runs fn once the style can take changes. After the first load, 'load' never fires again, so a
 *  style that is busy (layers just removed) is waited for with 'idle'. */
export function whenStyle(map: maplibregl.Map, fn: () => void) {
  if (map.isStyleLoaded()) fn();
  else map.once('idle', fn);
}
