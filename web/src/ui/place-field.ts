// A place input with suggestions: an ARIA combobox (arrow keys, Enter, Escape) over searchPlaces.
import { PlannerError } from '../api/client';
import { placeName, searchPlaces } from '../api/places';
import type { Place } from '../api/types';
import { h } from './dom';
import { fixed, t } from '../i18n';

export interface PlaceValue {
  place: Place | null;
  /** A map position when the user clicked the map instead of picking a place. */
  point?: { lon: number; lat: number } | null;
}

export function valueText(v: PlaceValue): string {
  if (v.place) return placeName(v.place);
  if (v.point) return t('place.mapPoint', { lat: fixed(v.point.lat, 4), lon: fixed(v.point.lon, 4) });
  return '';
}

let seq = 0;

export function placeField(opts: { label: string; help: string; value: PlaceValue; onChange(v: PlaceValue): void; onFocus?(): void }) {
  const id = `place-${++seq}`;
  const input = h('input', {
    id, class: 'fld', type: 'text', role: 'combobox', autocomplete: 'off', 'aria-autocomplete': 'list',
    'aria-expanded': 'false', 'aria-controls': `${id}-list`, 'aria-describedby': `${id}-help ${id}-err`,
    placeholder: t('place.placeholder'),
  }) as HTMLInputElement;
  input.value = valueText(opts.value);
  const list = h('ul', { id: `${id}-list`, role: 'listbox', class: 'suggest', 'aria-label': t('place.suggestions', { label: opts.label }), hidden: true });
  const note = h('div', { class: 'suggest-note', role: 'status' });
  const err = h('div', { id: `${id}-err`, class: 'err' });
  let options: Place[] = [];
  let active = -1;
  let query = 0;
  // The search for what is typed now, while it runs: Enter waits for it (a quick typist).
  let pending: { id: number; q: string; search: Promise<Place[]> } | null = null;

  const close = () => {
    list.hidden = true;
    input.setAttribute('aria-expanded', 'false');
    input.removeAttribute('aria-activedescendant');
    active = -1;
  };
  const pick = (p: Place) => {
    input.value = placeName(p);
    close();
    note.textContent = '';
    opts.onChange({ place: p, point: null });
  };
  const highlight = (i: number) => {
    active = i;
    [...list.children].forEach((li, j) => li.setAttribute('aria-selected', String(j === i)));
    if (i >= 0) input.setAttribute('aria-activedescendant', `${id}-opt-${i}`);
  };

  input.addEventListener('input', async () => {
    const q = input.value;
    const mine = ++query;
    opts.onChange({ place: null, point: null });
    if (!q.trim()) {
      close();
      note.textContent = '';
      return;
    }
    note.textContent = t('place.searching');
    let found: Place[];
    const search = searchPlaces(q);
    pending = { id: mine, q, search };
    try {
      found = await search;
    } catch (e) {
      const st = e instanceof PlannerError ? e.status : -1;
      if (mine === query) note.textContent = st === 429 ? t('place.searchLimited') : st === 503 ? t('place.searchBusy') : t('place.searchFailed');
      return;
    } finally {
      if (pending?.id === mine) pending = null;
    }
    if (mine !== query) return;
    options = found;
    note.textContent = found.length ? '' : t('place.noMatch', { q });
    list.replaceChildren(
      ...found.map((p, i) => {
        const li = h('li', { id: `${id}-opt-${i}`, role: 'option', 'aria-selected': 'false', translate: 'no' }, h('span', {}, p.label), h('span', { class: 'mono' }, [p.country, p.uopid].filter(Boolean).join(' · ')));
        li.addEventListener('mousedown', (ev) => {
          ev.preventDefault();
          pick(p);
        });
        return li;
      }),
    );
    list.hidden = !found.length;
    input.setAttribute('aria-expanded', String(found.length > 0));
    highlight(found.length ? 0 : -1);
  });
  input.addEventListener('keydown', (ev) => {
    // Enter before the suggestions arrive: wait for them and take the first, as if they had been
    // there (the "no match" note says so otherwise). The form is not sent meanwhile.
    if (ev.key === 'Enter' && list.hidden && pending && pending.id === query) {
      ev.preventDefault();
      const { id: mine, q, search } = pending;
      search.then((found) => { if (mine === query && input.value === q && found.length) pick(found[0]); }, () => undefined);
      return;
    }
    if (list.hidden) return;
    if (ev.key === 'ArrowDown') highlight(Math.min(active + 1, options.length - 1));
    else if (ev.key === 'ArrowUp') highlight(Math.max(active - 1, 0));
    else if (ev.key === 'Enter' && active >= 0) pick(options[active]);
    else if (ev.key === 'Escape') close();
    else return;
    ev.preventDefault();
  });
  input.addEventListener('blur', close);
  input.addEventListener('focus', () => opts.onFocus?.());

  return {
    el: h('div', { class: 'place-field' }, h('label', { class: 'lbl', for: id }, opts.label), input, list, note, h('div', { id: `${id}-help`, class: 'help' }, opts.help), err),
    input,
    set(v: PlaceValue) {
      input.value = valueText(v);
      err.textContent = '';
    },
    setError(msg: string) {
      err.textContent = msg;
      input.setAttribute('aria-invalid', msg ? 'true' : 'false');
    },
  };
}
