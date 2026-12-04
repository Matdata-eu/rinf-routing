// Plan: where from, where to, with what (UI mockups, Main screen). Builds a JourneyRequest; the
// Plans screen (#30) runs it. Places come from fixtures until /api/places exists. The journey
// goes into the link (state/journey-link.ts), so a link opens it again, also in another browser.
import * as maplibregl from 'maplibre-gl';
import EXAMPLES from '../api/fixtures/example-journeys.json';
import { api } from '../api/client';
import { placeByCode, placeByIri } from '../api/places';
import type { JourneyOptions, JourneyRequest, PlaceRef, Train } from '../api/types';
import { hasJourney, journeyToLink, linkToJourney, SHARED_TRAIN, sameJourney, sharedTrain, type JourneyLink } from '../state/journey-link';
import { parsePlace, splitItems } from '../state/link-codec';
import { addRecentJourney, exampleTrains, recentJourneys, savedTrains, saveTrains, type RecentJourney } from '../state/storage';
import type { LinkState } from '../state/url';
import { h } from '../ui/dom';
import { LEVELS } from '../ui/levels';
import { placeField, valueText, type PlaceValue } from '../ui/place-field';
import type { ScreenDef } from './index';

interface Draft {
  origin: PlaceValue;
  destination: PlaceValue;
  via: PlaceValue[];
  train: string;
  /** Kept from a link; the form has no fields for them yet. */
  avoid: PlaceRef[];
  date: string;
  options: Required<Pick<JourneyOptions, 'accept_missing_data' | 'accept_operational' | 'accept_exceptional_transport'>>;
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
const allTrains = (): Train[] => [...(shared ? [shared] : []), ...savedTrains(), ...exampleTrains];
const titleOf = (r: JourneyRequest) => `${valueText(fromRefValue(r.origin))} to ${valueText(fromRefValue(r.destination))}, ${r.trains[0]?.label ?? ''}`;

/** The train a link names: its combined values as a shared train, else the user's train by that name. */
let sharedKey = '';
function linkTrain(s: LinkState): Train | null {
  const key = `${s.trn}\n${s.veh}`;
  if (s.veh && key !== sharedKey) { sharedKey = key; shared = sharedTrain(s); }
  return (s.veh ? shared : null) ?? [...savedTrains(), ...exampleTrains].find((t) => t.label === s.trn) ?? null;
}
const lastLinkOf = (s: LinkState): JourneyLink => ({ from: s.from, to: s.to, via: s.via, avoid: s.avoid, date: s.date, acc: s.acc, trn: s.trn, veh: s.veh });

/** The journey the link describes, for the Plans and detail screens: the one asked here, or one
 * rebuilt from the link (opened from a shared link). Null when the link has no journey. */
export function currentRequest(s: LinkState): JourneyRequest | null {
  if (lastRequest && lastLink && sameJourney(lastLink, s)) return lastRequest;
  if (!hasJourney(s)) return null;
  const req = linkToJourney(s, linkTrain(s));
  if (req) { lastRequest = req; lastLink = lastLinkOf(s); lastTitle = titleOf(req); }
  return req;
}
export const currentTitle = () => lastTitle;
/** A link's journey whose train this browser does not have (no values, and no train by that name). */
export const missingTrain = (s: LinkState) => hasJourney(s) && !linkTrain(s);

/** Values per rule, from the planner, for the link; null when it cannot say (link then names the train only). */
async function combinedFor(t: Train) {
  try {
    return (await Promise.race([api.combine(t), new Promise<never>((_, no) => setTimeout(() => no(new Error('timeout')), 4000))])).values;
  } catch {
    return null;
  }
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
        avoid: splitItems(link.avoid).map(parsePlace).filter((r): r is PlaceRef => !!r),
        date: link.date, train: t?.id ?? '',
      });
      const acc = (link.acc || 'B,C').split(',');
      draft.options = { accept_missing_data: acc.includes('B'), accept_operational: acc.includes('C'), accept_exceptional_transport: acc.includes('D') };
    }
    // Which field a map click fills: the one last focused, else the first empty endpoint.
    let focusKey: 'origin' | 'destination' | number | null = null;
    const markers: maplibregl.Marker[] = [];
    const drawMarkers = () => {
      markers.splice(0).forEach((m) => m.remove());
      const pts: [PlaceValue, string, string][] = [[draft.origin, 'A', 'pin-a'], ...draft.via.map((v, i): [PlaceValue, string, string] => [v, String(i + 1), 'pin-via']), [draft.destination, 'B', 'pin-b']];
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

    const viaBox = h('div', { class: 'via' });
    const renderVia = () => {
      viaBox.replaceChildren(
        ...draft.via.map((v, i) => {
          const f = placeField({
            label: `Via ${i + 1}`, help: 'The route passes here, in this order.', value: v,
            onChange: (nv) => { draft.via[i] = nv; drawMarkers(); },
            onFocus: () => { focusKey = i; },
          });
          const rm = h('button', { type: 'button', class: 'link', 'aria-label': `Remove via ${i + 1}` }, 'Remove');
          rm.addEventListener('click', () => { draft.via.splice(i, 1); renderVia(); drawMarkers(); });
          f.el.append(rm);
          return f.el;
        }),
      );
    };
    const addVia = h('button', { type: 'button', class: 'link' }, '+ Add a via point');
    addVia.addEventListener('click', () => {
      draft.via.push(empty());
      renderVia();
      (viaBox.lastElementChild?.querySelector('input') as HTMLInputElement | null)?.focus();
    });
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
      ? h('div', { class: 'help shared-note', role: 'note' }, `“${shared.label}” came with the link as its combined values, one shared vehicle; the composition is not in a link. `, keepShared)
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

    const submit = h('button', { type: 'submit', class: 'btn pri' }, 'Find routes');
    form.append(
      h('div', { class: 'endpoints' }, from.el, h('div', { class: 'row' }, addVia, h('span', { class: 'spacer' }), swap), viaBox, to.el),
      h('div', { class: 'train' }, h('label', { class: 'lbl', for: 'train' }, 'With'), trainSel, trainHelp, sharedNote, trainErr),
      options, errSummary, submit,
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
        ...(draft.avoid.length ? { avoid: draft.avoid } : {}),
        ...(draft.date ? { date: draft.date } : {}),
        trains: [train!], options: { ...draft.options },
      };
      lastTitle = `${valueText(draft.origin)} to ${valueText(draft.destination)}, ${train!.label}`;
      const req = lastRequest;
      submit.disabled = true;
      // The shared train's values are already the combined ones.
      const combined = train!.id === SHARED_TRAIN ? Object.entries(train!.vehicles[0].values ?? {}).map(([key, value]) => ({ key, value })) : await combinedFor(train!);
      submit.disabled = false;
      if (req !== lastRequest) return;
      lastLink = journeyToLink(req, combined);
      filledFrom = JSON.stringify(lastLink);
      addRecentJourney({
        label: lastTitle,
        request: lastRequest,
        places: { origin: draft.origin.place, destination: draft.destination.place, via: via.map((v) => v.place) },
        at: new Date().toISOString(),
      });
      store.set({ screen: 'plans', plan: '', ...lastLink });
    });

    // Recent and example journeys fill the form.
    const fill = (o: PlaceValue, d: PlaceValue, trainId: string, via: PlaceValue[] = []) => {
      Object.assign(draft, { origin: o, destination: d, via, train: trainId, avoid: [], date: '' });
      from.set(o); to.set(d); renderVia(); trainSel.value = trainId; drawMarkers();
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
      const v: PlaceValue = { place: null, point: { lon: ev.lngLat.lng, lat: ev.lngLat.lat } };
      const key = focusKey ?? (!isSet(draft.origin) ? 'origin' : 'destination');
      if (typeof key === 'number') { if (key < draft.via.length) draft.via[key] = v; renderVia(); }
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
