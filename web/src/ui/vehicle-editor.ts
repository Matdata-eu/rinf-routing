// The vehicle editor: one card per value the rules read from a vehicle, grouped by meaning, as
// RINF Atlas's vehicle form (rinf-atlas web/src/compat.ts @ 46923b5). The fields come from
// /api/meta (RuleInfo.vehicle, #90): label, ERA's description, unit, datatype and code list.
// "How is this checked?" is the rule's own help. A field left empty is not checked.
import { lastMeta, type ParamValue, type RuleInfo, type VehicleParam } from '../api/client';
import { savedVehicles, saveVehicles, type SavedVehicle } from '../state/storage';
import { h } from './dom';
import { num, rich, t } from '../i18n';

type Values = NonNullable<SavedVehicle['values']>;
type Value = Values[string];
/** Code lists longer than this get a filter and show the first ones. */
const TOP_N = 8;

export interface Field { param: VehicleParam; rules: RuleInfo[] }

/** One field per vehicle key, in the order of the groups as the planner lists them. `inputs`:
 *  values no rule reads yet (Meta.inputs, #353), such as the braked mass; those for the whole
 *  train only (scope "train") are not a vehicle's and stay out. */
export function fieldsOf(rules: RuleInfo[], inputs: VehicleParam[] = []): { group: string; fields: Field[] }[] {
  const byKey = new Map<string, Field>();
  for (const r of rules) {
    for (const p of r.vehicle ?? []) {
      const f = byKey.get(p.key);
      if (f) f.rules.push(r);
      else byKey.set(p.key, { param: p, rules: [r] });
    }
  }
  for (const p of vehicleInputs(inputs)) if (!byKey.has(p.key)) byKey.set(p.key, { param: p, rules: [] });
  const groups = new Map<string, Field[]>();
  for (const f of byKey.values()) groups.set(f.param.group, [...(groups.get(f.param.group) ?? []), f]);
  return [...groups].map(([group, fields]) => ({ group, fields }));
}

/** The inputs a vehicle has a value for: not those entered for the whole train only. */
export const vehicleInputs = (inputs: VehicleParam[] | undefined) => (inputs ?? []).filter((p) => p.scope !== 'train');

export const isFilled = (v: Value | undefined) => v !== undefined && v !== null && v !== '' && !(Array.isArray(v) && !v.length) && !(typeof v === 'number' && !Number.isFinite(v));

/** How many rules can check this vehicle: those whose every vehicle value is filled. */
export function checkable(rules: RuleInfo[], values: Values): { can: number; of: number } {
  const withInput = rules.filter((r) => r.vehicle?.length);
  return { can: withInput.filter((r) => r.vehicle!.every((p) => isFilled(values[p.key]))).length, of: withInput.length };
}

const valueName = (p: VehicleParam, v: string | number | boolean) => {
  if (typeof v === 'boolean') return v ? t('common.yes') : t('common.no');
  if (typeof v === 'number') return `${num(v, 3)}${p.unit ? ` ${p.unit}` : ''}`;
  const pv = p.values?.find((x) => x.iri === v);
  return pv ? optionLabel(pv) : v.split(/[/#]/).pop() || v;
};

function optionLabel(v: ParamValue): string {
  if (v.without) return v.without_label || v.label;
  return v.none ? t('veh.alsoNone', { label: v.label }) : v.label;
}

function summary(p: VehicleParam, v: Value | undefined): string {
  if (!isFilled(v)) return t('veh.notChecked');
  const list = (Array.isArray(v) ? v : [v]) as (string | number | boolean)[];
  return list.length > 2 ? t('veh.selected', { n: list.length }) : list.map((x) => valueName(p, x)).join(', ');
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
    note = saveVehicles(list) ? '' : t('veh.storeRefused');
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
    const input = h('input', { type: 'text', inputmode: 'decimal', id: fid, class: 'fld num', placeholder: t('veh.notChecked'), value: typeof cur === 'number' ? String(cur) : '', 'aria-invalid': err ? 'true' : 'false', 'aria-describedby': `${fid}-err ${fid}-help` }) as HTMLInputElement;
    const commit = () => {
      const typed = input.value.trim().replace(',', '.');
      if (!typed) { errors.delete(p.key); setValue(p.key, undefined, fid); return; }
      const n = Number(typed);
      const unit = p.unit ?? '';
      const why = !Number.isFinite(n) ? (unit ? t('veh.numberIn', { unit }) : t('veh.number'))
        : n < 0 ? t('veh.negative')
          : p.datatype === 'integer' && !Number.isInteger(n) ? (unit ? t('veh.wholeOf', { unit }) : t('veh.whole')) : '';
      if (why) { errors.set(p.key, why); draw(fid); return; }
      errors.delete(p.key);
      setValue(p.key, n, fid);
    };
    input.addEventListener('change', commit);
    input.addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); commit(); } });
    return h('div', {},
      h('div', { class: 'num-row' }, h('label', { for: fid, class: 'sr-only', translate: 'no' }, p.label), input, p.unit ? h('span', { class: 'muted', translate: 'no' }, p.unit) : null),
      h('div', { id: `${fid}-err`, class: 'err' }, err));
  }

  function choiceList(f: Field, cur: Value | undefined, fid: string): HTMLElement {
    const p = f.param;
    const multiple = p.multiple && p.datatype === 'concept';
    const curList = (Array.isArray(cur) ? cur : isFilled(cur) ? [cur] : []) as (string | number | boolean)[];
    const options: { value: string | boolean; label: string }[] = p.datatype === 'boolean'
      ? [{ value: true, label: t('common.yes') }, { value: false, label: t('common.no') }]
      : (p.values ?? []).map((v) => ({ value: v.iri, label: optionLabel(v) }));
    // Values the vehicle has that the code list lacks (an import, or the list did not load) stay visible.
    for (const v of curList) if (!options.some((o) => String(o.value) === String(v))) options.unshift({ value: v as string, label: valueName(p, v) });
    const needle = (needles.get(p.key) ?? '').toLowerCase();
    const shown = needle ? options.filter((o) => o.label.toLowerCase().includes(needle)) : options;
    const list = expanded.has(p.key) || needle ? shown : shown.slice(0, TOP_N);
    const parts: (HTMLElement | null)[] = [];
    if (options.length > TOP_N) {
      const filter = h('input', { type: 'search', id: `${fid}-filter`, class: 'fld', placeholder: t('veh.filter', { name: p.label.toLowerCase() }), 'aria-label': t('veh.filterLabel', { name: p.label }), value: needles.get(p.key) ?? '' }) as HTMLInputElement;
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
      return h('li', {}, h('label', { class: 'chk', for: oid }, box, h('span', value === null || typeof value === 'boolean' ? {} : { translate: 'no' }, label)));
    };
    parts.push(h('ul', { class: 'choices', role: 'group', 'aria-labelledby': `${fid}-name` },
      ...(multiple ? [] : [item(null, t('veh.notCheckedOption'), 0)]),
      ...list.map((o, i) => item(o.value, o.label, i + 1))));
    if (!options.length) parts.push(h('p', { class: 'muted small' }, t('veh.noList')));
    const actions: HTMLElement[] = [];
    if (!needle && shown.length > TOP_N) {
      const more = h('button', { type: 'button', class: 'link small', id: `${fid}-more` }, expanded.has(p.key) ? t('veh.fewer') : t('veh.more', { n: shown.length - TOP_N }));
      more.addEventListener('click', () => { if (expanded.has(p.key)) expanded.delete(p.key); else expanded.add(p.key); draw(`${fid}-more`); });
      actions.push(more);
    }
    if (multiple && curList.length) {
      const clear = h('button', { type: 'button', class: 'link small', id: `${fid}-clear` }, t('veh.clear'));
      clear.addEventListener('click', () => setValue(p.key, undefined, `${fid}-o1`));
      actions.push(clear);
    }
    if (actions.length) parts.push(h('div', { class: 'row' }, ...actions));
    return h('div', {}, ...parts);
  }

  function textInput(f: Field, cur: Value | undefined, fid: string): HTMLElement {
    const input = h('input', { type: 'text', id: fid, class: 'fld', placeholder: t('veh.notChecked'), value: typeof cur === 'string' ? cur : '' }) as HTMLInputElement;
    input.addEventListener('change', () => setValue(f.param.key, input.value.trim() || undefined, fid));
    return h('div', {}, h('label', { for: fid, class: 'sr-only', translate: 'no' }, f.param.label), input);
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
    const how = !f.rules.length ? [h('div', { class: 'how-rule muted' }, t('veh.inputOnly'))] : f.rules.map((r) => h('div', { class: 'how-rule' },
      h('b', { translate: 'no' }, r.label), ` · ${t(r.derogable ? 'veh.ruleKindDerogable' : 'veh.ruleKind', { category: t(r.category === 'technical' ? 'category.technical' : 'category.operational') })} `,
      h('span', { translate: 'no' }, r.help ?? '')));
    const comment = p.comment && !f.rules.some((r) => r.help === p.comment) ? p.comment : null;
    // A value that only gives an estimate without another one (rr:estimateWithout, PR 326): the
    // rule's own note, until that other value is entered. Driven by /api/meta, not by rule keys.
    const estimates = filled ? f.rules.filter((r) => r.estimate_without && r.estimate_note && !isFilled(values[r.estimate_without])) : [];
    const input = p.datatype === 'decimal' || p.datatype === 'integer' ? numberInput(f, cur, fid)
      : p.datatype === 'string' ? textInput(f, cur, fid)
        : choiceList(f, cur, fid);
    if (estimates.length) {
      const field = input.matches('[aria-describedby]') ? input : input.querySelector('[aria-describedby]');
      field?.setAttribute('aria-describedby', [field.getAttribute('aria-describedby'), ...estimates.map((r) => `${fid}-estimate-${r.key}`)].join(' '));
    }
    det.append(
      h('summary', {}, h('span', { id: `${fid}-name`, class: 'vcard-name', translate: 'no' }, p.label),
        h('span', { class: `vcard-state${filled ? '' : ' muted'}` }, summary(p, cur), fromEratv ? h('span', { class: 'tag eratv-tag', title: t('veh.fromEratvTitle'), translate: 'no' }, 'ERATV') : null,
          estimates.length ? h('span', { class: 'tag estimate-tag' }, t('veh.estimate')) : null)),
      h('div', { class: 'vcard-body' },
        fromEratv ? h('p', { class: 'muted small' }, t('veh.fromEratv')) : null,
        comment ? h('p', { class: 'muted small', id: `${fid}-help`, translate: 'no' }, comment) : h('span', { id: `${fid}-help`, hidden: true }) as HTMLElement,
        input,
        ...estimates.map((r) => h('p', { class: 'estimate-note small', id: `${fid}-estimate-${r.key}` }, h('b', {}, `${t('veh.estimate')}: `), h('span', { translate: 'no' }, r.estimate_note!))),
        h('details', { class: 'how' }, h('summary', {}, t('veh.how')), ...how)));
    return det;
  }

  function draw(focusId?: string) {
    const v = vehicle();
    const meta = lastMeta();
    if (!v) { root.replaceChildren(h('p', { class: 'muted' }, t('veh.gone'))); return; }
    const values = v.values ?? {};
    const rules = meta?.rules ?? [];
    const groups = fieldsOf(rules, meta?.inputs);
    const count = checkable(rules, values);

    const nameIn = h('input', { type: 'text', id: 'veh-name', class: 'fld', value: v.label, maxlength: '200' }) as HTMLInputElement;
    nameIn.addEventListener('change', () => store((x) => { x.label = nameIn.value.trim() || t('veh.unnamed'); }, 'veh-name'));
    const noteIn = h('textarea', { id: 'veh-note', class: 'fld', rows: '2', maxlength: '2000', placeholder: t('veh.optional') }) as HTMLTextAreaElement;
    noteIn.value = v.note ?? '';
    noteIn.addEventListener('change', () => store((x) => { x.note = noteIn.value.trim() || undefined; }, 'veh-note'));
    const done = h('button', { type: 'button', class: 'btn small' }, t('veh.done'));
    done.addEventListener('click', onDone);
    const unknown = Object.keys(values).filter((k) => !groups.some((g) => g.fields.some((f) => f.param.key === k)));

    root.replaceChildren(...[
      h('div', { class: 'veditor-head' }, h('h3', { id: 'veditor-title', class: 'lbl' }, t('veh.title', { name: v.label })), done),
      v.eratv ? h('p', { class: 'muted small' }, `${t('veh.eratv', { id: v.eratv })}${v.fromEratv?.length ? ` ${t('veh.eratvMarked', { n: v.fromEratv.length })}` : ''}`) : null,
      h('div', { class: 'field' }, h('label', { class: 'lbl', for: 'veh-name' }, t('veh.name')), nameIn),
      h('div', { class: 'field' }, h('label', { class: 'lbl', for: 'veh-note' }, t('veh.note')), noteIn),
      rules.length
        ? h('p', { class: 'checkable', role: 'status' }, ...rich('veh.checkable', { can: count.can, of: count.of }))
        : h('p', { class: 'checkable', role: 'status' }, t('veh.noRules')),
      note ? h('p', { class: 'err', role: 'alert' }, note) : null,
      ...groups.map((g, gi) => h('section', { class: 'vgroup', 'aria-labelledby': `vgroup-${gi}` }, h('h4', { id: `vgroup-${gi}`, class: 'vgroup-title', translate: 'no' }, g.group), ...g.fields.map((f) => card(f, values, v.fromEratv ?? [])))),
      unknown.length ? h('p', { class: 'muted small' }, t('veh.unknown', { keys: unknown.join(', ') })) : null,
    ].filter((x): x is HTMLElement => !!x));
    if (focusId) document.getElementById(focusId)?.focus();
  }

  draw();
  return root;
}
