// The network coloured by outcome level (Network view, #159): every edge in the view with the
// level the chosen train reaches on it (POST /api/network/levels, #158), in the plan colours with
// the darker edge and the casing (#68). Level B and unknown edges are dashed.
import type * as maplibregl from 'maplibre-gl';
import type { Level, NetworkLevels } from '../api/types';
import { isDark, offThemeChange, onThemeChange } from '../state/theme';
import { LEVEL_ORDER, LEVELS } from '../ui/levels';
import { whenStyle } from './style';

/** A level, or 'unknown' for an edge without a track to check. */
export type NetLevel = Level | 'unknown';
export const NET_LEVELS: NetLevel[] = [...LEVEL_ORDER, 'unknown'];

const UNKNOWN = { colour: '#9aa5b1', edge: '#5b6672' };
const key = ['coalesce', ['get', 'level'], 'unknown'] as unknown as maplibregl.ExpressionSpecification;
const colour = ['match', key, ...LEVEL_ORDER.flatMap((l) => [l, LEVELS[l].colour]), UNKNOWN.colour] as unknown as maplibregl.ExpressionSpecification;
const edge = ['match', key, ...LEVEL_ORDER.flatMap((l) => [l, LEVELS[l].edge]), UNKNOWN.edge] as unknown as maplibregl.ExpressionSpecification;
const casing = () => (isDark() ? '#0d1b29' : '#ffffff');
const LAYERS = ['net-hl', 'net-casing', 'net-edge', 'net-line', 'net-line-dash'];
const width = (base: number) => ['interpolate', ['linear'], ['zoom'], 5, base * 0.45, 9, base * 0.8, 13, base] as unknown as maplibregl.ExpressionSpecification;

export function showLevels(map: maplibregl.Map, onPick: (f: maplibregl.MapGeoJSONFeature | null, at: maplibregl.LngLat) => void) {
  let shown = new Set<NetLevel>(NET_LEVELS);
  const filter = (extra?: unknown[]) => ['all', ['in', key, ['literal', [...shown]]], ...(extra ? [extra] : [])] as unknown as maplibregl.FilterSpecification;
  const add = () => {
    if (map.getSource('net-levels')) return;
    map.addSource('net-levels', { type: 'geojson', data: { type: 'FeatureCollection', features: [] }, promoteId: 'id' });
    map.addSource('net-hl', { type: 'geojson', data: { type: 'FeatureCollection', features: [] } });
    map.addLayer({ id: 'net-hl', type: 'line', source: 'net-hl', layout: { 'line-cap': 'round', 'line-join': 'round' }, paint: { 'line-color': '#f5b700', 'line-width': width(20), 'line-opacity': 0.95 } });
    map.addLayer({ id: 'net-casing', type: 'line', source: 'net-levels', layout: { 'line-cap': 'round', 'line-join': 'round' }, paint: { 'line-color': casing(), 'line-width': width(10) } });
    map.addLayer({ id: 'net-edge', type: 'line', source: 'net-levels', layout: { 'line-cap': 'round', 'line-join': 'round' }, paint: { 'line-color': edge, 'line-width': width(7) } });
    map.addLayer({ id: 'net-line', type: 'line', source: 'net-levels', filter: filter(['!', ['in', key, ['literal', ['B', 'unknown']]]]), layout: { 'line-cap': 'round', 'line-join': 'round' }, paint: { 'line-color': colour, 'line-width': width(4) } });
    map.addLayer({ id: 'net-line-dash', type: 'line', source: 'net-levels', filter: filter(['in', key, ['literal', ['B', 'unknown']]]), layout: { 'line-join': 'round' }, paint: { 'line-color': colour, 'line-width': width(4), 'line-dasharray': [1.2, 0.8] } });
    apply();
  };
  const apply = () => {
    if (!map.getLayer('net-line')) return;
    map.setFilter('net-casing', filter());
    map.setFilter('net-edge', filter());
    map.setFilter('net-line', filter(['!', ['in', key, ['literal', ['B', 'unknown']]]]));
    map.setFilter('net-line-dash', filter(['in', key, ['literal', ['B', 'unknown']]]));
  };
  whenStyle(map, add);
  const onTheme = () => { if (map.getLayer('net-casing')) map.setPaintProperty('net-casing', 'line-color', casing()); };
  onThemeChange(onTheme);
  const click = (ev: maplibregl.MapMouseEvent) => {
    const hit = map.getLayer('net-edge') ? map.queryRenderedFeatures([[ev.point.x - 6, ev.point.y - 6], [ev.point.x + 6, ev.point.y + 6]], { layers: ['net-edge'] }) : [];
    onPick(hit[0] ?? null, ev.lngLat);
  };
  const enter = () => { map.getCanvas().style.cursor = 'pointer'; };
  const leave = () => { map.getCanvas().style.cursor = ''; };
  map.on('click', click);
  map.on('mouseenter', 'net-edge', enter);
  map.on('mouseleave', 'net-edge', leave);

  return {
    set(fc: NetworkLevels) {
      // MapLibre keeps only numeric feature ids: the edge IRI goes into the properties too.
      const data: GeoJSON.FeatureCollection = { type: 'FeatureCollection', features: fc.features.map((f) => ({ ...f, type: 'Feature', properties: { ...f.properties, id: f.id } }) as GeoJSON.Feature) };
      whenStyle(map, () => { add(); (map.getSource('net-levels') as maplibregl.GeoJSONSource | undefined)?.setData(data); });
    },
    filter(levels: Set<NetLevel>) { shown = new Set(levels); apply(); },
    mark(g: GeoJSON.Geometry | null) {
      (map.getSource('net-hl') as maplibregl.GeoJSONSource | undefined)?.setData({ type: 'FeatureCollection', features: g ? [{ type: 'Feature', properties: {}, geometry: g }] : [] });
    },
    remove() {
      offThemeChange(onTheme);
      map.off('click', click);
      map.off('mouseenter', 'net-edge', enter);
      map.off('mouseleave', 'net-edge', leave);
      leave();
      for (const id of LAYERS) if (map.getLayer(id)) map.removeLayer(id);
      for (const id of ['net-levels', 'net-hl']) if (map.getSource(id)) map.removeSource(id);
    },
  };
}
