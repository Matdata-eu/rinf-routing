// Network view (#159): every edge in the map view coloured by the level the chosen train reaches
// on it (POST /api/network/levels), with a filter per level. Clicking an edge shows its findings
// (POST /api/network/edge); two clicks on empty map set a journey's from and to. Without a mouse,
// "Sections in view" lists the same sections, worst level first, and opens the same findings (#397).
import { addMarker, isNoMap } from '../map/no-map';
import { afterMap, isPending } from '../map/pending';
import type * as maplibregl from 'maplibre-gl';
import { api, type NetworkEdge as EdgeResponse, type NetworkLevels as LevelsResponse } from '../api/client';
import { findingLevel } from '../ui/plan-text';
import { getEnv, type Level, type RuleResult, type Train } from '../api/client';
import { showLevels, NET_LEVELS, type NetLevel } from '../map/levels-layer';
import { placeItem } from '../state/link-codec';
import { dateField } from '../ui/date-field';
import { h } from '../ui/dom';
import { busyBox, cancelledBox, problemBox, problemOf } from '../ui/problem';
import { LEVEL_TEXT, LEVELS, levelBadge } from '../ui/levels';
import type { ScreenDef } from './index';
import { allTrains, currentRequest } from './plan';
import { fixed, num, rich, t } from '../i18n';

const resultText = (r: RuleResult) => t(`result.${r}`);
const UNKNOWN_TEXT = { get short() { return t('net.unknown'); }, get help() { return t('net.unknownHelp'); } };
const textOf = (l: NetLevel) => (l === 'unknown' ? UNKNOWN_TEXT : LEVEL_TEXT[l]);
const RANK: Record<Level, number> = { E: 0, D: 1, C: 2, B: 3, A: 4 };
type EdgeResponse_ = LevelsResponse['features'][number];
const shortName = (iri: string) => decodeURIComponent(iri.split(/[/#]/).pop() ?? iri);

/** The train the view starts with: the journey's, else the link's by name, else the first one. */
let lastTrain = '';

export const networkScreen: ScreenDef = {
  id: 'network',
  render(panel, { store, map }) {
    let alive = true;
    const trains = allTrains();
    const journey = currentRequest(store.get());
    const pick = (label: string) => trains.find((tr) => tr.label === label);
    let train: Train | undefined = pick(lastTrain) ?? (journey?.trains[0]) ?? pick(store.get().trn) ?? trains[0];
    let date = store.get().date;
    const shown = new Set<NetLevel>(NET_LEVELS);

    const heading = h('h2', { id: 'screen-title', tabindex: '-1' }, t('screen.network'));
    const intro = h('p', { class: 'help' }, t('net.intro'));

    // Train.
    const select = h('select', { id: 'net-train', class: 'fld' }) as HTMLSelectElement;
    const options = journey && !trains.some((tr) => tr.label === journey.trains[0].label) ? [journey.trains[0], ...trains] : trains;
    for (const tr of options) select.append(h('option', { value: tr.label, translate: 'no' }, tr.label));
    if (train) select.value = train.label;
    select.addEventListener('change', () => { train = options.find((tr) => tr.label === select.value); lastTrain = select.value; closeEdge(); load(); });
    const trainField = h('div', { class: 'field' }, h('label', { for: 'net-train', class: 'lbl' }, t('net.train')), select);

    // Date.
    const dateBox = dateField({ value: date, env: getEnv(), onChange: (v) => { date = v; store.set({ date: v }, { replace: true }); closeEdge(); load(); } });

    // Legend with a filter per level.
    const counts = new Map<NetLevel, HTMLElement>();
    const legend = h('fieldset', { class: 'net-legend' }, h('legend', { class: 'lbl' }, t('net.show')),
      ...NET_LEVELS.map((l) => {
        const box = h('input', { type: 'checkbox', id: `net-lvl-${l}`, checked: true }) as HTMLInputElement;
        box.checked = true;
        box.addEventListener('change', () => { if (box.checked) shown.add(l); else shown.delete(l); layer.filter(shown); listed = PAGE; drawSections(); });
        const count = h('span', { class: 'muted small net-count' });
        counts.set(l, count);
        const swatch = h('span', { class: `net-swatch${l === 'B' || l === 'unknown' ? ' dash' : ''}`, style: `--c:${l === 'unknown' ? '#9aa5b1' : LEVELS[l].colour}`, 'aria-hidden': 'true' });
        return h('div', { class: 'opt' }, box, h('label', { for: `net-lvl-${l}`, title: textOf(l).help }, swatch, l === 'unknown' ? t('net.unknown') : t('level.badge', { level: l, label: textOf(l).short }), ' ', count));
      }));

    const status = h('div', { class: 'net-status', 'aria-live': 'polite' });
    const edgeBox = h('section', { class: 'net-edge', 'aria-live': 'polite', hidden: true });

    // Sections in view, for the keyboard and screen readers (#397): one entry per track, worst
    // level first, then nearest the map's centre; the level filter applies here too.
    const PAGE = 10;
    let listed = PAGE;
    const secList = h('ul', { class: 'net-sections', 'aria-labelledby': 'net-sections-h' });
    const secMore = h('button', { type: 'button', class: 'btn small', hidden: true });
    const secNote = h('p', { class: 'muted small' });
    const secBox = h('section', { class: 'net-sec-box', hidden: true },
      h('h3', { id: 'net-sections-h' }, t('net.sections')), secNote, secList, secMore);
    secMore.addEventListener('click', () => {
      const first = listed;
      listed += PAGE * 2;
      drawSections();
      (secList.children[first]?.querySelector('button') as HTMLElement | null)?.focus();
    });

    // From and to by clicking the map.
    let ends: maplibregl.LngLat[] = [];
    const pins: { remove(): void }[] = [];
    const endsText = h('p', { class: 'help', id: 'net-ends' });
    const planBtn = h('button', { type: 'button', class: 'btn pri', disabled: true }, t('net.plan'));
    const clearBtn = h('button', { type: 'button', class: 'btn small', hidden: true }, t('net.clear'));
    const drawEnds = () => {
      pins.splice(0).forEach((m) => m.remove());
      ends.forEach((ll, i) => pins.push(addMarker(map, (ml) => new ml.Marker({ element: h('div', { class: `pin ${i ? 'pin-b' : 'pin-a'}`, 'aria-hidden': 'true' }, i ? 'B' : 'A') }).setLngLat(ll))));
      const at = (ll: maplibregl.LngLat) => `${fixed(ll.lat, 4)} / ${fixed(ll.lng, 4)}`;
      endsText.textContent = !ends.length ? t('net.endsNone')
        : ends.length === 1 ? t('net.endsOne', { from: at(ends[0]) }) : t('net.endsTwo', { from: at(ends[0]), to: at(ends[1]) });
      (planBtn as HTMLButtonElement).disabled = ends.length < 2 || !train;
      clearBtn.hidden = !ends.length;
    };
    clearBtn.addEventListener('click', () => { ends = []; drawEnds(); });
    planBtn.addEventListener('click', () => {
      if (ends.length < 2 || !train) return;
      const p = (ll: maplibregl.LngLat) => placeItem({ lon: ll.lng, lat: ll.lat });
      store.set({ screen: 'plan', from: p(ends[0]), to: p(ends[1]), via: '', avoid: '', trn: train.label, train: '', plan: '', date });
    });
    const journeyBox = h('section', { class: 'net-journey' }, h('h3', {}, t('net.planHere')), endsText, h('div', { class: 'row' }, planBtn, clearBtn));

    panel.replaceChildren(heading, intro, trainField, dateBox.el, legend, status, edgeBox, secBox, journeyBox);
    drawEnds();

    // The map layer.
    let picked: string | null = null;
    const layer = showLevels(map, (f, at) => {
      if (f) return openEdge(String(f.properties?.id ?? f.id), f.geometry);
      if (picked) { closeEdge(); return; }
      ends = ends.length >= 2 ? [at] : [...ends, at];
      drawEnds();
    });

    /** The list button that opened the findings: focus goes back to it when they close. */
    let opener: HTMLElement | null = null;
    function closeEdge() {
      picked = null;
      layer.mark(null);
      const back = edgeBox.contains(document.activeElement) ? opener : null;
      edgeBox.hidden = true;
      edgeBox.replaceChildren();
      opener = null;
      markListed();
      if (back?.isConnected) back.focus();
    }

    function sectionsInView(): EdgeResponse_[] {
      if (!current) return [];
      const c = map.getCenter();
      const near = (f: EdgeResponse_) => {
        const pts = f.geometry.coordinates;
        const [x, y] = pts[Math.floor(pts.length / 2)] ?? [c.lng, c.lat];
        return (x - c.lng) ** 2 + (y - c.lat) ** 2;
      };
      const seen = new Set<string>();
      return current.features
        .filter((f) => f.properties.track && shown.has(f.properties.level ?? 'unknown'))
        .map((f) => ({ f, rank: f.properties.level ? RANK[f.properties.level] : 5, d: near(f) }))
        .sort((a, b) => a.rank - b.rank || a.d - b.d)
        .filter(({ f }) => !seen.has(f.properties.track!) && !!seen.add(f.properties.track!))
        .map(({ f }) => f);
    }

    function drawSections() {
      const all = sectionsInView();
      secBox.hidden = !current;
      secNote.textContent = all.length ? t('net.sectionsHelp') : t('net.sectionsNone');
      secList.replaceChildren(...all.slice(0, listed).map((f) => {
        const name = shortName(f.properties.track!);
        const b = h('button', { type: 'button', class: 'net-sec', 'data-edge': f.id },
          f.properties.level ? levelBadge(f.properties.level, { short: true }) : h('span', { class: 'muted' }, UNKNOWN_TEXT.short),
          ' ', h('span', { translate: 'no' }, t('net.track', { name })));
        b.addEventListener('click', () => {
          opener = b;
          openEdge(f.id, f.geometry as GeoJSON.Geometry);
          (edgeBox.querySelector('h3') as HTMLElement | null)?.focus();
        });
        return h('li', {}, b);
      }));
      const rest = all.length - listed;
      secMore.hidden = rest <= 0;
      if (rest > 0) secMore.textContent = t('net.sectionsMore', { n: Math.min(rest, PAGE * 2) });
      markListed();
    }

    /** The open section's entry shows as current. */
    function markListed() {
      for (const b of secList.querySelectorAll<HTMLElement>('button[data-edge]')) {
        if (b.dataset.edge === picked) b.setAttribute('aria-current', 'true');
        else b.removeAttribute('aria-current');
      }
    }

    let edgeRun = 0;
    function openEdge(id: string, geom: GeoJSON.Geometry) {
      if (!train) return;
      picked = id;
      layer.mark(geom);
      const run = ++edgeRun;
      const props = current?.features.find((x) => x.id === id)?.properties;
      const title = props?.track ? t('net.track', { name: shortName(props.track) }) : t('net.noTrack');
      const close = h('button', { type: 'button', class: 'btn small', 'aria-label': t('net.closeEdge') }, '✕');
      close.addEventListener('click', closeEdge);
      const head = h('div', { class: 'net-edge-head' }, h('h3', { tabindex: '-1' }, title), close);
      edgeBox.hidden = false;
      markListed();
      // The heading stays in place while the rest is swapped, so focus on it survives (#397).
      const body = (...nodes: Node[]) => { edgeBox.replaceChildren(head, ...nodes); };
      const swap = (...nodes: Node[]) => { while (head.nextSibling) head.nextSibling.remove(); head.after(...nodes); };
      body(props?.level ? levelBadge(props.level) : h('span', { class: 'muted' }, UNKNOWN_TEXT.short), h('p', { class: 'loading', role: 'status' }, t('net.checkingEdge')));
      api.networkEdge({ id, train, ...(date ? { date } : {}) }).then((res) => { if (alive && run === edgeRun) swap(...edgeDetails(res, props?.level)); }, (e: unknown) => {
        if (!alive || run !== edgeRun) return;
        // 404: an edge id the planner no longer has (the network was rebuilt): ask the view again.
        const p = problemOf(e, { doing: t('net.doingEdge'), notYet: t('net.notYetEdge'), status: { 404: t('net.goneEdge') } });
        if (p) swap(problemBox(p, () => openEdge(id, geom)));
      });
    }

    /** "RINF: 22.5 · Train: 25", the values kept as the planner gave them. */
    function values(f: EdgeResponse['findings'][number]): (Node | string)[] {
      const v = (x: string) => h('span', { translate: 'no' }, x);
      const parts = [f.infra_value ? rich('net.rinfValue', { value: v(f.infra_value) }) : null, f.train_value ? rich('net.trainValue', { value: v(f.train_value) }) : null];
      return parts.filter((p) => p !== null).flatMap((p, i) => (i ? [' · ', ...p] : p));
    }

    function edgeDetails(res: EdgeResponse, mapLevel: Level | null | undefined): Node[] {
      const out: Node[] = [res.level ? levelBadge(res.level) : h('span', { class: 'muted' }, UNKNOWN_TEXT.short)];
      // The map's level comes from the search tiers, which skip rules the train has no value
      // for; the section's findings list those as not checked, so its level can be lower.
      if (res.level && mapLevel && res.level !== mapLevel) {
        out.push(h('p', { class: 'muted small' }, t('net.mapShows', { level: mapLevel })));
      }
      const lowering = res.findings.filter((f) => findingLevel(f) !== 'A').sort((a, b) => RANK[findingLevel(a)] - RANK[findingLevel(b)]);
      const passing = res.findings.length - lowering.length;
      if (!res.track) out.push(h('p', {}, UNKNOWN_TEXT.help));
      else if (!lowering.length) out.push(h('p', {}, t('net.allPass')));
      if (lowering.length) {
        out.push(h('ul', { class: 'net-findings' }, ...lowering.map((f) => {
          const l = findingLevel(f);
          return h('li', {}, levelBadge(l, { short: true }), ' ', h('strong', {}, resultText(f.result)), ': ', h('span', { translate: 'no' }, f.message),
            f.infra_value || f.train_value ? h('div', { class: 'muted small' }, ...values(f)) : null);
        })));
      }
      if (passing && lowering.length) out.push(h('p', { class: 'muted small' }, t('net.otherPass', { n: passing })));
      return out;
    }

    // Loading: on every move, after the map has rested.
    let current: LevelsResponse | null = null;
    let run = 0;
    let timer = 0;
    let levelsCtl: AbortController | null = null;
    function load() {
      clearTimeout(timer);
      if (isNoMap(map)) { status.replaceChildren(h('p', { class: 'note' }, t('net.needsMap'))); return; }
      // Before MapLibre has loaded there is no view to ask for (#400).
      if (isPending(map)) { afterMap(map, () => { if (alive) load(); }); return; }
      if (!train) { status.replaceChildren(h('p', {}, t('net.addTrain'))); return; }
      timer = window.setTimeout(() => {
        // The environment is known once the shell has read /api/meta: ask then, never without it.
        if (!getEnv()) { if (alive) load(); return; }
        const b = map.getBounds();
        const mine = ++run;
        const tr = train!;
        levelsCtl?.abort();
        const ctl = levelsCtl = new AbortController();
        const busy = busyBox(t('net.checking'), () => ctl.abort(), { slowText: t('net.slow') });
        status.replaceChildren(busy.el);
        // Country zoom and wider: fewer edges, so the answer stays small (~0.5 kB an edge).
        const limit = map.getZoom() < 7 ? 8000 : 20000;
        const clamp = (x: number, m: number) => Math.max(-m, Math.min(m, x));
        const bbox: [number, number, number, number] = [clamp(b.getWest(), 180), clamp(b.getSouth(), 90), clamp(b.getEast(), 180), clamp(b.getNorth(), 90)];
        api.networkLevels({ bbox, train: tr, limit, ...(date ? { date } : {}) }, ctl.signal).finally(() => busy.stop()).then((res) => {
          if (!alive || mine !== run) return;
          current = res;
          status.removeAttribute('data-drawn');
          layer.set(res);
          // Marks when the map has drawn the answer, so a click finds its sections (and tests wait for it).
          map.once('idle', () => { if (mine === run) status.setAttribute('data-drawn', 'true'); });
          for (const l of NET_LEVELS) {
            const n = res.levels?.[l === 'unknown' ? 'none' : l] ?? 0;
            counts.get(l)!.textContent = `(${num(n)})`;
          }
          listed = PAGE;
          drawSections();
          const total = res.features.length;
          status.replaceChildren(
            h('p', { class: 'muted small' }, total ? t('net.inView', { n: total, train: tr.label }) : t('net.noneInView')),
            res.truncated ? h('p', { class: 'note' }, t('net.truncated')) : '',
          );
        }, (e: unknown) => {
          if (!alive || mine !== run) return;
          const p = problemOf(e, { doing: t('net.doing'), notYet: t('net.notYet'), status: { 404: t('net.notYet') } });
          status.replaceChildren(p ? problemBox(p, load) : cancelledBox(t('net.checkingShort'), load));
        });
      }, 300);
    }
    const onMove = () => load();
    map.on('moveend', onMove);
    load();

    return () => {
      alive = false;
      levelsCtl?.abort();
      clearTimeout(timer);
      map.off('moveend', onMove);
      pins.forEach((m) => m.remove());
      layer.remove();
    };
  },
};
