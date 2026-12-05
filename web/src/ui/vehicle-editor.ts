// The vehicle editor: one card per value the rules read from a vehicle, grouped by meaning, as
// RINF Atlas's vehicle form (rinf-atlas web/src/compat.ts @ 46923b5). The fields come from
// /api/meta (RuleInfo.vehicle, #90): label, ERA's description, unit, datatype and code list.
// "How is this checked?" is the rule's own help. A field left empty is not checked.
import { lastMeta, type ParamValue, type RuleInfo, type VehicleParam } from '../api/client';
import { savedVehicles, saveVehicles, type SavedVehicle } from '../state/storage';
import { h } from './dom';

type Values = NonNullable<SavedVehicle['values']>;
type Value = Values[string];
/** Code lists longer than this get a filter and show the first ones. */
const TOP_N = 8;
const fmt = new Intl.NumberFormat('en', { maximumFractionDigits: 3 });

export interface Field { param: VehicleParam; rules: RuleInfo[] }

/** One field per vehicle key, in the order of the groups as the planner lists them. */
export function fieldsOf(rules: RuleInfo[]): { group: string; fields: Field[] }[] {
  const byKey = new Map<string, Field>();
  for (const r of rules) {
    for (const p of r.vehicle ?? []) {
      const f = byKey.get(p.key);
      if (f) f.rules.push(r);
      else byKey.set(p.key, { param: p, rules: [r] });
    }
  }
  const groups = new Map<string, Field[]>();
  for (const f of byKey.values()) groups.set(f.param.group, [...(groups.get(f.param.group) ?? []), f]);
  return [...groups].map(([group, fields]) => ({ group, fields }));
}

export const isFilled = (v: Value | undefined) => v !== undefined && v !== null && v !== '' && !(Array.isArray(v) && !v.length) && !(typeof v === 'number' && !Number.isFinite(v));

/** How many rules can check this vehicle: those whose every vehicle value is filled. */
export function checkable(rules: RuleInfo[], values: Values): { can: number; of: number } {
  const withInput = rules.filter((r) => r.vehicle?.length);
  return { can: withInput.filter((r) => r.vehicle!.every((p) => isFilled(values[p.key]))).length, of: withInput.length };
}

const valueName = (p: VehicleParam, v: string | number | boolean) => {
  if (typeof v === 'boolean') return v ? 'Yes' : 'No';
  if (typeof v === 'number') return `${fmt.format(v)}${p.unit ? ` ${p.unit}` : ''}`;
  const pv = p.values?.find((x) => x.iri === v);
  return pv ? optionLabel(pv) : v.split(/[/#]/).pop() || v;
};

function optionLabel(v: ParamValue): string {
  if (v.without) return v.without_label || v.label;
  return v.none ? `${v.label} (also runs where the track has none)` : v.label;
}

function summary(p: VehicleParam, v: Value | undefined): string {
  if (!isFilled(v)) return 'not checked';
  const list = (Array.isArray(v) ? v : [v]) as (string | number | boolean)[];
  return list.length > 2 ? `${list.length} selected` : list.map((x) => valueName(p, x)).join(', ');
}

export function vehicleEditor(id: string, onDone: () => void): HTMLElement {
  const root = h('section', { class: 'vehicle-editor', 'aria-labelledby': 'veditor-title' });
  const open = new Set<string>();
  const needles = new Map<string, string>();
  const expanded = new Set<string>();
  const errors = new Map<string, string>();
  let note = '';

  const vehicle = (): SavedVehicle | undefined => savedVehicles().find((v) => v.id === id);
  function store(change: (v: SavedVehicle) => void, focusId?: string) {
    const list = savedVehicles();
    const v = list.find((x) => x.id === id);
    if (!v) return;
    change(v);
    note = saveVehicles(list) ? '' : 'This browser refused to store the change (storage full or blocked).';
    draw(focusId);
  }
  const setValue = (key: string, value: Value | undefined, focusId?: string) => store((v) => {
    const values = { ...(v.values ?? {}) };
    if (isFilled(value)) values[key] = value!;
    else delete values[key];
    v.values = values;
    // Changed by the user: no longer ERATV's value.
    if (v.fromEratv?.includes(key)) {
      v.fromEratv = v.fromEratv.filter((k) => k !== key);
      if (!v.fromEratv.length) delete v.fromEratv;
    }
  }, focusId);

  // ---------- inputs per datatype ----------
  function numberInput(f: Field, cur: Value | undefined, fid: string): HTMLElement {
    const p = f.param;
    const err = errors.get(p.key) ?? '';
    const input = h('input', { type: 'text', inputmode: 'decimal', id: fid, class: 'fld num', placeholder: 'not checked', value: typeof cur === 'number' ? String(cur) : '', 'aria-invalid': err ? 'true' : 'false', 'aria-describedby': `${fid}-err ${fid}-help` }) as HTMLInputElement;
    const commit = () => {
      const t = input.value.trim().replace(',', '.');
      if (!t) { errors.delete(p.key); setValue(p.key, undefined, fid); return; }
      const n = Number(t);
      const why = !Number.isFinite(n) ? `Write a number${p.unit ? ` in ${p.unit}` : ''}, or leave it empty.`
        : n < 0 ? 'The value cannot be negative.'
          : p.datatype === 'integer' && !Number.isInteger(n) ? `Write a whole number${p.unit ? ` of ${p.unit}` : ''}.` : '';
      if (why) { errors.set(p.key, why); draw(fid); return; }
      errors.delete(p.key);
      setValue(p.key, n, fid);
    };
    input.addEventListener('change', commit);
    input.addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); commit(); } });
    return h('div', {},
      h('div', { class: 'num-row' }, h('label', { for: fid, class: 'sr-only' }, p.label), input, p.unit ? h('span', { class: 'muted' }, p.unit) : null),
      h('div', { id: `${fid}-err`, class: 'err' }, err));
  }

  function choiceList(f: Field, cur: Value | undefined, fid: string): HTMLElement {
    const p = f.param;
    const multiple = p.multiple && p.datatype === 'concept';
    const curList = (Array.isArray(cur) ? cur : isFilled(cur) ? [cur] : []) as (string | number | boolean)[];
    const options: { value: string | boolean; label: string }[] = p.datatype === 'boolean'
      ? [{ value: true, label: 'Yes' }, { value: false, label: 'No' }]
      : (p.values ?? []).map((v) => ({ value: v.iri, label: optionLabel(v) }));
    // Values the vehicle has that the code list lacks (an import, or the list did not load) stay visible.
    for (const v of curList) if (!options.some((o) => String(o.value) === String(v))) options.unshift({ value: v as string, label: valueName(p, v) });
    const needle = (needles.get(p.key) ?? '').toLowerCase();
    const shown = needle ? options.filter((o) => o.label.toLowerCase().includes(needle)) : options;
    const list = expanded.has(p.key) || needle ? shown : shown.slice(0, TOP_N);
    const parts: (HTMLElement | null)[] = [];
    if (options.length > TOP_N) {
      const filter = h('input', { type: 'search', id: `${fid}-filter`, class: 'fld', placeholder: `Filter ${p.label.toLowerCase()}…`, 'aria-label': `Filter ${p.label}`, value: needles.get(p.key) ?? '' }) as HTMLInputElement;
      filter.addEventListener('input', () => {
        needles.set(p.key, filter.value);
        const pos = filter.selectionStart;
        draw(`${fid}-filter`);
        const again = document.getElementById(`${fid}-filter`) as HTMLInputElement | null;
        again?.setSelectionRange(pos, pos);
      });
      parts.push(filter);
    }
    const name = `${fid}-choice`;
    const item = (value: string | boolean | null, label: string, i: number) => {
      const oid = `${fid}-o${i}`;
      const checked = value === null ? !curList.length : curList.some((x) => String(x) === String(value));
      const box = h('input', { type: multiple ? 'checkbox' : 'radio', name, id: oid, checked }) as HTMLInputElement;
      box.addEventListener('change', () => {
        if (!multiple) return setValue(p.key, value === null ? undefined : p.datatype === 'concept' && p.multiple ? [value as string] : value as string | boolean, oid);
        const now = box.checked ? [...curList, value as string] : curList.filter((x) => String(x) !== String(value));
        setValue(p.key, now as string[], oid);
      });
      return h('li', {}, h('label', { class: 'chk', for: oid }, box, h('span', {}, label)));
    };
    parts.push(h('ul', { class: 'choices', role: 'group', 'aria-label': p.label },
      ...(multiple ? [] : [item(null, 'Not checked', 0)]),
      ...list.map((o, i) => item(o.value, o.label, i + 1))));
    if (!options.length) parts.push(h('p', { class: 'muted small' }, 'The planner has not loaded this code list yet. Values you import are kept.'));
    const actions: HTMLElement[] = [];
    if (!needle && shown.length > TOP_N) {
      const more = h('button', { type: 'button', class: 'link small', id: `${fid}-more` }, expanded.has(p.key) ? 'Show fewer' : `Show ${shown.length - TOP_N} more`);
      more.addEventListener('click', () => { if (expanded.has(p.key)) expanded.delete(p.key); else expanded.add(p.key); draw(`${fid}-more`); });
      actions.push(more);
    }
    if (multiple && curList.length) {
      const clear = h('button', { type: 'button', class: 'link small', id: `${fid}-clear` }, 'Clear: not checked');
      clear.addEventListener('click', () => setValue(p.key, undefined, `${fid}-o1`));
      actions.push(clear);
    }
    if (actions.length) parts.push(h('div', { class: 'row' }, ...actions));
    return h('div', {}, ...parts);
  }

  function textInput(f: Field, cur: Value | undefined, fid: string): HTMLElement {
    const input = h('input', { type: 'text', id: fid, class: 'fld', placeholder: 'not checked', value: typeof cur === 'string' ? cur : '' }) as HTMLInputElement;
    input.addEventListener('change', () => setValue(f.param.key, input.value.trim() || undefined, fid));
    return h('div', {}, h('label', { for: fid, class: 'sr-only' }, f.param.label), input);
  }

  function card(f: Field, values: Values, eratvKeys: string[]): HTMLElement {
    const p = f.param;
    const fromEratv = eratvKeys.includes(p.key);
    const fid = `vp-${p.key.replace(/[^\w-]/g, '_')}`;
    const cur = values[p.key];
    const filled = isFilled(cur);
    const det = h('details', { class: `vcard${filled ? ' filled' : ''}`, 'data-key': p.key }) as HTMLDetailsElement;
    det.open = open.has(p.key) || errors.has(p.key);
    det.addEventListener('toggle', () => { if (det.open) open.add(p.key); else open.delete(p.key); });
    const how = f.rules.map((r) => h('div', { class: 'how-rule' },
      h('b', {}, r.label), ` · ${r.category === 'technical' ? 'technical' : 'operational'}${r.derogable ? ', derogable' : ''}. `,
      r.help ?? ''));
    const comment = p.comment && !f.rules.some((r) => r.help === p.comment) ? p.comment : null;
    const input = p.datatype === 'decimal' || p.datatype === 'integer' ? numberInput(f, cur, fid)
      : p.datatype === 'string' ? textInput(f, cur, fid)
        : choiceList(f, cur, fid);
    det.append(
      h('summary', {}, h('span', { class: 'vcard-name' }, p.label),
        h('span', { class: `vcard-state${filled ? '' : ' muted'}` }, summary(p, cur), fromEratv ? h('span', { class: 'tag eratv-tag', title: 'Taken from the ERATV type: check it' }, 'ERATV') : null)),
      h('div', { class: 'vcard-body' },
        fromEratv ? h('p', { class: 'muted small' }, 'Taken from the vehicle’s ERATV type. Change it if it does not match this vehicle.') : null,
        comment ? h('p', { class: 'muted small', id: `${fid}-help` }, comment) : h('span', { id: `${fid}-help`, hidden: true }) as HTMLElement,
        input,
        h('details', { class: 'how' }, h('summary', {}, 'How is this checked?'), ...how)));
    return det;
  }

  function draw(focusId?: string) {
    const v = vehicle();
    const meta = lastMeta();
    if (!v) { root.replaceChildren(h('p', { class: 'muted' }, 'This vehicle is no longer in this browser.')); return; }
    const values = v.values ?? {};
    const rules = meta?.rules ?? [];
    const groups = fieldsOf(rules);
    const count = checkable(rules, values);

    const nameIn = h('input', { type: 'text', id: 'veh-name', class: 'fld', value: v.label, maxlength: '200' }) as HTMLInputElement;
    nameIn.addEventListener('change', () => store((x) => { x.label = nameIn.value.trim() || 'Unnamed vehicle'; }, 'veh-name'));
    const noteIn = h('textarea', { id: 'veh-note', class: 'fld', rows: '2', maxlength: '2000', placeholder: 'Optional' }) as HTMLTextAreaElement;
    noteIn.value = v.note ?? '';
    noteIn.addEventListener('change', () => store((x) => { x.note = noteIn.value.trim() || undefined; }, 'veh-note'));
    const done = h('button', { type: 'button', class: 'btn small' }, 'Done');
    done.addEventListener('click', onDone);
    const unknown = Object.keys(values).filter((k) => !groups.some((g) => g.fields.some((f) => f.param.key === k)));

    root.replaceChildren(...[
      h('div', { class: 'veditor-head' }, h('h3', { id: 'veditor-title', class: 'lbl' }, `Vehicle: ${v.label}`), done),
      v.eratv ? h('p', { class: 'muted small' }, `From ERATV type ${v.eratv}.${v.fromEratv?.length ? ` ${v.fromEratv.length} value${v.fromEratv.length === 1 ? ' is' : 's are'} marked ERATV: check them, they describe the configuration as registered.` : ''}`) : null,
      h('div', { class: 'field' }, h('label', { class: 'lbl', for: 'veh-name' }, 'Name'), nameIn),
      h('div', { class: 'field' }, h('label', { class: 'lbl', for: 'veh-note' }, 'Note'), noteIn),
      rules.length
        ? h('p', { class: 'checkable', role: 'status' }, h('b', {}, `${count.can} of ${count.of}`), ' rules can be checked with this vehicle. Fill in only what you know: an empty value is not checked, and the plan says so.')
        : h('p', { class: 'checkable', role: 'status' }, 'The planner’s rules are not loaded, so the fields cannot be shown.'),
      note ? h('p', { class: 'err', role: 'alert' }, note) : null,
      ...groups.map((g) => h('section', { class: 'vgroup', 'aria-label': g.group }, h('h4', { class: 'vgroup-title' }, g.group), ...g.fields.map((f) => card(f, values, v.fromEratv ?? [])))),
      unknown.length ? h('p', { class: 'muted small' }, `Also kept, no rule reads them: ${unknown.join(', ')}.`) : null,
    ].filter((x): x is HTMLElement => !!x));
    if (focusId) document.getElementById(focusId)?.focus();
  }

  draw();
  return root;
}
