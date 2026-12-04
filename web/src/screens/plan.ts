// Plan: where from, where to, with what (UI mockups, Main screen). Builds a JourneyRequest; the
// Plans screen (#30) runs it. Places come from fixtures until /api/places exists.
import * as maplibregl from 'maplibre-gl';
import EXAMPLES from '../api/fixtures/example-journeys.json';
import { placeByCode } from '../api/places';
import type { JourneyOptions, JourneyRequest, PlaceRef, Train } from '../api/types';
import { addRecentJourney, exampleTrains, recentJourneys, savedTrains, type RecentJourney } from '../state/storage';
import { h } from '../ui/dom';
import { LEVELS } from '../ui/levels';
import { placeField, valueText, type PlaceValue } from '../ui/place-field';
import type { ScreenDef } from './index';

interface Draft {
  origin: PlaceValue;
  destination: PlaceValue;
  via: PlaceValue[];
  train: string;
  options: Required<Pick<JourneyOptions, 'accept_missing_data' | 'accept_operational' | 'accept_exceptional_transport'>>;
}

const empty = (): PlaceValue => ({ place: null, point: null });
/** Kept while the user moves between screens. */
const draft: Draft = {
  origin: empty(),
  destination: empty(),
  via: [],
  train: '',
  options: { accept_missing_data: true, accept_operational: true, accept_exceptional_transport: false },
};
let lastRequest: JourneyRequest | null = null;
let lastTitle = '';
/** The request the user last asked for, for the Plans screen, and its title (from, to, train). */
export const currentRequest = () => lastRequest;
export const currentTitle = () => lastTitle;

const toRef = (v: PlaceValue): PlaceRef => (v.place ? { iri: v.place.iri } : { lon: v.point!.lon, lat: v.point!.lat });
const isSet = (v: PlaceValue) => !!(v.place || v.point);
const allTrains = (): Train[] => [...savedTrains(), ...exampleTrains];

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
    if (saved.length) trainSel.append(h('optgroup', { label: 'Your trains' }, ...saved.map((t) => h('option', { value: t.id }, t.label))));
    trainSel.append(h('optgroup', { label: 'Examples' }, ...exampleTrains.map((t) => h('option', { value: t.id }, t.label))));
    trainSel.value = draft.train;
    trainSel.addEventListener('change', () => { draft.train = trainSel.value; trainErr.textContent = ''; });
    const trainErr = h('div', { id: 'train-err', class: 'err' });
    const editTrains = h('a', { href: '#screen=trains' }, 'Trains screen');
    editTrains.addEventListener('click', (ev) => { ev.preventDefault(); store.set({ screen: 'trains' }); });
    const trainHelp = h('div', { id: 'train-help', class: 'help' },
      saved.length ? 'The train that runs the journey. Its vehicles are checked against every section.' : 'No saved trains in this browser yet. Pick an example, or build one on the ', saved.length ? null : editTrains, saved.length ? null : '.');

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
      h('div', { class: 'train' }, h('label', { class: 'lbl', for: 'train' }, 'With'), trainSel, trainHelp, trainErr),
      options, errSummary, submit,
    );

    form.addEventListener('submit', (ev) => {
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
        trains: [train!], options: { ...draft.options },
      };
      lastTitle = `${valueText(draft.origin)} to ${valueText(draft.destination)}, ${train!.label}`;
      addRecentJourney({
        label: lastTitle,
        request: lastRequest,
        places: { origin: draft.origin.place, destination: draft.destination.place, via: via.map((v) => v.place) },
        at: new Date().toISOString(),
      });
      store.set({ screen: 'plans' });
    });

    // Recent and example journeys fill the form.
    const fill = (o: PlaceValue, d: PlaceValue, trainId: string, via: PlaceValue[] = []) => {
      Object.assign(draft, { origin: o, destination: d, via, train: trainId });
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
