// Sections of line on today's shortest route that are gone on the plan's date (#297,
// JourneyResponse.closed_today): drawn from the RINF tiles, found by their `iri` property, as a
// dashed line. Tracks have no line of their own in the tiles; the list names them.
import type * as maplibregl from 'maplibre-gl';
import { SOL, whenStyle } from './index';

const LAYER = 'closed-today';

export function showClosed(map: maplibregl.Map, iris: string[]): () => void {
  if (!iris.length) return () => undefined;
  let on = true;
  whenStyle(map, () => {
    if (!on) return;
    if (map.getLayer(LAYER)) map.removeLayer(LAYER);
    map.addLayer({
      id: LAYER, type: 'line', source: 'rinf', 'source-layer': SOL,
      filter: ['in', ['get', 'iri'], ['literal', iris]],
      layout: { 'line-cap': 'butt', 'line-join': 'round' },
      paint: { 'line-color': '#b42318', 'line-width': 4, 'line-dasharray': [1.5, 1.2] },
    });
  });
  map.getContainer().dataset.closed = String(iris.length);
  return () => {
    on = false;
    if (map.getLayer(LAYER)) map.removeLayer(LAYER);
    delete map.getContainer().dataset.closed;
  };
}
