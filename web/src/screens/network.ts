// Network view (#159): every edge in the map view coloured by the level the chosen train reaches
// on it (POST /api/network/levels), with a filter per level. Clicking an edge shows its findings
// (POST /api/network/edge); two clicks on empty map set a journey's from and to.
import * as maplibregl from 'maplibre-gl';
import { networkEdge, networkLevels, type EdgeResponse, type LevelsResponse } from '../api/network';
import { getEnv, PlannerError, type Finding, type Level, type RuleResult, type Train } from '../api/client';
import { showLevels, NET_LEVELS, type NetLevel } from '../map/levels-layer';
import { placeItem } from '../state/link-codec';
import { dateField } from '../ui/date-field';
import { h } from '../ui/dom';
import { LEVEL_TEXT, LEVELS, levelBadge } from '../ui/levels';
import type { ScreenDef } from './index';
import { allTrains, currentRequest } from './plan';

const RESULT_TEXT: Record<RuleResult, string> = { pass: 'Passes', fail: 'Fails', unknown: 'No value in RINF', not_checked: 'Train has no value', not_applicable: 'Does not apply' };
const UNKNOWN_TEXT = { short: 'Unknown', help: 'No track is known behind this section, so nothing can be checked.' };
const textOf = (l: NetLevel) => (l === 'unknown' ? UNKNOWN_TEXT : LEVEL_TEXT[l]);
/** The level one finding sets, as on plan detail (ADR 0004); null: it does not lower the level. */
function findingLevel(f: Finding): Level | null {
  if (f.result === 'pass' || f.result === 'not_applicable') return null;
  if (f.result !== 'fail') return 'B';
  return f.category === 'operational' ? 'C' : f.derogable ? 'D' : 'E';
}
const RANK: Record<Level, number> = { E: 0, D: 1, C: 2, B: 3, A: 4 };
const shortName = (iri: string) => decodeURIComponent(iri.split(/[/#]/).pop() ?? iri);

/** The train the view starts with: the journey's, else the link's by name, else the first one. */
let lastTrain = '';

export const networkScreen: ScreenDef = {
  id: 'network',
  label: 'Network',
  render(panel, { store, map }) {
    let alive = true;
    const trains = allTrains();
    const journey = currentRequest(store.get());
    const pick = (label: string) => trains.find((t) => t.label === label);
    let train: Train | undefined = pick(lastTrain) ?? (journey?.trains[0]) ?? pick(store.get().trn) ?? trains[0];
    let date = store.get().date;
    const shown = new Set<NetLevel>(NET_LEVELS);

    const heading = h('h2', { id: 'screen-title', tabindex: '-1' }, 'Network');
    const intro = h('p', { class: 'help' }, 'Every section of line in the map view, coloured by what it means for your train. Click a section to see why.');

    // Train.
    const select = h('select', { id: 'net-train', class: 'fld' }) as HTMLSelectElement;
    const options = journey && !trains.some((t) => t.label === journey.trains[0].label) ? [journey.trains[0], ...trains] : trains;
    for (const t of options) select.append(h('option', { value: t.label }, t.label));
    if (train) select.value = train.label;
    select.addEventListener('change', () => { train = options.find((t) => t.label === select.value); lastTrain = select.value; closeEdge(); load(); });
    const trainField = h('div', { class: 'field' }, h('label', { for: 'net-train', class: 'lbl' }, 'Train'), select);

    // Date.
    const dateBox = dateField({ value: date, env: getEnv(), onChange: (v) => { date = v; store.set({ date: v }, { replace: true }); closeEdge(); load(); } });

    // Legend with a filter per level.
    const counts = new Map<NetLevel, HTMLElement>();
    const legend = h('fieldset', { class: 'net-legend' }, h('legend', { class: 'lbl' }, 'Show'),
      ...NET_LEVELS.map((l) => {
        const box = h('input', { type: 'checkbox', id: `net-lvl-${l}`, checked: true }) as HTMLInputElement;
        box.checked = true;
        box.addEventListener('change', () => { if (box.checked) shown.add(l); else shown.delete(l); layer.filter(shown); });
        const count = h('span', { class: 'muted small net-count' });
        counts.set(l, count);
        const swatch = h('span', { class: `net-swatch${l === 'B' || l === 'unknown' ? ' dash' : ''}`, style: `--c:${l === 'unknown' ? '#9aa5b1' : LEVELS[l].colour}`, 'aria-hidden': 'true' });
        return h('div', { class: 'opt' }, box, h('label', { for: `net-lvl-${l}`, title: textOf(l).help }, swatch, l === 'unknown' ? 'Unknown' : `${l} · ${textOf(l).short}`, ' ', count));
      }));

    const status = h('div', { class: 'net-status', 'aria-live': 'polite' });
    const edgeBox = h('section', { class: 'net-edge', 'aria-live': 'polite', hidden: true });

    // From and to by clicking the map.
    let ends: maplibregl.LngLat[] = [];
    const pins: maplibregl.Marker[] = [];
    const endsText = h('p', { class: 'help', id: 'net-ends' });
    const planBtn = h('button', { type: 'button', class: 'btn pri', disabled: true }, 'Plan this journey');
    const clearBtn = h('button', { type: 'button', class: 'btn small', hidden: true }, 'Clear');
    const drawEnds = () => {
      pins.splice(0).forEach((m) => m.remove());
      ends.forEach((ll, i) => pins.push(new maplibregl.Marker({ element: h('div', { class: `pin ${i ? 'pin-b' : 'pin-a'}`, 'aria-hidden': 'true' }, i ? 'B' : 'A') }).setLngLat(ll).addTo(map)));
      const at = (ll: maplibregl.LngLat) => `${ll.lat.toFixed(4)}, ${ll.lng.toFixed(4)}`;
      endsText.textContent = !ends.length ? 'Click the map away from a section to set where a journey starts, then where it ends.'
        : ends.length === 1 ? `From ${at(ends[0])}. Click the map again for where it ends.` : `From ${at(ends[0])} to ${at(ends[1])}.`;
      (planBtn as HTMLButtonElement).disabled = ends.length < 2 || !train;
      clearBtn.hidden = !ends.length;
    };
    clearBtn.addEventListener('click', () => { ends = []; drawEnds(); });
    planBtn.addEventListener('click', () => {
      if (ends.length < 2 || !train) return;
      const p = (ll: maplibregl.LngLat) => placeItem({ lon: ll.lng, lat: ll.lat });
      store.set({ screen: 'plan', from: p(ends[0]), to: p(ends[1]), via: '', avoid: '', trn: train.label, train: '', plan: '', date });
    });
    const journeyBox = h('section', { class: 'net-journey' }, h('h3', {}, 'Plan from here'), endsText, h('div', { class: 'row' }, planBtn, clearBtn));

    panel.replaceChildren(heading, intro, trainField, dateBox.el, legend, status, edgeBox, journeyBox);
    drawEnds();

    // The map layer.
    let picked: string | null = null;
    const layer = showLevels(map, (f, at) => {
      if (f) return openEdge(String(f.properties?.id ?? f.id), f.geometry);
      if (picked) { closeEdge(); return; }
      ends = ends.length >= 2 ? [at] : [...ends, at];
      drawEnds();
    });

    function closeEdge() { picked = null; layer.mark(null); edgeBox.hidden = true; edgeBox.replaceChildren(); }

    let edgeRun = 0;
    function openEdge(id: string, geom: GeoJSON.Geometry) {
      if (!train) return;
      picked = id;
      layer.mark(geom);
      const run = ++edgeRun;
      const props = current?.features.find((x) => x.id === id)?.properties;
      const title = props?.track ? `Track ${shortName(props.track)}` : 'Section without a track';
      const close = h('button', { type: 'button', class: 'btn small', 'aria-label': 'Close section details' }, '✕');
      close.addEventListener('click', closeEdge);
      const head = h('div', { class: 'net-edge-head' }, h('h3', {}, title), close);
      edgeBox.hidden = false;
      edgeBox.replaceChildren(head, props?.level ? levelBadge(props.level) : h('span', { class: 'muted' }, UNKNOWN_TEXT.short), h('p', { class: 'loading', role: 'status' }, 'Checking this section…'));
      networkEdge({ id, train, ...(date ? { date } : {}) }).then((res) => { if (alive && run === edgeRun) edgeBox.replaceChildren(head, ...edgeDetails(res, props?.level)); }, (e: unknown) => {
        if (!alive || run !== edgeRun) return;
        const st = e instanceof PlannerError ? e.status : 0;
        edgeBox.replaceChildren(head, h('p', { class: 'note err-box', role: 'alert' }, st === 404 || st === 501 ? 'The planner cannot explain a section yet.' : `The section could not be checked (${st ? `error ${st}` : 'the planner cannot be reached'}).`));
      });
    }

    function edgeDetails(res: EdgeResponse, mapLevel: Level | null | undefined): Node[] {
      const out: Node[] = [res.level ? levelBadge(res.level) : h('span', { class: 'muted' }, UNKNOWN_TEXT.short)];
      // The map's level comes from the search tiers, which skip rules the train has no value
      // for; the section's findings list those as not checked, so its level can be lower.
      if (res.level && mapLevel && res.level !== mapLevel) {
        out.push(h('p', { class: 'muted small' }, `The map shows ${mapLevel} here: it leaves out rules the train has no value for, which this list counts as not checked.`));
      }
      const lowering = res.findings.filter((f) => findingLevel(f)).sort((a, b) => RANK[findingLevel(a)!] - RANK[findingLevel(b)!]);
      const passing = res.findings.length - lowering.length;
      if (!res.track) out.push(h('p', {}, UNKNOWN_TEXT.help));
      else if (!lowering.length) out.push(h('p', {}, 'Every rule passes for this train here.'));
      if (lowering.length) {
        out.push(h('ul', { class: 'net-findings' }, ...lowering.map((f) => {
          const l = findingLevel(f)!;
          return h('li', {}, levelBadge(l, { short: true }), ' ', h('strong', {}, RESULT_TEXT[f.result]), ': ', f.message,
            f.infra_value || f.train_value ? h('div', { class: 'muted small' }, [f.infra_value ? `RINF: ${f.infra_value}` : '', f.train_value ? `Train: ${f.train_value}` : ''].filter(Boolean).join(' · ')) : null);
        })));
      }
      if (passing && lowering.length) out.push(h('p', { class: 'muted small' }, `${passing} other ${passing === 1 ? 'rule passes' : 'rules pass'}.`));
      return out;
    }

    // Loading: on every move, after the map has rested.
    let current: LevelsResponse | null = null;
    let run = 0;
    let timer = 0;
    function load() {
      clearTimeout(timer);
      if (!train) { status.replaceChildren(h('p', {}, 'Add a train on the Trains screen to colour the network.')); return; }
      timer = window.setTimeout(() => {
        // The environment is known once the shell has read /api/meta: ask then, never without it.
        if (!getEnv()) { if (alive) load(); return; }
        const b = map.getBounds();
        const mine = ++run;
        const t = train!;
        status.replaceChildren(h('p', { class: 'loading' }, 'Checking the network in view…'));
        // Country zoom and wider: fewer edges, so the answer stays small (~0.5 kB an edge).
        const limit = map.getZoom() < 7 ? 8000 : 20000;
        const clamp = (x: number, m: number) => Math.max(-m, Math.min(m, x));
        const bbox: [number, number, number, number] = [clamp(b.getWest(), 180), clamp(b.getSouth(), 90), clamp(b.getEast(), 180), clamp(b.getNorth(), 90)];
        networkLevels({ bbox, train: t, limit, ...(date ? { date } : {}) }).then((res) => {
          if (!alive || mine !== run) return;
          current = res;
          status.removeAttribute('data-drawn');
          layer.set(res);
          // Marks when the map has drawn the answer, so a click finds its sections (and tests wait for it).
          map.once('idle', () => { if (mine === run) status.setAttribute('data-drawn', 'true'); });
          for (const l of NET_LEVELS) {
            const n = res.levels?.[l === 'unknown' ? 'none' : l] ?? 0;
            counts.get(l)!.textContent = `(${n.toLocaleString('en')})`;
          }
          const total = res.features.length;
          status.replaceChildren(
            h('p', { class: 'muted small' }, total ? `${total.toLocaleString('en')} sections in view for ${t.label}.` : 'No sections in view.'),
            res.truncated ? h('p', { class: 'note' }, 'There are more sections here than the map can show at once. Zoom in to see them all.') : '',
          );
        }, (e: unknown) => {
          if (!alive || mine !== run) return;
          const st = e instanceof PlannerError ? e.status : 0;
          const retry = h('button', { type: 'button', class: 'btn small' }, 'Try again');
          retry.addEventListener('click', load);
          status.replaceChildren(h('div', { class: 'note err-box', role: 'alert' }, st === 404 || st === 501 ? 'The planner cannot colour the network yet.' : `The network could not be checked (${st ? `error ${st}` : 'the planner cannot be reached'}). `, st === 404 || st === 501 ? '' : retry));
        });
      }, 300);
    }
    const onMove = () => load();
    map.on('moveend', onMove);
    load();

    return () => {
      alive = false;
      clearTimeout(timer);
      map.off('moveend', onMove);
      pins.forEach((m) => m.remove());
      layer.remove();
    };
  },
};
