// A place input with suggestions: an ARIA combobox (arrow keys, Enter, Escape) over searchPlaces.
import { placeName, searchPlaces } from '../api/places';
import type { Place } from '../api/types';
import { h } from './dom';

export interface PlaceValue {
  place: Place | null;
  /** A map position when the user clicked the map instead of picking a place. */
  point?: { lon: number; lat: number } | null;
}

export function valueText(v: PlaceValue): string {
  if (v.place) return placeName(v.place);
  if (v.point) return `Map point ${v.point.lat.toFixed(4)}, ${v.point.lon.toFixed(4)}`;
  return '';
}

let seq = 0;

export function placeField(opts: { label: string; help: string; value: PlaceValue; onChange(v: PlaceValue): void; onFocus?(): void }) {
  const id = `place-${++seq}`;
  const input = h('input', {
    id, class: 'fld', type: 'text', role: 'combobox', autocomplete: 'off', 'aria-autocomplete': 'list',
    'aria-expanded': 'false', 'aria-controls': `${id}-list`, 'aria-describedby': `${id}-help ${id}-err`,
    placeholder: 'Name or code',
  }) as HTMLInputElement;
  input.value = valueText(opts.value);
  const list = h('ul', { id: `${id}-list`, role: 'listbox', class: 'suggest', 'aria-label': `${opts.label} suggestions`, hidden: true });
  const note = h('div', { class: 'suggest-note', role: 'status' });
  const err = h('div', { id: `${id}-err`, class: 'err' });
  let options: Place[] = [];
  let active = -1;
  let query = 0;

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
    note.textContent = 'Searching…';
    let found: Place[];
    try {
      found = await searchPlaces(q);
    } catch {
      if (mine === query) note.textContent = 'Places cannot be searched right now. Try again, or click the map.';
      return;
    }
    if (mine !== query) return;
    options = found;
    note.textContent = found.length ? '' : `No operational point matches "${q}". Try another name, a code, or click the map.`;
    list.replaceChildren(
      ...found.map((p, i) => {
        const li = h('li', { id: `${id}-opt-${i}`, role: 'option', 'aria-selected': 'false' }, h('span', {}, p.label), h('span', { class: 'mono' }, [p.country, p.uopid].filter(Boolean).join(' · ')));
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
