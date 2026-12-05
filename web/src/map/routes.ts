// Plans on the map: every segment coloured by its outcome level, with a dashed line for B and the
// level's icon at the segment's middle, so colour is never the only carrier (ADR 0004).
import * as maplibregl from 'maplibre-gl';
import type { Level, Plan } from '../api/types';
import { whenStyle } from './index';
import { isDark, offThemeChange, onThemeChange } from '../state/theme';
import { LEVEL_ICON, LEVEL_ORDER, LEVELS } from '../ui/levels';
import { HANDOVER_TEXT, handoverPoint, handoverText, isStagedPlan, legColour } from '../ui/legs';
import type { HandoverKind } from '../api/types';

type Pos = [number, number];
const R = 6371;
const rad = (d: number) => (d * Math.PI) / 180;
function dist([lo1, la1]: Pos, [lo2, la2]: Pos): number {
  const a = Math.sin(rad(la2 - la1) / 2) ** 2 + Math.cos(rad(la1)) * Math.cos(rad(la2)) * Math.sin(rad(lo2 - lo1) / 2) ** 2;
  return 2 * R * Math.asin(Math.sqrt(a));
}

/** The part of a line between two fractions of its length (0..1). */
export function sliceLine(coords: Pos[], f0: number, f1: number): Pos[] {
  const cum = [0];
  for (let i = 1; i < coords.length; i++) cum.push(cum[i - 1] + dist(coords[i - 1], coords[i]));
  const total = cum.at(-1)!;
  const at = (d: number): Pos => {
    const i = Math.max(1, cum.findIndex((c) => c >= d));
    const t = cum[i] === cum[i - 1] ? 0 : (d - cum[i - 1]) / (cum[i] - cum[i - 1]);
    return [coords[i - 1][0] + t * (coords[i][0] - coords[i - 1][0]), coords[i - 1][1] + t * (coords[i][1] - coords[i - 1][1])];
  };
  const d0 = f0 * total, d1 = f1 * total;
  return [at(d0), ...coords.filter((_, i) => cum[i] > d0 && cum[i] < d1), at(d1)];
}

export function lines(geom: Record<string, unknown> | null | undefined): Pos[] {
  if (!geom) return [];
  if (geom.type === 'LineString') return geom.coordinates as Pos[];
  if (geom.type === 'MultiLineString') return (geom.coordinates as Pos[][]).flat();
  return [];
}

/** One feature per segment, sliced from its leg's geometry by kilometre; and one icon point per segment. */
export function planFeatures(plans: Plan[]) {
  const segs: GeoJSON.Feature<GeoJSON.LineString>[] = [];
  const icons: GeoJSON.Feature<GeoJSON.Point>[] = [];
  for (const p of plans) {
    for (const leg of p.legs) {
      const coords = lines(leg.geometry);
      if (coords.length < 2 || !leg.length_km) continue;
      const start = leg.segments[0]?.from_km ?? 0;
      for (const s of leg.segments) {
        const part = sliceLine(coords, (s.from_km - start) / leg.length_km, (s.to_km - start) / leg.length_km);
        const props = { plan: p.id, level: s.level, rank: LEVEL_ORDER.indexOf(s.level) };
        segs.push({ type: 'Feature', properties: props, geometry: { type: 'LineString', coordinates: part } });
        if (s.level !== 'A') icons.push({ type: 'Feature', properties: props, geometry: { type: 'Point', coordinates: sliceLine(part, 0.5, 0.5)[0] } });
      }
    }
  }
  // Staged plans: a band in the leg's colour under each leg, and a marker at each handover.
  const legs: GeoJSON.Feature<GeoJSON.LineString>[] = [];
  const handovers: GeoJSON.Feature<GeoJSON.Point>[] = [];
  for (const p of plans.filter(isStagedPlan)) {
    p.legs.forEach((leg, i) => {
      const coords = lines(leg.geometry);
      if (coords.length > 1) legs.push({ type: 'Feature', properties: { plan: p.id, leg: i, colour: legColour(i) }, geometry: { type: 'LineString', coordinates: coords } });
    });
    const end = (i: number) => (lines(p.legs[i]?.geometry).at(-1) as Pos | undefined) ?? null;
    for (const ho of p.handovers ?? []) {
      const at = handoverPoint(ho, end);
      if (at) handovers.push({ type: 'Feature', properties: { plan: p.id, kind: ho.kind, text: handoverText(ho) }, geometry: { type: 'Point', coordinates: at } });
    }
  }
  return {
    segs: { type: 'FeatureCollection' as const, features: segs },
    icons: { type: 'FeatureCollection' as const, features: icons },
    legs: { type: 'FeatureCollection' as const, features: legs },
    handovers: { type: 'FeatureCollection' as const, features: handovers },
  };
}

/** A handover marker: a dark rounded square with the kind's letter. */
function handoverImage(k: HandoverKind): ImageData {
  const px = 2, size = 24 * px;
  const c = document.createElement('canvas');
  c.width = c.height = size;
  const g = c.getContext('2d')!;
  g.fillStyle = '#10273f';
  g.strokeStyle = '#ffffff';
  g.lineWidth = 2 * px;
  g.beginPath();
  g.roundRect(px, px, size - 2 * px, size - 2 * px, 5 * px);
  g.fill();
  g.stroke();
  g.fillStyle = '#ffffff';
  g.font = `bold ${14 * px}px system-ui, sans-serif`; // i18n-ok: a canvas font
  g.textAlign = 'center';
  g.textBaseline = 'middle';
  g.fillText(HANDOVER_TEXT[k].letter, size / 2, size / 2 + px);
  return g.getImageData(0, 0, size, size);
}

function iconImage(l: Level): ImageData {
  const px = 2, size = 22 * px;
  const c = document.createElement('canvas');
  c.width = c.height = size;
  const g = c.getContext('2d')!;
  g.fillStyle = '#fff';
  g.strokeStyle = LEVELS[l].colour;
  g.lineWidth = 2 * px;
  g.beginPath();
  g.arc(size / 2, size / 2, size / 2 - px, 0, Math.PI * 2);
  g.fill();
  g.stroke();
  g.translate(3 * px, 3 * px);
  g.scale(px, px);
  g.strokeStyle = '#10273f';
  g.lineWidth = 1.8;
  g.lineCap = g.lineJoin = 'round';
  g.stroke(new Path2D(LEVEL_ICON[l]));
  return g.getImageData(0, 0, size, size);
}

/** Under each route: a 1.5 px halo in the map's background colour (white on the light map), then
 *  a 2 px outline in a darker shade of the level's colour (#68), then the 5 px line. */
const casing = () => (isDark() ? '#0d1b29' : '#ffffff');

/** The line of a plan between two kilometre points (the leg that holds them). */
export function segmentLine(p: Plan, fromKm: number, toKm: number): Pos[] {
  for (const leg of p.legs) {
    const coords = lines(leg.geometry);
    const start = leg.segments[0]?.from_km ?? 0;
    if (coords.length < 2 || !leg.length_km || fromKm < start - 1e-6 || toKm > start + leg.length_km + 1e-6) continue;
    return sliceLine(coords, (fromKm - start) / leg.length_km, (toKm - start) / leg.length_km);
  }
  return [];
}

const LAYERS = ['plan-leg', 'plan-handover', 'plan-hl', 'plan-casing', 'plan-edge', 'plan-line', 'plan-line-b', 'plan-icon'];
const edge = ['match', ['get', 'level'], ...LEVEL_ORDER.flatMap((l) => [l, LEVELS[l].edge]), '#444'] as unknown as maplibregl.ExpressionSpecification;
const colour = ['match', ['get', 'level'], ...LEVEL_ORDER.flatMap((l) => [l, LEVELS[l].colour]), '#888'] as unknown as maplibregl.ExpressionSpecification;

/** Draws plans and keeps one selected (the others fade). Returns a handle to change them. */
export function showPlans(map: maplibregl.Map) {
  const stripHeight = () => (map.getContainer().querySelector<HTMLElement>('.route-strip')?.offsetHeight ?? 0) + (map.getContainer().querySelector('.route-strip') ? 30 : 0);
  const opacity = (sel: string | null, on: number, off: number) => (sel ? (['case', ['==', ['get', 'plan'], sel], on, off] as maplibregl.ExpressionSpecification) : on);
  const add = () => {
    if (map.getSource('plans')) return;
    for (const l of LEVEL_ORDER) if (!map.hasImage(`lv-${l}`)) map.addImage(`lv-${l}`, iconImage(l), { pixelRatio: 2 });
    map.addSource('plans', { type: 'geojson', data: { type: 'FeatureCollection', features: [] } });
    map.addSource('plan-icons', { type: 'geojson', data: { type: 'FeatureCollection', features: [] } });
    const sort = ['get', 'rank'] as maplibregl.ExpressionSpecification;
    map.addSource('plan-hl', { type: 'geojson', data: { type: 'FeatureCollection', features: [] } });
    map.addSource('plan-legs', { type: 'geojson', data: { type: 'FeatureCollection', features: [] } });
    map.addSource('plan-handovers', { type: 'geojson', data: { type: 'FeatureCollection', features: [] } });
    for (const k of Object.keys(HANDOVER_TEXT) as HandoverKind[]) if (!map.hasImage(`ho-${k}`)) map.addImage(`ho-${k}`, handoverImage(k), { pixelRatio: 2 });
    // A staged plan's legs: a wide band in each leg's colour under the level-coloured line.
    map.addLayer({ id: 'plan-leg', type: 'line', source: 'plan-legs', layout: { 'line-cap': 'butt', 'line-join': 'round' }, paint: { 'line-color': ['get', 'colour'], 'line-width': 20, 'line-opacity': 0 } });
    // The segment a finding is about: a wide signal-amber band under the route.
    map.addLayer({ id: 'plan-hl', type: 'line', source: 'plan-hl', layout: { 'line-cap': 'round', 'line-join': 'round' }, paint: { 'line-color': '#f5b700', 'line-width': 17, 'line-opacity': 0.9 } });
    map.addLayer({ id: 'plan-casing', type: 'line', source: 'plans', layout: { 'line-cap': 'round', 'line-join': 'round', 'line-sort-key': sort }, paint: { 'line-color': casing(), 'line-width': 12 } });
    map.addLayer({ id: 'plan-edge', type: 'line', source: 'plans', layout: { 'line-cap': 'round', 'line-join': 'round', 'line-sort-key': sort }, paint: { 'line-color': edge, 'line-width': 9 } });
    map.addLayer({ id: 'plan-line', type: 'line', source: 'plans', filter: ['!=', ['get', 'level'], 'B'], layout: { 'line-cap': 'round', 'line-join': 'round', 'line-sort-key': sort }, paint: { 'line-color': colour, 'line-width': 5 } });
    map.addLayer({ id: 'plan-line-b', type: 'line', source: 'plans', filter: ['==', ['get', 'level'], 'B'], layout: { 'line-join': 'round' }, paint: { 'line-color': colour, 'line-width': 5, 'line-dasharray': [1.2, 0.8] } });
    map.addLayer({ id: 'plan-icon', type: 'symbol', source: 'plan-icons', layout: { 'icon-image': ['concat', 'lv-', ['get', 'level']], 'icon-allow-overlap': true, 'symbol-sort-key': sort } });
    map.addLayer({ id: 'plan-handover', type: 'symbol', source: 'plan-handovers', layout: { 'icon-image': ['concat', 'ho-', ['get', 'kind']], 'icon-allow-overlap': true, 'icon-ignore-placement': true }, paint: { 'icon-opacity': 0 } });
  };
  whenStyle(map, add);
  const onTheme = () => { if (map.getLayer('plan-casing')) map.setPaintProperty('plan-casing', 'line-color', casing()); };
  onThemeChange(onTheme);
  let marked = false;
  const ready = () => (map.getSource('plans') ? Promise.resolve() : new Promise<void>((r) => map.once('idle', () => r())));

  return {
    async set(plans: Plan[], selected: string | null) {
      await ready();
      if (!map.getSource('plans')) return; // removed while waiting
      const f = planFeatures(plans);
      (map.getSource('plans') as maplibregl.GeoJSONSource).setData(f.segs);
      (map.getSource('plan-icons') as maplibregl.GeoJSONSource).setData(f.icons);
      (map.getSource('plan-legs') as maplibregl.GeoJSONSource).setData(f.legs);
      (map.getSource('plan-handovers') as maplibregl.GeoJSONSource).setData(f.handovers);
      map.getContainer().dataset.handovers = String(f.handovers.features.length); // for tests
      this.select(selected);
    },
    select(sel: string | null) {
      if (!map.getLayer('plan-line')) return;
      map.setPaintProperty('plan-casing', 'line-opacity', opacity(sel, 1, 0.15));
      map.setPaintProperty('plan-edge', 'line-opacity', opacity(sel, 1, 0.22));
      map.setPaintProperty('plan-line', 'line-opacity', opacity(sel, 1, 0.22));
      map.setPaintProperty('plan-line-b', 'line-opacity', opacity(sel, 1, 0.22));
      map.setPaintProperty('plan-icon', 'icon-opacity', opacity(sel, 1, 0));
      // Leg bands and handovers only for the selected plan: on all of them they would cover the map.
      const only = (on: number) => (sel ? (['case', ['==', ['get', 'plan'], sel], on, 0] as maplibregl.ExpressionSpecification) : 0);
      map.setPaintProperty('plan-leg', 'line-opacity', only(0.55));
      map.setPaintProperty('plan-handover', 'icon-opacity', only(1));
    },
    fit(plans: Plan[]) {
      if (marked) return; // a marked segment keeps the view it asked for
      const pts = plans.flatMap((p) => p.legs.flatMap((l) => lines(l.geometry)));
      if (!pts.length) return;
      const b = pts.reduce((bb, c) => bb.extend(c), new maplibregl.LngLatBounds(pts[0], pts[0]));
      // Keep the routes clear of the level legend at the bottom left on wide maps.
      const wide = map.getContainer().clientWidth > 700;
      // ... and above the strip along the route, when Plan detail shows it.
      const below = stripHeight();
      map.fitBounds(b, { padding: wide ? { top: 50, right: 190, bottom: 50 + below, left: 360 } : { top: 40, right: 40, bottom: 40 + below, left: 40 }, duration: 0 });
    },
    /** Marks part of a plan by kilometre, and zooms to it unless `zoom` is false (pointing along
     *  the strip only marks); null clears the mark. */
    async highlight(plan: Plan | null, fromKm = 0, toKm = 0, { zoom = true } = {}) {
      await ready();
      if (!map.getSource('plan-hl')) return; // removed while waiting
      const part = plan ? segmentLine(plan, fromKm, toKm) : [];
      if (zoom || !part.length) marked = part.length > 1;
      map.getContainer().dataset.marked = part.length > 1 ? `${fromKm}-${toKm}` : ''; // what is marked, for tests and styles
      (map.getSource('plan-hl') as maplibregl.GeoJSONSource).setData({ type: 'FeatureCollection', features: part.length > 1 ? [{ type: 'Feature', properties: {}, geometry: { type: 'LineString', coordinates: part } }] : [] });
      if (zoom && part.length > 1) {
        const b = part.reduce((bb, c) => bb.extend(c), new maplibregl.LngLatBounds(part[0], part[0]));
        map.fitBounds(b, { padding: { top: 80, right: 80, left: 80, bottom: 80 + stripHeight() }, maxZoom: 11, duration: 0 });
      }
    },
    remove() {
      offThemeChange(onTheme);
      for (const id of LAYERS) if (map.getLayer(id)) map.removeLayer(id);
      for (const id of ['plans', 'plan-icons', 'plan-hl', 'plan-legs', 'plan-handovers']) if (map.getSource(id)) map.removeSource(id);
    },
  };
}
