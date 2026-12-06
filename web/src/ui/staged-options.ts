// "Change trains on the way" on the Plan screen (#214, ADR 0015): alternative trains besides the
// main one, the handovers the planner may use, and the user's own handover places, kept in this
// browser and sent with the request.
import { api } from '../api/client';
import type { Facility, FacilityKind, Place, Train } from '../api/types';
import { placeName } from '../api/places';
import { HANDOVER_CHOICES, maxHandovers, noteHandovers } from '../state/limits';
import { FACILITY_KINDS, savedFacilities, saveFacilities } from '../state/facilities';
import { h } from './dom';
import { placeField, type PlaceValue } from './place-field';
import { t } from '../i18n';

/** The most trains one journey request may carry, the main train included (#260, planner MAX_TRAINS). */
export const MAX_TRAINS = 8;
export const MAX_ALTERNATIVES = MAX_TRAINS - 1;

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
  const summary = h('summary', {}, t('staged.summary'));
  const body = h('div', { class: 'staged-body' });
  el.append(summary, body);

  function redraw() {
    const focused = document.activeElement?.id;
    const others = opts.trains().filter((t) => t.id !== opts.main());
    st.alternatives = st.alternatives.filter((id) => others.some((t) => t.id === id)).slice(0, MAX_ALTERNATIVES);
    // The planner takes at most MAX_TRAINS trains (#260): once the main train and
    // MAX_ALTERNATIVES others are picked, the rest can't be ticked, and the note says why.
    const limit = h('p', { class: 'help', id: 'alt-max', 'aria-live': 'polite' });
    const boxes: HTMLInputElement[] = [];
    const sync = () => {
      const full = st.alternatives.length >= MAX_ALTERNATIVES;
      for (const b of boxes) b.disabled = full && !b.checked;
      limit.textContent = full ? t('staged.othersFull', { n: MAX_ALTERNATIVES, max: MAX_TRAINS }) : t('staged.othersMax', { n: MAX_ALTERNATIVES, max: MAX_TRAINS });
      limit.classList.toggle('warn', full);
    };
    const alts = h('fieldset', { class: 'staged-fs' }, h('legend', { class: 'lbl' }, t('staged.others')),
      h('p', { class: 'help', id: 'alt-help' }, t('staged.othersHelp')),
      ...(others.length ? others.map((tr, i) => {
        const box = h('input', { type: 'checkbox', id: `alt-${i}`, 'aria-describedby': others.length > MAX_ALTERNATIVES ? 'alt-help alt-max' : 'alt-help' }) as HTMLInputElement;
        box.checked = st.alternatives.includes(tr.id);
        box.addEventListener('change', () => { st.alternatives = box.checked ? [...st.alternatives, tr.id] : st.alternatives.filter((x) => x !== tr.id); sync(); });
        boxes.push(box);
        return h('div', { class: 'opt' }, box, h('label', { for: `alt-${i}`, translate: 'no' }, tr.label));
      }) : [h('p', { class: 'muted small' }, t('staged.noOthers'))]),
      others.length > MAX_ALTERNATIVES ? limit : null);
    sync();

    const check = (id: string, key: 'allow_traction_change' | 'allow_transloading' | 'handover_at_stations', label: string, help: string) => {
      const box = h('input', { type: 'checkbox', id, 'aria-describedby': `${id}-help` }) as HTMLInputElement;
      box.checked = st[key];
      box.addEventListener('change', () => { st[key] = box.checked; });
      return h('div', { class: 'opt' }, box, h('label', { for: id }, label), h('div', { class: 'help', id: `${id}-help` }, help));
    };
    const max = h('select', { id: 'max-handovers', class: 'fld' }, ...Array.from({ length: maxHandovers() + 1 }, (_, n) => n).map((n) => h('option', { value: String(n) }, n === 0 ? t('staged.none') : String(n)))) as HTMLSelectElement;
    if (st.max_handovers > maxHandovers()) st.max_handovers = maxHandovers();
    max.value = String(st.max_handovers);
    max.addEventListener('change', () => { st.max_handovers = Number(max.value); });
    const kinds = h('fieldset', { class: 'staged-fs' }, h('legend', { class: 'lbl' }, t('staged.handovers')),
      check('allow-traction', 'allow_traction_change', t('staged.traction'), t('staged.tractionHelp')),
      check('allow-transloading', 'allow_transloading', t('staged.transload'), t('staged.transloadHelp')),
      check('at-stations', 'handover_at_stations', t('staged.atStations'), t('staged.atStationsHelp')),
      h('div', { class: 'field' }, h('label', { for: 'max-handovers', class: 'lbl' }, t('staged.atMost')), max,
        h('div', { class: 'help' }, t('staged.atMostHelp')),
        maxHandovers() < HANDOVER_CHOICES ? noteHandovers() : null));

    body.replaceChildren(alts, kinds, facilitiesBox());
    if (focused) document.getElementById(focused)?.focus();
  }

  // The user's own handover places.
  let adding: { label: string; place: PlaceValue; kinds: Set<FacilityKind> } | null = null;
  let pickOnMap: ((lon: number, lat: number) => void) | null = null;
  function facilitiesBox(): HTMLElement {
    pickOnMap = null;
    const list = savedFacilities();
    const box = h('fieldset', { class: 'staged-fs', id: 'my-facilities' }, h('legend', { class: 'lbl' }, t('staged.mine')),
      h('p', { class: 'help' }, t('staged.mineHelp')));
    if (list.length) {
      box.append(h('ul', { class: 'fac-list', 'aria-label': t('staged.mine') }, ...list.map((f, i) => {
        const rm = h('button', { type: 'button', class: 'btn small', 'aria-label': t('staged.remove', { name: f.label }) }, t('staged.removeShort'));
        rm.addEventListener('click', () => { saveFacilities(list.filter((_, j) => j !== i)); redraw(); document.getElementById('fac-add')?.focus(); });
        return h('li', {}, h('span', {}, h('b', { translate: 'no' }, f.label), h('span', { class: 'muted small' }, ` · ${f.kinds.map((k) => FACILITY_KINDS.find((x) => x.kind === k)?.label ?? k).join(', ')}`)), rm);
      })));
    }
    if (!adding) {
      const add = h('button', { type: 'button', class: 'link', id: 'fac-add' }, t('staged.add'));
      add.addEventListener('click', () => { adding = { label: '', place: { place: null }, kinds: new Set(['traction_change']) }; redraw(); document.getElementById('fac-name')?.focus(); });
      box.append(add);
      return box;
    }
    const a = adding;
    const name = h('input', { id: 'fac-name', class: 'fld', type: 'text', maxlength: '120', autocomplete: 'off' }) as HTMLInputElement;
    name.value = a.label;
    name.addEventListener('input', () => { a.label = name.value; });
    const chosen = (v: PlaceValue) => { a.place = v; if (!a.label && v.place) { a.label = v.place.label || placeName(v.place); name.value = a.label; } };
    const where = placeField({ label: t('staged.place'), help: t('staged.placeHelp'), value: a.place, onChange: chosen });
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
    const save = h('button', { type: 'button', class: 'btn small pri' }, t('staged.addPlace'));
    const cancel = h('button', { type: 'button', class: 'btn small' }, t('common.cancel'));
    cancel.addEventListener('click', () => { adding = null; redraw(); document.getElementById('fac-add')?.focus(); });
    save.addEventListener('click', () => {
      const p: Place | null = a.place.place;
      const problem = !a.label.trim() ? t('staged.needName') : !p && !a.place.point ? t('staged.needWhere') : !a.kinds.size ? t('staged.needKind') : '';
      if (problem) { err.textContent = problem; return; }
      const f: Facility = {
        label: a.label.trim(), kinds: [...a.kinds], source: 'user',
        ...(p ? { place: { iri: p.iri, ...(p.lon != null && p.lat != null ? { lon: p.lon, lat: p.lat } : a.place.point ?? {}) }, ...(p.uopid ? { uopid: p.uopid } : {}) } : { place: { lon: a.place.point!.lon, lat: a.place.point!.lat } }),
      };
      if (!saveFacilities([...savedFacilities(), f])) { err.textContent = t('staged.refused'); return; }
      adding = null;
      redraw();
      document.getElementById('fac-add')?.focus();
    });
    box.append(h('div', { class: 'fac-form' },
      h('div', { class: 'field' }, h('label', { for: 'fac-name', class: 'lbl' }, t('staged.name')), name),
      where.el,
      h('fieldset', { class: 'staged-fs' }, h('legend', { class: 'lbl' }, t('staged.kinds')), ...kindBoxes),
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
