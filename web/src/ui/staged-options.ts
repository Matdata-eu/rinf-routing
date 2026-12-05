// "Change trains on the way" on the Plan screen (#214, ADR 0015): alternative trains besides the
// main one, the handovers the planner may use, and the user's own handover places, kept in this
// browser and sent with the request.
import { api } from '../api/client';
import type { Facility, FacilityKind, Place, Train } from '../api/types';
import { placeName } from '../api/places';
import { FACILITY_KINDS, savedFacilities, saveFacilities } from '../state/facilities';
import { h } from './dom';
import { placeField, type PlaceValue } from './place-field';

export interface Staged {
  /** Train ids besides the main train. */
  alternatives: string[];
  allow_traction_change: boolean;
  allow_transloading: boolean;
  handover_at_stations: boolean;
  max_handovers: number;
}

export function stagedSection(opts: { staged: Staged; main(): string; trains(): Train[] }) {
  const st = opts.staged;
  const on = () => st.alternatives.length > 0 || st.allow_traction_change || st.allow_transloading;
  const el = h('details', { class: 'staged', open: on() });
  const summary = h('summary', {}, 'Change trains on the way');
  const body = h('div', { class: 'staged-body' });
  el.append(summary, body);

  function redraw() {
    const focused = document.activeElement?.id;
    const others = opts.trains().filter((t) => t.id !== opts.main());
    st.alternatives = st.alternatives.filter((id) => others.some((t) => t.id === id));
    const alts = h('fieldset', { class: 'staged-fs' }, h('legend', { class: 'lbl' }, 'Other trains the journey may use'),
      h('p', { class: 'help', id: 'alt-help' }, 'The planner may hand over to one of these where the main train cannot go on: the same load with another locomotive is a traction change, another load is transloading.'),
      ...(others.length ? others.map((t, i) => {
        const box = h('input', { type: 'checkbox', id: `alt-${i}`, 'aria-describedby': 'alt-help' }) as HTMLInputElement;
        box.checked = st.alternatives.includes(t.id);
        box.addEventListener('change', () => { st.alternatives = box.checked ? [...st.alternatives, t.id] : st.alternatives.filter((x) => x !== t.id); });
        return h('div', { class: 'opt' }, box, h('label', { for: `alt-${i}` }, t.label));
      }) : [h('p', { class: 'muted small' }, 'No other trains. Build them on the Trains screen, or derive them there from this train.')]));

    const check = (id: string, key: 'allow_traction_change' | 'allow_transloading' | 'handover_at_stations', label: string, help: string) => {
      const box = h('input', { type: 'checkbox', id, 'aria-describedby': `${id}-help` }) as HTMLInputElement;
      box.checked = st[key];
      box.addEventListener('change', () => { st[key] = box.checked; });
      return h('div', { class: 'opt' }, box, h('label', { for: id }, label), h('div', { class: 'help', id: `${id}-help` }, help));
    };
    const max = h('select', { id: 'max-handovers', class: 'fld' }, ...[0, 1, 2, 3, 4].map((n) => h('option', { value: String(n) }, n === 0 ? 'None' : String(n)))) as HTMLSelectElement;
    max.value = String(st.max_handovers);
    max.addEventListener('change', () => { st.max_handovers = Number(max.value); });
    const kinds = h('fieldset', { class: 'staged-fs' }, h('legend', { class: 'lbl' }, 'Handovers'),
      check('allow-traction', 'allow_traction_change', 'Allow a traction change', 'Another locomotive takes the same load.'),
      check('allow-transloading', 'allow_transloading', 'Allow transloading', 'The cargo moves to another train, at a transloading facility.'),
      check('at-stations', 'handover_at_stations', 'Traction change at any station or border point', 'Not only at known facilities: locomotive changes at borders are routine.'),
      h('div', { class: 'field' }, h('label', { for: 'max-handovers', class: 'lbl' }, 'At most'), max,
        h('div', { class: 'help' }, 'Handovers in one plan. A change of trains for passengers counts too.')));

    body.replaceChildren(alts, kinds, facilitiesBox());
    if (focused) document.getElementById(focused)?.focus();
  }

  // The user's own handover places.
  let adding: { label: string; place: PlaceValue; kinds: Set<FacilityKind> } | null = null;
  let pickOnMap: ((lon: number, lat: number) => void) | null = null;
  function facilitiesBox(): HTMLElement {
    pickOnMap = null;
    const list = savedFacilities();
    const box = h('fieldset', { class: 'staged-fs', id: 'my-facilities' }, h('legend', { class: 'lbl' }, 'My handover places'),
      h('p', { class: 'help' }, 'Sidings or terminals you use that RINF does not list. Kept in this browser and sent with a journey that may hand over.'));
    if (list.length) {
      box.append(h('ul', { class: 'fac-list', 'aria-label': 'My handover places' }, ...list.map((f, i) => {
        const rm = h('button', { type: 'button', class: 'btn small', 'aria-label': `Remove ${f.label}` }, 'Remove');
        rm.addEventListener('click', () => { saveFacilities(list.filter((_, j) => j !== i)); redraw(); document.getElementById('fac-add')?.focus(); });
        return h('li', {}, h('span', {}, h('b', {}, f.label), h('span', { class: 'muted small' }, ` · ${f.kinds.map((k) => FACILITY_KINDS.find((x) => x.kind === k)?.label ?? k).join(', ')}`)), rm);
      })));
    }
    if (!adding) {
      const add = h('button', { type: 'button', class: 'link', id: 'fac-add' }, '+ Add a handover place');
      add.addEventListener('click', () => { adding = { label: '', place: { place: null }, kinds: new Set(['traction_change']) }; redraw(); document.getElementById('fac-name')?.focus(); });
      box.append(add);
      return box;
    }
    const a = adding;
    const name = h('input', { id: 'fac-name', class: 'fld', type: 'text', maxlength: '120', autocomplete: 'off' }) as HTMLInputElement;
    name.value = a.label;
    name.addEventListener('input', () => { a.label = name.value; });
    const chosen = (v: PlaceValue) => { a.place = v; if (!a.label && v.place) { a.label = v.place.label || placeName(v.place); name.value = a.label; } };
    const where = placeField({ label: 'Place', help: 'The operational point it belongs to. Type a name or code, or click an operational point on the map.', value: a.place, onChange: chosen });
    pickOnMap = (lon, lat) => {
      where.set({ place: null, point: { lon, lat } });
      a.place = { place: null, point: { lon, lat } };
      api.nearest(lon, lat).then((p) => { if (adding !== a) return; where.set({ place: p }); chosen({ place: p }); }, () => undefined);
    };
    const kindBoxes = FACILITY_KINDS.map(({ kind, label }) => {
      const c = h('input', { type: 'checkbox', id: `fac-${kind}` }) as HTMLInputElement;
      c.checked = a.kinds.has(kind);
      c.addEventListener('change', () => { if (c.checked) a.kinds.add(kind); else a.kinds.delete(kind); });
      return h('div', { class: 'opt' }, c, h('label', { for: `fac-${kind}` }, label));
    });
    const err = h('div', { class: 'err', id: 'fac-err', role: 'alert' });
    const save = h('button', { type: 'button', class: 'btn small pri' }, 'Add place');
    const cancel = h('button', { type: 'button', class: 'btn small' }, 'Cancel');
    cancel.addEventListener('click', () => { adding = null; redraw(); document.getElementById('fac-add')?.focus(); });
    save.addEventListener('click', () => {
      const p: Place | null = a.place.place;
      const problem = !a.label.trim() ? 'Give the place a name.' : !p && !a.place.point ? 'Choose where it is.' : !a.kinds.size ? 'Tick what can happen there.' : '';
      if (problem) { err.textContent = problem; return; }
      const f: Facility = {
        label: a.label.trim(), kinds: [...a.kinds], source: 'user',
        ...(p ? { place: { iri: p.iri, ...(p.lon != null && p.lat != null ? { lon: p.lon, lat: p.lat } : a.place.point ?? {}) }, ...(p.uopid ? { uopid: p.uopid } : {}) } : { place: { lon: a.place.point!.lon, lat: a.place.point!.lat } }),
      };
      if (!saveFacilities([...savedFacilities(), f])) { err.textContent = 'This browser refused to store it.'; return; }
      adding = null;
      redraw();
      document.getElementById('fac-add')?.focus();
    });
    box.append(h('div', { class: 'fac-form' },
      h('div', { class: 'field' }, h('label', { for: 'fac-name', class: 'lbl' }, 'Name'), name),
      where.el,
      h('fieldset', { class: 'staged-fs' }, h('legend', { class: 'lbl' }, 'What can happen there'), ...kindBoxes),
      err, h('div', { class: 'row' }, save, cancel)));
    return box;
  }

  redraw();
  return {
    el, redraw,
    /** A map click while a handover place is being added: its nearest operational point. */
    mapPick(lon: number, lat: number): boolean {
      if (!pickOnMap || !el.open) return false;
      pickOnMap(lon, lat);
      return true;
    },
  };
}
