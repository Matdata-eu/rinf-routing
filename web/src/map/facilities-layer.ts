// Handover places on the map (#216, ADR 0015): the curated facilities of the environment
// (GET /api/facilities) and the user's own (rr.facilities). Curated ones are filled squares,
// the user's are outlined, and a click names the place and what can happen there.
import type * as maplibregl from 'maplibre-gl';
import { ml } from './lib';
import { api, PlannerError, type Facility } from '../api/client';
import { displayName } from '../state/journey';
import { CHANGED, FACILITY_KINDS, savedFacilities } from '../state/facilities';
import { h } from '../ui/dom';
import { t } from '../i18n';

export const FACILITY_LAYER = 'facility-icon';
const SOURCE = 'facilities';

/** The style entries, added with the base style so the layer toggle always finds them. */
export const facilitySource = { type: 'geojson' as const, data: { type: 'FeatureCollection' as const, features: [] } };
export const facilityLayer = (visibility: 'visible' | 'none'): maplibregl.LayerSpecification => ({
  id: FACILITY_LAYER, type: 'symbol', source: SOURCE, minzoom: 4,
  layout: { 'icon-image': ['concat', 'fac-', ['get', 'source']], 'icon-allow-overlap': true, 'icon-size': ['interpolate', ['linear'], ['zoom'], 4, 0.8, 9, 1.1], visibility },
});

function image(filled: boolean): ImageData {
  const px = 2, size = 20 * px;
  const c = document.createElement('canvas');
  c.width = c.height = size;
  const g = c.getContext('2d')!;
  // A white halo, so the mark reads on the dark map too.
  g.fillStyle = '#ffffff';
  g.beginPath();
  g.roundRect(0, 0, size, size, 5 * px);
  g.fill();
  g.lineWidth = 2.5 * px;
  g.strokeStyle = '#10273f';
  g.fillStyle = filled ? '#10273f' : '#ffffff';
  g.beginPath();
  g.roundRect(2 * px, 2 * px, size - 4 * px, size - 4 * px, 3 * px);
  g.fill();
  g.stroke();
  // Two arrows passing each other: a handover.
  g.strokeStyle = filled ? '#ffffff' : '#10273f';
  g.lineWidth = 1.6 * px;
  g.lineCap = g.lineJoin = 'round';
  const s = (x: number) => x * px;
  g.beginPath();
  g.moveTo(s(6), s(8)); g.lineTo(s(14), s(8)); g.moveTo(s(11.5), s(5.5)); g.lineTo(s(14), s(8)); g.lineTo(s(11.5), s(10.5));
  g.moveTo(s(14), s(12.5)); g.lineTo(s(6), s(12.5)); g.moveTo(s(8.5), s(10)); g.lineTo(s(6), s(12.5)); g.lineTo(s(8.5), s(15));
  g.stroke();
  return g.getImageData(0, 0, size, size);
}

const kindsText = (f: Facility) => f.kinds.map((k) => FACILITY_KINDS.find((x) => x.kind === k)?.label ?? k).join(', ');

function features(curated: Facility[], mine: Facility[]): GeoJSON.FeatureCollection<GeoJSON.Point> {
  const out: GeoJSON.Feature<GeoJSON.Point>[] = [];
  for (const [list, source] of [[curated, 'curated'], [mine, 'user']] as const) {
    for (const f of list) {
      const lon = f.place?.lon, lat = f.place?.lat;
      if (lon == null || lat == null) continue;
      out.push({ type: 'Feature', properties: { source, label: f.label, kinds: kindsText(f), place: f.place?.iri ? displayName(f.place.iri) : '' }, geometry: { type: 'Point', coordinates: [lon, lat] } });
    }
  }
  return { type: 'FeatureCollection', features: out };
}

let curated: { env: string; list: Promise<Facility[]> } | null = null;
/** The environment's curated facilities, once per environment; none while the planner has no list. */
function curatedFor(env: string): Promise<Facility[]> {
  if (curated?.env !== env) {
    const list = api.facilities(env).catch((e: unknown) => {
      if (!(e instanceof PlannerError)) console.warn('facilities', e);
      if (curated?.list === list) curated = null; // ask again next time
      return [] as Facility[];
    });
    curated = { env, list };
  }
  return curated.list;
}

/** Keeps the layer's data in step with the environment and the user's list. */
export function facilitiesOnMap(map: maplibregl.Map) {
  let env = '';
  let seq = 0;
  const draw = async () => {
    const n = ++seq;
    const list = env ? await curatedFor(env) : [];
    if (n !== seq) return;
    const src = map.getSource(SOURCE) as maplibregl.GeoJSONSource | undefined;
    const data = features(list, savedFacilities());
    src?.setData(data);
    map.getContainer().dataset.facilities = String(data.features.length); // for tests
  };
  const onLoad = () => {
    for (const [id, filled] of [['fac-curated', true], ['fac-user', false]] as const) if (!map.hasImage(id)) map.addImage(id, image(filled), { pixelRatio: 2 });
    draw();
  };
  if (map.isStyleLoaded()) onLoad(); else map.once('load', onLoad);
  addEventListener(CHANGED, () => draw());

  // A click names the place: a popup the keyboard can close (Escape) and screen readers read.
  let popup: maplibregl.Popup | null = null;
  map.on('click', FACILITY_LAYER, (ev) => {
    const p = ev.features?.[0]?.properties as { source: string; label: string; kinds: string; place: string } | undefined;
    if (!p) return;
    popup?.remove();
    const body = h('div', { class: 'fac-pop', role: 'dialog', 'aria-label': p.label },
      h('b', { translate: 'no' }, p.label),
      h('div', {}, p.kinds),
      h('div', { class: 'muted small' }, p.source === 'user' ? t('map.facUser') : t('map.facCurated')));
    popup = new (ml().Popup)({ closeButton: true, maxWidth: '260px' }).setLngLat(ev.lngLat).setDOMContent(body).addTo(map);
  });
  map.on('mouseenter', FACILITY_LAYER, () => { map.getCanvas().dataset.cursor = map.getCanvas().style.cursor; map.getCanvas().style.cursor = 'pointer'; });
  map.on('mouseleave', FACILITY_LAYER, () => { map.getCanvas().style.cursor = map.getCanvas().dataset.cursor ?? ''; });

  return {
    setEnv(next: string) { if (next !== env) { env = next; draw(); } },
  };
}

/** True when a map click landed on a handover place (screens leave such clicks to the popup). */
export const onFacility = (map: maplibregl.Map, point: maplibregl.PointLike) => !!map.getLayer(FACILITY_LAYER) && map.queryRenderedFeatures(point, { layers: [FACILITY_LAYER] }).length > 0;
