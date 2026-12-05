// Plan: where from, where to, with what (UI mockups, Main screen). Builds a JourneyRequest; the
// Plans screen (#30) runs it. Places come from fixtures until /api/places exists. The journey
// goes into the link (state/journey-link.ts), so a link opens it again, also in another browser.
import * as maplibregl from 'maplibre-gl';
import EXAMPLES from '../api/fixtures/example-journeys.json';
import { placeByCode, placeByIri } from '../api/places';
import type { JourneyOptions, JourneyRequest, PlaceRef, Train } from '../api/types';
import { handoverItem, hasJourney, journeyToLink, parseHandover, linkToJourney, SHARED_TRAIN, sameJourney, sharedTrain, type JourneyLink } from '../state/journey-link';
import { parsePlace, splitItems } from '../state/link-codec';
import { encodeTrain } from '../state/train-link';
import { addRecentJourney, exampleTrains, recentJourneys, savedTrains, saveTrains, type RecentJourney } from '../state/storage';
import type { LinkState } from '../state/url';
import { h } from '../ui/dom';
import { LEVELS } from '../ui/levels';
import { dateField, dayText } from '../ui/date-field';
import { placeField, valueText, type PlaceValue } from '../ui/place-field';
import { stagedSection, type Staged } from '../ui/staged-options';
import { onFacility } from '../map/facilities-layer';
import { savedFacilities } from '../state/facilities';
import type { ScreenDef } from './index';

interface Draft {
  origin: PlaceValue;
  destination: PlaceValue;
  via: PlaceValue[];
  train: string;
  /** Places the route keeps away from (#156). */
  avoid: PlaceValue[];
  /** YYYY-MM-DD, or empty for today (#94). */
  date: string;
  options: Required<Pick<JourneyOptions, 'accept_missing_data' | 'accept_operational' | 'accept_exceptional_transport'>>;
  /** Alternative trains (ids) and handover options for a staged journey (#214, ADR 0015). */
  staged: Staged;
}

const empty = (): PlaceValue => ({ place: null, point: null });
/** Kept while the user moves between screens. */
const draft: Draft = {
  origin: empty(),
  destination: empty(),
  via: [],
  train: '',
  avoid: [],
  date: '',
  options: { accept_missing_data: true, accept_operational: true, accept_exceptional_transport: false },
  staged: { alternatives: [], allow_traction_change: false, allow_transloading: false, handover_at_stations: true, max_handovers: 2 },
};
let lastRequest: JourneyRequest | null = null;
let lastLink: JourneyLink | null = null;
let lastTitle = '';
/** The train a link carried, until the user saves it or asks with another. */
let shared: Train | null = null;
/** The link last copied into the form, so it is filled once per link. */
let filledFrom = '';

const toRef = (v: PlaceValue): PlaceRef => (v.place ? { iri: v.place.iri } : { lon: v.point!.lon, lat: v.point!.lat });
const fromRefValue = (r: PlaceRef): PlaceValue => (r.iri ? { place: placeByIri(r.iri) ?? { iri: r.iri, label: r.iri.split('/').pop() ?? r.iri } } : { place: null, point: { lon: r.lon!, lat: r.lat! } });
const isSet = (v: PlaceValue) => !!(v.place || v.point);
export const allTrains = (): Train[] => [...(shared ? [shared] : []), ...savedTrains(), ...exampleTrains];
/** "A to B via C, avoiding D, with train": the journey in words, for the Plans screen and the print view. */
const journeyTitle = (o: PlaceValue, d: PlaceValue, via: PlaceValue[], avoid: PlaceValue[], train: string, date = '') =>
  `${valueText(o)} to ${valueText(d)}${via.length ? ` via ${via.map(valueText).join(', ')}` : ''}${avoid.length ? `, avoiding ${avoid.map(valueText).join(', ')}` : ''}, ${train}${date ? `, on ${dayText(date)}` : ''}`;
const titleOf = (r: JourneyRequest) => journeyTitle(fromRefValue(r.origin), fromRefValue(r.destination), (r.via ?? []).map(fromRefValue), (r.avoid ?? []).map(fromRefValue), r.trains[0]?.label ?? '', r.date ?? '');

/** The train a link names: the train it carries (shared), else the user's train by that name. */
let sharedKey = '';
function linkTrain(s: LinkState): Train | null {
  const key = `${s.trn}\n${s.train}`;
  if (s.train && key !== sharedKey) { sharedKey = key; shared = sharedTrain(s); }
  return (s.train ? shared : null) ?? [...savedTrains(), ...exampleTrains].find((t) => t.label === s.trn) ?? null;
}
const lastLinkOf = (s: LinkState): JourneyLink => ({ from: s.from, to: s.to, via: s.via, avoid: s.avoid, date: s.date, acc: s.acc, trn: s.trn, train: s.train, alt: s.alt, hnd: s.hnd });
/** The alternative trains a link names that this browser has, by name; the others are left out. */
const linkAlternatives = (s: LinkState): Train[] => splitItems(s.alt).map((l) => allTrains().find((t) => t.label === l)).filter((t): t is Train => !!t);
/** The user's facilities, sent when the options allow a handover (ADR 0015). */
const facilitiesFor = (o: JourneyOptions, trains: number) => {
  const staged = (o.max_handovers ?? 2) > 0 && (trains > 1 || o.allow_traction_change || o.allow_transloading);
  const f = staged ? savedFacilities() : [];
  return f.length ? { facilities: f } : {};
};

/** The journey the link describes, for the Plans and detail screens: the one asked here, or one
 * rebuilt from the link (opened from a shared link). Null when the link has no journey. */
export function currentRequest(s: LinkState): JourneyRequest | null {
  if (lastRequest && lastLink && sameJourney(lastLink, s)) return lastRequest;
  if (!hasJourney(s)) return null;
  const base = linkToJourney(s, linkTrain(s), linkAlternatives(s));
  const req = base ? { ...base, ...facilitiesFor(base.options ?? {}, base.trains.length) } : null;
  if (req) { lastRequest = req; lastLink = lastLinkOf(s); lastTitle = titleOf(req); }
  return req;
}
export const currentTitle = () => lastTitle;
/** A link's journey whose train this browser does not have (none in the link, and none by that name). */
export const missingTrain = (s: LinkState) => hasJourney(s) && !linkTrain(s);

/** The handover options as the planner reads them; left out when they are the defaults. */
function stagedOptions(st: Staged): JourneyOptions {
  const o: JourneyOptions = { allow_traction_change: st.allow_traction_change, allow_transloading: st.allow_transloading, handover_at_stations: st.handover_at_stations, max_handovers: st.max_handovers };
  return handoverItem(o) ? o : {};
}

const SHORT = { B: 'Data missing', C: 'Operational', D: 'Exceptional transport' } as const;

const OPTION_TEXT: { key: keyof Draft['options']; level: 'B' | 'C' | 'D'; label: string; help: string }[] = [
  { key: 'accept_missing_data', level: 'B', label: 'have missing data', help: 'Nothing fails, but RINF or the train lacks a value.' },
  { key: 'accept_operational', level: 'C', label: 'break operational rules', help: 'Fits the track, but needs another length, speed or stop.' },
  { key: 'accept_exceptional_transport', level: 'D', label: 'need an exceptional transport', help: 'A derogable technical rule fails; the infrastructure manager may grant it with conditions.' },
];

export const planScreen: ScreenDef = {
  id: 'plan',
  label: 'Plan',
  render(panel, { store, map }) {
    // Opened from a link with a journey: the form shows it.
    const link = store.get();
    const linkKey = JSON.stringify(lastLinkOf(link));
    if (hasJourney(link) && linkKey !== filledFrom) {
      filledFrom = linkKey;
      const t = linkTrain(link);
      const pl = (x: string) => { const r = parsePlace(x); return r ? fromRefValue(r) : empty(); };
      Object.assign(draft, {
        origin: pl(link.from), destination: pl(link.to),
        via: splitItems(link.via).map(pl),
        avoid: splitItems(link.avoid).map(pl),
        date: link.date, train: t?.id ?? '',
      });
      const acc = (link.acc || 'B,C').split(',');
      draft.options = { accept_missing_data: acc.includes('B'), accept_operational: acc.includes('C'), accept_exceptional_transport: acc.includes('D') };
      const hnd = parseHandover(link.hnd);
      draft.staged = { alternatives: linkAlternatives(link).map((x) => x.id), allow_traction_change: !!hnd.allow_traction_change, allow_transloading: !!hnd.allow_transloading, handover_at_stations: hnd.handover_at_stations !== false, max_handovers: hnd.max_handovers ?? 2 };
    }
    // Which field a map click fills: the one last focused, else the first empty endpoint.
    let focusKey: 'origin' | 'destination' | { list: 'via' | 'avoid'; i: number } | null = null;
    const markers: maplibregl.Marker[] = [];
    const drawMarkers = () => {
      markers.splice(0).forEach((m) => m.remove());
      const pts: [PlaceValue, string, string][] = [[draft.origin, 'A', 'pin-a'], ...draft.via.map((v, i): [PlaceValue, string, string] => [v, String(i + 1), 'pin-via']), [draft.destination, 'B', 'pin-b'],
        ...draft.avoid.map((v): [PlaceValue, string, string] => [v, '✕', 'pin-avoid'])];
      for (const [v, text, cls] of pts) {
        const ll = v.point ?? (v.place?.lon != null && v.place.lat != null ? { lon: v.place.lon, lat: v.place.lat } : null);
        if (!ll) continue;
        const el = h('div', { class: `pin ${cls}`, 'aria-hidden': 'true' }, text);
        markers.push(new maplibregl.Marker({ element: el }).setLngLat([ll.lon, ll.lat]).addTo(map));
      }
    };

    const form = h('form', { class: 'plan', novalidate: true, 'aria-labelledby': 'screen-title' });
    const errSummary = h('div', { class: 'err-summary', role: 'alert', hidden: true });

    const endpoint = (key: 'origin' | 'destination', label: string, help: string) => {
      const f = placeField({
        label, help, value: draft[key],
        onChange: (v) => { draft[key] = v; drawMarkers(); },
        onFocus: () => { focusKey = key; },
      });
      return f;
    };
    const from = endpoint('origin', 'From', 'Where the journey starts: an operational point by name or code (for example BE00ANR), or click the map.');
    const to = endpoint('destination', 'To', 'Where the journey ends.');

    // Via points (in order, reorderable) and places to avoid: one list component for both.
    const LISTS = {
      via: { label: (i: number) => `Via ${i + 1}`, help: 'The route passes here, in this order.', add: '+ Add a via point' },
      avoid: { label: (i: number) => `Avoid ${i + 1}`, help: 'The route keeps away from this place.', add: '+ Add a place to avoid' },
    } as const;
    const boxes = { via: h('ol', { class: 'via', 'aria-label': 'Via points, in order' }), avoid: h('ul', { class: 'via avoid', 'aria-label': 'Places to avoid' }) };
    const status = h('div', { class: 'sr-only', 'aria-live': 'polite', 'data-testid': 'via-status' });
    let dragFrom = -1;
    const renderList = (which: 'via' | 'avoid', focus?: { i: number; what: 'input' | 'up' | 'down' | 'row' }) => {
      const items = draft[which];
      const move = (from: number, to: number, what: 'up' | 'down' | 'row') => {
        if (to < 0 || to >= items.length || from === to) return;
        const [v] = items.splice(from, 1);
        items.splice(to, 0, v);
        renderList(which, { i: to, what });
        drawMarkers();
        status.textContent = `${valueText(v) || 'Empty via point'} is now via ${to + 1} of ${items.length}.`;
      };
      boxes[which].replaceChildren(...items.map((v, i) => {
        const f = placeField({
          label: LISTS[which].label(i), help: LISTS[which].help, value: v,
          onChange: (nv) => { items[i] = nv; drawMarkers(); },
          onFocus: () => { focusKey = { list: which, i }; },
        });
        const name = valueText(v) || LISTS[which].label(i);
        const rm = h('button', { type: 'button', class: 'link', 'aria-label': `Remove ${LISTS[which].label(i).toLowerCase()}` }, 'Remove');
        rm.addEventListener('click', () => {
          items.splice(i, 1);
          renderList(which);
          drawMarkers();
          ((boxes[which].children[Math.min(i, items.length - 1)]?.querySelector('input') ?? (which === 'via' ? addBtn.via : addBtn.avoid)) as HTMLElement).focus();
        });
        const row = h('li', { class: 'via-item', 'data-i': String(i) }, f.el);
        const tools = h('div', { class: 'row via-tools' });
        if (which === 'via' && items.length > 1) {
          const up = h('button', { type: 'button', class: 'btn small', 'aria-label': `Move ${name} earlier`, disabled: i === 0 }, '↑');
          const down = h('button', { type: 'button', class: 'btn small', 'aria-label': `Move ${name} later`, disabled: i === items.length - 1 }, '↓');
          up.addEventListener('click', () => move(i, i - 1, 'up'));
          down.addEventListener('click', () => move(i, i + 1, 'down'));
          const grip = h('span', { class: 'grip', title: 'Drag to reorder', 'aria-hidden': 'true' }, '⠿');
          row.draggable = true;
          row.addEventListener('dragstart', (ev) => { dragFrom = i; ev.dataTransfer?.setData('text/plain', String(i)); row.classList.add('dragging'); });
          row.addEventListener('dragend', () => row.classList.remove('dragging'));
          row.addEventListener('dragover', (ev) => { if (dragFrom >= 0) ev.preventDefault(); });
          row.addEventListener('drop', (ev) => { ev.preventDefault(); const from = dragFrom; dragFrom = -1; if (from >= 0) move(from, i, 'row'); });
          // Alt+Arrow keys in the field move the via point, as in the train builder.
          f.input.addEventListener('keydown', (ev) => {
            if (!ev.altKey || (ev.key !== 'ArrowUp' && ev.key !== 'ArrowDown')) return;
            ev.preventDefault();
            move(i, ev.key === 'ArrowUp' ? i - 1 : i + 1, 'row');
          });
          tools.append(grip, up, down);
        }
        tools.append(rm);
        row.append(tools);
        return row;
      }));
      if (focus) {
        const row = boxes[which].children[focus.i] as HTMLElement | undefined;
        const target = focus.what === 'up' ? row?.querySelector<HTMLButtonElement>('button[aria-label$="earlier"]') : focus.what === 'down' ? row?.querySelector<HTMLButtonElement>('button[aria-label$="later"]') : null;
        (target && !target.disabled ? target : row?.querySelector('input'))?.focus();
      }
    };
    const addBtn = {
      via: h('button', { type: 'button', class: 'link' }, LISTS.via.add),
      avoid: h('button', { type: 'button', class: 'link' }, LISTS.avoid.add),
    };
    for (const which of ['via', 'avoid'] as const) {
      addBtn[which].addEventListener('click', () => {
        draft[which].push(empty());
        renderList(which, { i: draft[which].length - 1, what: 'input' });
      });
    }
    const addVia = addBtn.via;
    const renderVia = () => { renderList('via'); renderList('avoid'); };
    const swap = h('button', { type: 'button', class: 'btn small', 'aria-label': 'Swap from and to' }, 'Swap');
    swap.addEventListener('click', () => {
      [draft.origin, draft.destination] = [draft.destination, draft.origin];
      from.set(draft.origin);
      to.set(draft.destination);
      drawMarkers();
    });

    // Train: saved trains first, then examples.
    const trainSel = h('select', { id: 'train', class: 'fld', 'aria-describedby': 'train-help train-err' }) as HTMLSelectElement;
    const saved = savedTrains();
    trainSel.append(h('option', { value: '' }, 'Choose a train…'));
    if (shared) trainSel.append(h('optgroup', { label: 'From the link' }, h('option', { value: SHARED_TRAIN }, `Shared: ${shared.label} (not saved)`)));
    if (saved.length) trainSel.append(h('optgroup', { label: 'Your trains' }, ...saved.map((t) => h('option', { value: t.id }, t.label))));
    trainSel.append(h('optgroup', { label: 'Examples' }, ...exampleTrains.map((t) => h('option', { value: t.id }, t.label))));
    trainSel.value = draft.train;
    trainSel.addEventListener('change', () => { draft.train = trainSel.value; trainErr.textContent = ''; });
    const trainErr = h('div', { id: 'train-err', class: 'err' });
    const editTrains = h('a', { href: '#screen=trains' }, 'Trains screen');
    editTrains.addEventListener('click', (ev) => { ev.preventDefault(); store.set({ screen: 'trains' }); });
    const trainHelp = h('div', { id: 'train-help', class: 'help' },
      saved.length ? 'The train that runs the journey. Its vehicles are checked against every section.' : 'No saved trains in this browser yet. Pick an example, or build one on the ', saved.length ? null : editTrains, saved.length ? null : '.');
    // A shared train is one vehicle with the train's combined values; the composition is not in a link.
    const keepShared = h('button', { type: 'button', class: 'link' }, 'Save it to my trains');
    keepShared.addEventListener('click', () => {
      if (!shared) return;
      const own: Train = { ...structuredClone(shared), id: `t-${Date.now().toString(36)}` };
      if (!saveTrains([...savedTrains(), own])) { trainErr.textContent = 'This browser refused to store the train (storage full or blocked).'; return; }
      shared = null;
      draft.train = own.id;
      planScreen.render(panel, { store, map });
      document.getElementById('train')?.focus();
    });
    const sharedNote = shared
      ? h('div', { class: 'help shared-note', role: 'note' }, `“${shared.label}” came with the link: its vehicles and composition, as the sender built it. `, keepShared)
      : null;

    const options = h('fieldset', { class: 'options' }, h('legend', { class: 'lbl' }, 'Also show plans that'),
      ...OPTION_TEXT.map((o) => {
        const box = h('input', { type: 'checkbox', id: `opt-${o.key}`, 'aria-describedby': `opt-${o.key}-help` }) as HTMLInputElement;
        box.checked = draft.options[o.key];
        box.addEventListener('change', () => { draft.options[o.key] = box.checked; });
        const lv = LEVELS[o.level];
        return h('div', { class: 'opt' }, box,
          h('label', { for: `opt-${o.key}` }, o.label, ' ', h('span', { class: 'badge', style: `--lv:${lv.colour}`, title: lv.label }, `${o.level} · ${SHORT[o.level]}`)),
          h('div', { id: `opt-${o.key}-help`, class: 'help' }, o.help));
      }));

    const staged = stagedSection({ staged: draft.staged, main: () => draft.train, trains: allTrains });
    trainSel.addEventListener('change', () => staged.redraw());
    const when = dateField({ value: draft.date, env: store.get().env, onChange: (v) => { draft.date = v; } });
    const submit = h('button', { type: 'submit', class: 'btn pri' }, 'Find routes');
    form.append(
      h('div', { class: 'endpoints' }, from.el, h('div', { class: 'row' }, addVia, h('span', { class: 'spacer' }), swap), boxes.via, to.el, status),
      h('div', { class: 'avoids' }, boxes.avoid, addBtn.avoid),
      h('div', { class: 'train' }, h('label', { class: 'lbl', for: 'train' }, 'With'), trainSel, trainHelp, sharedNote, trainErr),
      staged.el, when.el, options, errSummary, submit,
    );

    form.addEventListener('submit', async (ev) => {
      ev.preventDefault();
      const errors: [string, HTMLElement][] = [];
      from.setError(isSet(draft.origin) ? '' : 'Choose where the journey starts.');
      to.setError(isSet(draft.destination) ? '' : 'Choose where the journey ends.');
      if (!isSet(draft.origin)) errors.push(['Choose where the journey starts.', from.input]);
      if (!isSet(draft.destination)) errors.push(['Choose where the journey ends.', to.input]);
      const train = allTrains().find((t) => t.id === draft.train);
      trainErr.textContent = train ? '' : 'Choose a train.';
      if (!train) errors.push(['Choose a train.', trainSel]);
      const via = draft.via.filter(isSet);
      const avoid = draft.avoid.filter(isSet);
      if (errors.length) {
        errSummary.replaceChildren(h('b', {}, 'The journey is not complete. '), errors.map((e) => e[0]).join(' '));
        errSummary.hidden = false;
        errors[0][1].focus();
        return;
      }
      errSummary.hidden = true;
      const env = store.get().env;
      lastRequest = {
        ...(env === 'prod' || env === 'uat' ? { env } : {}),
        origin: toRef(draft.origin), destination: toRef(draft.destination),
        ...(via.length ? { via: via.map(toRef) } : {}),
        ...(avoid.length ? { avoid: avoid.map(toRef) } : {}),
        ...(draft.date ? { date: draft.date } : {}),
        trains: [train!, ...draft.staged.alternatives.filter((id) => id !== train!.id).map((id) => allTrains().find((t) => t.id === id)).filter((t): t is Train => !!t)],
        options: { ...draft.options, ...stagedOptions(draft.staged) },
      };
      Object.assign(lastRequest, facilitiesFor(lastRequest.options!, lastRequest.trains.length));
      lastTitle = journeyTitle(draft.origin, draft.destination, via, avoid, train!.label, draft.date);
      const req = lastRequest;
      submit.disabled = true;
      const packed = await encodeTrain(train!).catch(() => '');
      submit.disabled = false;
      if (req !== lastRequest) return;
      lastLink = journeyToLink(req, packed);
      filledFrom = JSON.stringify(lastLink);
      addRecentJourney({
        label: lastTitle,
        request: lastRequest,
        places: { origin: draft.origin.place, destination: draft.destination.place, via: via.map((v) => v.place), avoid: avoid.map((v) => v.place) },
        at: new Date().toISOString(),
      });
      store.set({ screen: 'plans', plan: '', ...lastLink });
    });

    // Recent and example journeys fill the form.
    const fill = (o: PlaceValue, d: PlaceValue, trainId: string, via: PlaceValue[] = [], avoid: PlaceValue[] = [], date = '') => {
      Object.assign(draft, { origin: o, destination: d, via, train: trainId, avoid, date });
      from.set(o); to.set(d); renderVia(); trainSel.value = trainId; when.set(date); drawMarkers();
      from.input.focus();
    };
    const fromRef = (ref: PlaceRef, place: RecentJourney['places']['origin']): PlaceValue => (ref.iri ? { place } : { place: null, point: { lon: ref.lon!, lat: ref.lat! } });
    const journeyLink = (label: string, onPick: () => void) => {
      const b = h('button', { type: 'button', class: 'link' }, label);
      b.addEventListener('click', onPick);
      return h('li', {}, b);
    };
    const recent = recentJourneys();
    const lists = h('section', { class: 'journeys', 'aria-labelledby': 'journeys-title' }, h('h3', { class: 'lbl', id: 'journeys-title' }, 'Recent and example journeys'),
      recent.length
        ? h('ul', { 'aria-label': 'Recent journeys' }, ...recent.map((j) => journeyLink(j.label, () => fill(
            fromRef(j.request.origin, j.places.origin), fromRef(j.request.destination, j.places.destination),
            allTrains().some((t) => t.id === j.request.trains[0]?.id) ? j.request.trains[0].id : '',
            (j.request.via ?? []).map((r, i) => fromRef(r, j.places.via[i] ?? null)),
            (j.request.avoid ?? []).map((r, i) => fromRef(r, j.places.avoid?.[i] ?? null)),
            j.request.date ?? '',
          ))))
        : h('p', { class: 'help' }, 'Your last journeys appear here.'),
      h('ul', { 'aria-label': 'Example journeys' }, ...EXAMPLES.map((e) => journeyLink(e.label, () => fill({ place: placeByCode(e.origin) ?? null }, { place: placeByCode(e.destination) ?? null }, e.train)))),
    );

    panel.replaceChildren(
      h('h2', { id: 'screen-title', tabindex: '-1' }, 'Where from, where to, with what?'),
      h('p', { class: 'muted' }, 'Type a name or a code, or click the map.'),
      form, lists,
    );
    renderVia();
    drawMarkers();

    const onClick = (ev: maplibregl.MapMouseEvent) => {
      if (staged.mapPick(ev.lngLat.lng, ev.lngLat.lat)) return;
      if (onFacility(map, ev.point)) return; // the handover place's popup
      const v: PlaceValue = { place: null, point: { lon: ev.lngLat.lng, lat: ev.lngLat.lat } };
      const key = focusKey ?? (!isSet(draft.origin) ? 'origin' : 'destination');
      if (typeof key === 'object') { if (key.i < draft[key.list].length) draft[key.list][key.i] = v; renderList(key.list); }
      else if (key === 'origin') { draft.origin = v; from.set(v); }
      else { draft.destination = v; to.set(v); }
      focusKey = null;
      drawMarkers();
    };
    map.on('click', onClick);
    map.getCanvas().style.cursor = 'crosshair';
    return () => {
      map.off('click', onClick);
      map.getCanvas().style.cursor = '';
      markers.forEach((m) => m.remove());
    };
  },
};
