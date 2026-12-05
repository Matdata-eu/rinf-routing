// The train builder: a train composed from vehicles, front to back, as RINF Atlas's train editor
// (rinf-atlas web/src/train-editor.ts @ 46923b5). A drawing to scale (direction of travel,
// leading cab, raised pantographs; long runs of one vehicle folded), one line per group of
// identical vehicles with its count, traction or load, and roles, and the train's combined value
// per rule with the vehicles that set it (POST /api/trains/combine). Reordering works by drag,
// by buttons and with Alt+Arrow keys. Trains are kept in this browser (ADR 0007).
import { api, lastMeta, type CombinedTrain, type CombinedValue, type Train, type Vehicle, type VehicleGroup } from '../api/client';
import { asVehicle, exampleTrains, savedTrains, saveTrains, savedVehicles } from '../state/storage';
import { h } from './dom';
import { problemOf } from './problem';
import { list, num, rich, t } from '../i18n';

const DEFAULT_LENGTH = 20; // m, a vehicle without a length in the drawing
const PX_PER_M = 4;
const FOLD = 3; // a group with more vehicles than this is folded in the drawing
const NO_COMMON = 'urn:rinf-routing:no-common-value';
const newId = (p: string) => `${p}-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 7)}`;

/** Every vehicle the user can put in a train: their own, then those of the examples. */
function catalogue(): Vehicle[] {
  const seen = new Set<string>();
  const out: Vehicle[] = [];
  for (const v of [...savedVehicles(), ...exampleTrains.flatMap((t) => t.vehicles)]) {
    if (seen.has(v.id)) continue;
    seen.add(v.id);
    out.push(v);
  }
  return out;
}

const TRACTION = /loco|emu|dmu|unit|traction|vectron|traxx/i;
/** A vehicle that moves a train: used as traction in one of the user's trains, or named so. */
const isTraction = (v: Vehicle, trains: Train[]) =>
  trains.some((t) => t.groups.some((g) => g.vehicle === v.id && g.kind === 'traction')) || TRACTION.test(`${v.id} ${v.label ?? ''}`);

const lengthOf = (v: Vehicle | undefined) => {
  // The planner's key is trainLength (rule trainLength); older vehicles kept `length`.
  const n = v?.values?.trainLength ?? v?.values?.length;
  return typeof n === 'number' && n > 0 ? n : null;
};

const ruleLabel = (key: string) => lastMeta()?.rules.find((r) => r.key === key)?.label ?? key.replace(/([a-z])([A-Z])/g, '$1 $2').replace(/^./, (c) => c.toUpperCase());

function valueText(v: CombinedValue['value']): string {
  if (v === null || v === undefined) return '';
  if (Array.isArray(v)) return (v as (string | number)[]).includes(NO_COMMON) ? t('builder.noCommon') : v.map((x) => (typeof x === 'number' ? num(x, 2) : String(x).split(/[/#]/).pop())).join(', ');
  if (typeof v === 'boolean') return v ? t('common.yes') : t('common.no');
  return typeof v === 'number' ? num(v, 2) : String(v);
}

// Passenger or freight, entered for the whole train (rule service, #320): a rule for one
// service only, such as the freight length limit, does not concern the other.
const RR = 'http://w3id.org/rinf-routing/ns#';
export const SERVICE = { key: 'service', passenger: `${RR}PassengerService`, freight: `${RR}FreightService` } as const;
const serviceOf = (tr: Train): string => { const v = tr.values?.[SERVICE.key]; return (Array.isArray(v) ? v[0] : v) as string ?? ''; };
/** A locomotive with load behind it: the service is most likely freight. */
const looksFreight = (tr: Train) => tr.groups.length > 1 && tr.groups.some((g) => g.kind === 'load');

export function trainBuilder(): HTMLElement {
  const root = h('section', { class: 'train-builder', 'aria-labelledby': 'trains-title' });
  let trains = savedTrains();
  let current: Train | null = null;
  let dirty = false;
  let combined: CombinedTrain | { error: string } | null = null;
  let combineRun = 0;
  let combineTimer: ReturnType<typeof setTimeout> | undefined;
  let dragFrom = -1;
  let note = '';
  /** The service was filled in here from the load groups, not by the user. */
  let serviceGuessed = false;
  /** A stopping distance or speed typed without the other: kept across redraws, not sent. */
  let stopDraft: { train: string; d: string; v: string } | undefined;
  /** The user picked a service (or none) for this train: no more guessing. */
  let serviceTouched = false;

  function setService(v: string) {
    if (!current) return;
    const values = { ...(current.values ?? {}) };
    if (v) values[SERVICE.key] = v; else delete values[SERVICE.key];
    current.values = values;
  }
  /** Freight for a new train with load groups and no service yet, said so beside the field. A
   *  saved train is never guessed: its empty service may be a "Not said" the user chose. */
  function guessService(): boolean {
    if (!current || serviceOf(current) || serviceGuessed || serviceTouched || !looksFreight(current)) return false;
    if (trains.some((x) => x.id === current!.id)) return false;
    setService(SERVICE.freight);
    serviceGuessed = true;
    return true;
  }

  const vehicleOf = (id: string) => current?.vehicles.find((v) => v.id === id);
  const groupName = (g: VehicleGroup) => vehicleOf(g.vehicle)?.label ?? t('builder.missingVehicle');

  function changed() {
    guessService();
    dirty = true;
    note = '';
    clearTimeout(combineTimer);
    combineTimer = setTimeout(recombine, 300);
    draw();
  }

  function recombine() {
    if (!current || !current.groups.length) { combined = null; draw(); return; }
    const mine = ++combineRun;
    api.combine(current).then(
      (c) => { if (mine === combineRun) { combined = c; draw(); } },
      (e: unknown) => {
        if (mine !== combineRun) return;
        combined = { error: problemOf(e, { doing: t('builder.doing'), status: { 422: t('builder.badShape') } })?.text ?? '' };
        draw();
      },
    );
  }

  function open(t: Train | null) {
    current = t ? structuredClone(t) : null;
    serviceGuessed = false;
    serviceTouched = false;
    derivePicked = null;
    dirty = guessService(); // a guess is a change: Save keeps it
    combined = null;
    note = '';
    draw();
    if (current) recombine();
  }

  function move(from: number, to: number, focus = false) {
    const gs = current!.groups;
    if (from < 0 || to < 0 || from >= gs.length || to >= gs.length || from === to) return;
    const [g] = gs.splice(from, 1);
    gs.splice(to, 0, g);
    changed();
    if (focus) root.querySelector<HTMLElement>(`li[data-group="${to}"]`)?.focus();
  }

  function reverse() {
    const gs = current!.groups;
    const lead = gs.find((g) => g.roles?.includes('leading_cab'));
    gs.reverse();
    // A unit at each end: the cab at the new front leads.
    if (lead && gs[0] !== lead && gs[0].vehicle === lead.vehicle) {
      lead.roles = (lead.roles ?? []).filter((r) => r !== 'leading_cab');
      gs[0].roles = ['leading_cab', ...(gs[0].roles ?? []).filter((r) => r !== 'leading_cab')];
    }
    changed();
  }

  function addVehicle(id: string) {
    const v = catalogue().find((x) => x.id === id);
    if (!v || !current) return;
    if (!current.vehicles.some((x) => x.id === v.id)) current.vehicles.push(structuredClone(asVehicle(v))); // no note: the planner refuses unknown fields
    const first = !current.groups.length;
    const traction = isTraction(v, trains) || first;
    current.groups.push({ vehicle: v.id, count: 1, kind: traction ? 'traction' : 'load', roles: first ? ['leading_cab'] : [] });
    changed();
  }

  function save() {
    if (!current) return;
    current.label = current.label.trim() || t('builder.unnamed');
    // Keep only the vehicles a group still uses.
    current.vehicles = current.vehicles.filter((v) => current!.groups.some((g) => g.vehicle === v.id));
    const i = trains.findIndex((x) => x.id === current!.id);
    trains = i < 0 ? [...trains, structuredClone(current)] : trains.map((x, j) => (j === i ? structuredClone(current!) : x));
    const ok = saveTrains(trains);
    dirty = !ok;
    note = ok ? t('builder.saved', { name: current.label }) : t('builder.storeRefused');
    draw();
  }

  function remove() {
    if (!current) return;
    trains = trains.filter((x) => x.id !== current!.id);
    saveTrains(trains);
    open(null);
  }

  // ---------- the drawing ----------
  function drawing(): HTMLElement {
    const tr = current!;
    const strip = h('div', { class: 'train-strip' });
    let k = 1;
    tr.groups.forEach((g, gi) => {
      const v = vehicleOf(g.vehicle);
      const len = lengthOf(v);
      const w = Math.max(44, Math.round((len ?? DEFAULT_LENGTH) * PX_PER_M));
      const count = g.count ?? 1;
      const shown = count > FOLD ? [0, 1, count - 1] : [...Array(count).keys()];
      for (const j of shown) {
        if (count > FOLD && j === count - 1) strip.append(h('div', { class: 'tv fold' }, t('builder.foldMore', { n: count - 3 })));
        const cab = j === 0 && g.roles?.includes('leading_cab');
        const tail = gi === tr.groups.length - 1 && j === count - 1;
        strip.append(h('div', { class: `tv${g.kind === 'traction' ? ' traction' : ''}${cab ? ' cab' : ''}${tail ? ' tail' : ''}${len ? '' : ' no-length'}`, style: `width:${w}px`, title: len ? t('builder.vehicleLength', { name: groupName(g), m: num(len, 2) }) : t('builder.vehicleNoLength', { name: groupName(g) }) },
          g.roles?.includes('pantograph_raised') ? h('span', { class: 'tv-panto' }) : null,
          h('span', { class: 'tv-name' }, `${k + j}`),
          h('span', { class: 'tv-axles' }, h('i'), h('i'), h('i'), h('i'))));
      }
      k += count;
    });
    const total = tr.groups.reduce((s, g) => s + (lengthOf(vehicleOf(g.vehicle)) ?? 0) * (g.count ?? 1), 0);
    const n = tr.groups.reduce((s, g) => s + (g.count ?? 1), 0);
    const missing = tr.groups.some((g) => !lengthOf(vehicleOf(g.vehicle)));
    return h('figure', { class: 'train-drawing' },
      h('div', { class: 'train-dir', 'aria-hidden': 'true' }, t('builder.direction')),
      h('div', { class: 'train-strip-wrap', 'aria-hidden': 'true' }, strip),
      h('figcaption', { class: 'muted small' }, t('builder.count', { n }), total ? t(missing ? 'builder.aboutMissing' : 'builder.about', { m: num(total, 2) }) : '', t('builder.toScale')));
  }

  // ---------- one line per group ----------
  function groupLine(g: VehicleGroup, gi: number): HTMLElement {
    const id = `g${gi}`;
    const count = h('input', { type: 'number', id: `${id}-count`, class: 'fld num', min: '1', max: '999', value: String(g.count ?? 1) });
    count.addEventListener('change', () => {
      const n = Math.round(Number(count.value));
      if (!Number.isFinite(n) || n < 1) { count.setAttribute('aria-invalid', 'true'); return; }
      g.count = n;
      changed();
    });
    const kind = h('select', { id: `${id}-kind`, class: 'fld' }, h('option', { value: 'traction' }, t('builder.traction')), h('option', { value: 'load' }, t('builder.load')));
    kind.value = g.kind ?? 'load';
    kind.addEventListener('change', () => { g.kind = kind.value as VehicleGroup['kind']; changed(); });
    const role = (r: 'leading_cab' | 'pantograph_raised', label: string) => {
      const box = h('input', { type: 'checkbox', id: `${id}-${r}`, checked: !!g.roles?.includes(r) });
      box.addEventListener('change', () => {
        const rest = (g.roles ?? []).filter((x) => x !== r);
        if (box.checked && r === 'leading_cab') for (const o of current!.groups) o.roles = (o.roles ?? []).filter((x) => x !== 'leading_cab'); // one leading cab
        g.roles = box.checked ? [...rest, r] : rest;
        changed();
      });
      return h('span', { class: 'chk' }, box, h('label', { for: `${id}-${r}` }, label));
    };
    const btn = (label: string, text: string, fn: () => void, disabled = false) => {
      const b = h('button', { type: 'button', class: 'btn small', 'aria-label': label, title: label, disabled }, text);
      b.addEventListener('click', fn);
      return b;
    };
    const last = current!.groups.length - 1;
    const li = h('li', { class: 'group', 'data-group': String(gi), tabindex: '0', draggable: 'true', 'aria-label': t('builder.groupLabel', { n: gi + 1, name: groupName(g), count: g.count ?? 1, kind: t(g.kind === 'traction' ? 'builder.kindTraction' : 'builder.kindLoad') }) },
      h('div', { class: 'group-head' },
        h('span', { class: 'grip', 'aria-hidden': 'true' }, '⋮⋮'),
        h('b', { translate: 'no' }, groupName(g)),
        h('span', { class: 'spacer' }),
        btn(t('builder.front', { name: groupName(g) }), '↑', () => move(gi, gi - 1, true), gi === 0),
        btn(t('builder.back', { name: groupName(g) }), '↓', () => move(gi, gi + 1, true), gi === last),
        btn(t('builder.remove', { name: groupName(g) }), '×', () => { current!.groups.splice(gi, 1); changed(); })),
      h('div', { class: 'group-fields' },
        h('span', { class: 'fld-inline' }, h('label', { for: `${id}-count` }, t('builder.countLabel')), count),
        h('span', { class: 'fld-inline' }, h('label', { for: `${id}-kind` }, t('builder.kind')), kind),
        role('leading_cab', t('builder.leadingCab')),
        role('pantograph_raised', t('builder.panto'))));
    li.addEventListener('keydown', (e) => {
      if (e.target !== li || !e.altKey) return;
      if (e.key === 'ArrowUp') { e.preventDefault(); move(gi, gi - 1, true); }
      if (e.key === 'ArrowDown') { e.preventDefault(); move(gi, gi + 1, true); }
    });
    li.addEventListener('dragstart', (e) => { dragFrom = gi; e.dataTransfer?.setData('text/plain', String(gi)); });
    li.addEventListener('dragover', (e) => { e.preventDefault(); li.classList.add('drop'); });
    li.addEventListener('dragleave', () => li.classList.remove('drop'));
    li.addEventListener('drop', (e) => { e.preventDefault(); li.classList.remove('drop'); move(dragFrom, gi); });
    return li;
  }

  // ---------- derive trains: the same load with each of my locomotives (#213, ADR 0015) ----------
  let derivePicked: Set<string> | null = null;
  let deriveOpen = false;
  function deriveBox(): HTMLElement | null {
    const tr = current!;
    const load = tr.groups.filter((g) => g.kind !== 'traction');
    const own = tr.groups.filter((g) => g.kind === 'traction');
    if (!load.length || !own.length) return null;
    // My locomotives: my vehicles and the traction of my trains, without this train's own.
    const seen = new Set(own.map((g) => g.vehicle));
    const locos: Vehicle[] = [];
    for (const v of [...savedVehicles(), ...trains.flatMap((x) => x.groups.filter((g) => g.kind === 'traction').map((g) => x.vehicles.find((y) => y.id === g.vehicle)).filter((y): y is Vehicle => !!y))]) {
      if (seen.has(v.id) || !isTraction(v, trains)) continue;
      seen.add(v.id);
      locos.push(v);
    }
    const box = h('details', { class: 'derive', id: 'derive', open: deriveOpen }, h('summary', {}, t('builder.derive')));
    box.addEventListener('toggle', () => { deriveOpen = box.open; });
    if (!locos.length) {
      box.append(h('p', { class: 'help' }, t('builder.noLocos')));
      return box;
    }
    derivePicked ??= new Set(locos.map((v) => v.id));
    const boxes = locos.map((v, i) => {
      const c = h('input', { type: 'checkbox', id: `derive-${i}`, checked: derivePicked!.has(v.id) }) as HTMLInputElement;
      c.addEventListener('change', () => { if (c.checked) derivePicked!.add(v.id); else derivePicked!.delete(v.id); });
      return h('div', { class: 'opt' }, c, h('label', { for: `derive-${i}`, translate: 'no' }, v.label ?? v.id));
    });
    const go = h('button', { type: 'button', class: 'btn small', id: 'derive-go' }, t('builder.createTrains'));
    go.addEventListener('click', () => derive(locos.filter((v) => derivePicked!.has(v.id))));
    box.append(
      h('p', { class: 'help', id: 'derive-help' }, t('builder.deriveHelp', { load: load.map((g) => t('builder.group', { n: g.count ?? 1, name: groupName(g) })).join(', '), own: list(own.map(groupName)) })),
      h('fieldset', { class: 'derive-list', 'aria-describedby': 'derive-help' }, h('legend', { class: 'lbl' }, t('builder.locos')), ...boxes),
      go);
    return box;
  }

  function derive(locos: Vehicle[]) {
    const tr = current!;
    if (!locos.length) { note = t('builder.tickOne'); draw(); return; }
    const base = tr.label.trim() || t('builder.unnamed');
    const made: string[] = [];
    const skipped: string[] = [];
    for (const loco of locos) {
      const label = t('builder.derivedName', { train: base, loco: loco.label ?? loco.id });
      if (trains.some((x) => x.label === label)) { skipped.push(label); continue; }
      const own = new Set(tr.groups.filter((g) => g.kind === 'traction').map((g) => g.vehicle));
      const groups = tr.groups.map((g) => (g.kind === 'traction' ? { ...structuredClone(g), vehicle: loco.id } : structuredClone(g)));
      const vehicles = [...tr.vehicles.filter((v) => !own.has(v.id) && groups.some((g) => g.vehicle === v.id)).map((v) => structuredClone(v)), structuredClone(asVehicle(loco))];
      trains = [...trains, { id: newId('t'), label, vehicles, groups, ...(tr.values ? { values: structuredClone(tr.values) } : {}) }];
      made.push(label);
    }
    const ok = !made.length || saveTrains(trains);
    if (!ok) trains = savedTrains();
    note = !ok ? t('builder.storeTrainsRefused')
      : `${made.length ? t('builder.created', { n: made.length, names: made.join('; ') }) : t('builder.noNew')}${skipped.length ? ` ${t('builder.already', { names: skipped.join('; ') })}` : ''}`;
    draw();
    root.querySelector<HTMLElement>('#derive-go')?.focus();
  }

  // ---------- whole-train values ----------
  /** A whole-train choice (service, brake position): the options from /api/meta (Meta.inputs,
   *  else a rule's vehicle list), else `fallback`; "Not said" first. */
  function choiceField(o: { key: string; id: string; label: string; help: string; fallback: { iri: string; label: string }[];
    value: string; onChange: (v: string) => void }): HTMLElement {
    const meta = lastMeta();
    const fromMeta = [...(meta?.inputs ?? []), ...(meta?.rules ?? []).flatMap((r) => r.vehicle ?? [])].find((p) => p.key === o.key)?.values;
    const choices = fromMeta?.length ? fromMeta.map((v) => ({ iri: v.iri, label: v.label, data: true }))
      : o.fallback.map((c) => ({ ...c, data: false }));
    const sel = h('select', { id: o.id, class: 'fld', 'aria-describedby': `${o.id}-help` },
      h('option', { value: '' }, t('builder.serviceUnset')),
      ...choices.map((c) => h('option', { value: c.iri, ...(c.data ? { translate: 'no' } : {}) }, c.label))) as HTMLSelectElement;
    sel.value = o.value;
    sel.addEventListener('change', () => o.onChange(sel.value));
    return h('div', { class: 'field' },
      h('label', { class: 'lbl', for: o.id }, o.label), sel,
      h('div', { class: 'help', id: `${o.id}-help` }, o.help));
  }

  function serviceField(): HTMLElement {
    // the two the planner knows (PR 319) when the meta lists none
    const guessed = serviceGuessed && serviceOf(current!) === SERVICE.freight;
    return choiceField({
      key: SERVICE.key, id: 'train-service', label: t('builder.service'),
      help: guessed ? t('builder.serviceGuessed') : t('builder.serviceHelp'),
      fallback: [{ iri: SERVICE.passenger, label: t('builder.servicePassenger') }, { iri: SERVICE.freight, label: t('builder.serviceFreight') }],
      value: serviceOf(current!),
      onChange: (v) => { setService(v); serviceGuessed = false; serviceTouched = true; changed(); },
    });
  }

  /** The brake response time (rule brakeResponseTime, #315): seconds, empty means the planner's 2 s. */
  function responseField(): HTMLElement {
    const key = 'brakeResponseTime';
    const v = current!.values?.[key];
    const field = h('input', { id: 'train-response', class: 'fld num', type: 'number', min: '0', max: '120', step: '0.5', inputmode: 'decimal', value: v == null ? '' : String(v), 'aria-describedby': 'train-response-help train-response-err' }) as HTMLInputElement;
    const err = h('div', { class: 'err', id: 'train-response-err' });
    field.addEventListener('change', () => {
      const raw = field.value.trim();
      const n = Number(raw);
      if (raw && (!Number.isFinite(n) || n < 0 || n > 120)) { err.textContent = t('builder.responseBad'); field.setAttribute('aria-invalid', 'true'); return; }
      err.textContent = '';
      field.removeAttribute('aria-invalid');
      const values = { ...(current!.values ?? {}) };
      if (raw) values[key] = n; else delete values[key];
      current!.values = values;
      changed();
    });
    return h('div', { class: 'field' },
      h('label', { class: 'lbl', for: 'train-response' }, t('builder.response')), h('span', { class: 'unit-row' }, field, ' ', t('builder.seconds')),
      h('div', { class: 'help', id: 'train-response-help' }, t('builder.responseHelp')), err);
  }

  /** The stopping distance from the operator's own brake calculation and the speed it is from
   *  (rules stoppingDistance and stoppingDistanceSpeed, #349): entered as a pair, since the planner
   *  needs both. Without them the planner uses the emergency stopping distance declared for the
   *  vehicle types (ERATV 4.7.5) when every vehicle has one, from the train's maximum speed: the
   *  fields show those as placeholders. */
  function stoppingDistanceField(): HTMLElement {
    const DIST = 'stoppingDistance', SPEED = 'stoppingDistanceSpeed';
    const values = current!.values ?? {};
    const enteredDist = values[DIST] as number | undefined;
    const enteredSpeed = values[SPEED] as number | undefined;
    const rows = combined && !('error' in combined) ? combined.values : [];
    const declared = rows.find((r) => r.key === 'emergencyStoppingDistance')?.value;
    const maxSpeed = rows.find((r) => r.key === 'maxSpeed')?.value;
    const fromVehicles = enteredDist == null && typeof declared === 'number' && typeof maxSpeed === 'number'
      ? { d: declared, v: maxSpeed } : undefined;
    const draft = stopDraft?.train === current!.id ? stopDraft : undefined;
    const dist = h('input', {
      id: 'train-stop-dist', class: 'fld num', type: 'number', min: '1', max: '10000', step: '1', inputmode: 'decimal',
      value: draft ? draft.d : enteredDist == null ? '' : String(enteredDist), placeholder: fromVehicles ? String(Math.round(fromVehicles.d)) : '',
      'aria-describedby': 'train-stop-help train-stop-err',
    }) as HTMLInputElement;
    const speed = h('input', {
      id: 'train-stop-speed', class: 'fld num', type: 'number', min: '1', max: '500', step: '1', inputmode: 'decimal',
      value: draft ? draft.v : enteredSpeed == null ? '' : String(enteredSpeed), placeholder: fromVehicles ? String(Math.round(fromVehicles.v)) : '',
      'aria-describedby': 'train-stop-help train-stop-err',
    }) as HTMLInputElement;
    const half = (rd: string, rs: string) => (rd === '') !== (rs === '') ? t(rd === '' ? 'builder.stopNeedDist' : 'builder.stopNeedSpeed') : '';
    const err = h('div', { class: 'err', id: 'train-stop-err' }, draft ? half(draft.d, draft.v) : '');
    const update = () => {
      const rd = dist.value.trim(), rs = speed.value.trim();
      const d = Number(rd), v = Number(rs);
      const badD = rd !== '' && (!Number.isFinite(d) || d <= 0 || d > 10000);
      const badV = rs !== '' && (!Number.isFinite(v) || v <= 0 || v > 500);
      dist.toggleAttribute('aria-invalid', badD);
      speed.toggleAttribute('aria-invalid', badV);
      if (badD || badV) { err.textContent = t(badD ? 'builder.stopDistBad' : 'builder.stopSpeedBad'); return; }
      // the planner refuses one without the other: store the pair only when both are there
      err.textContent = half(rd, rs);
      stopDraft = err.textContent ? { train: current!.id, d: rd, v: rs } : undefined;
      const next = { ...(current!.values ?? {}) };
      if (rd !== '' && rs !== '') { next[DIST] = d; next[SPEED] = v; } else { delete next[DIST]; delete next[SPEED]; }
      if (next[DIST] === values[DIST] && next[SPEED] === values[SPEED]) return;
      current!.values = next;
      changed();
    };
    dist.addEventListener('change', update);
    speed.addEventListener('change', update);
    const help = enteredDist != null ? t('builder.stopEntered')
      : fromVehicles ? t('builder.stopDeclared', { m: num(fromVehicles.d, 0), kmh: num(fromVehicles.v, 0) })
      : t('builder.stopHelp');
    return h('fieldset', { class: 'field pair' },
      h('legend', { class: 'lbl' }, t('builder.stop')),
      h('span', { class: 'unit-row' },
        h('label', { class: 'sr', for: 'train-stop-dist' }, t('builder.stopDist')), dist, ' ', t('builder.metres'), ' ',
        h('span', { 'aria-hidden': 'true' }, t('builder.stopFrom')), h('label', { class: 'sr', for: 'train-stop-speed' }, t('builder.stopSpeed')), ' ', speed, ' ', t('builder.kmh')),
      h('div', { class: 'help', id: 'train-stop-help' }, help), err);
  }

  // ---------- combined values ----------
  function combinedTable(): HTMLElement | null {
    if (!current?.groups.length) return null;
    if (!combined) return h('p', { class: 'muted small', role: 'status' }, t('builder.combining'));
    if ('error' in combined) return h('p', { class: 'err', role: 'alert' }, combined.error);
    const name = (id: string) => current!.vehicles.find((v) => v.id === id)?.label ?? id;
    const rows = combined.values;
    const checked = rows.filter((r) => r.value !== null && r.value !== undefined).length;
    return h('div', { class: 'combined' },
      h('p', { class: 'small' }, ...rich('builder.checkable', { n: checked, total: rows.length })),
      h('table', { class: 'combined-table' },
        h('caption', { class: 'sr' }, t('builder.caption')),
        h('thead', {}, h('tr', {}, h('th', { scope: 'col' }, t('builder.rule')), h('th', { scope: 'col' }, t('builder.trainValue')), h('th', { scope: 'col' }, t('builder.setBy')))),
        h('tbody', {}, ...rows.map((r) => h('tr', {},
          h('th', { scope: 'row', translate: 'no' }, ruleLabel(r.key)),
          h('td', {}, r.applicable === false ? h('span', { class: 'muted' }, t('builder.notApplicable'))
            : r.value === null || r.value === undefined ? h('span', { class: 'muted' }, t('builder.notChecked')) : h('span', { translate: 'no' }, valueText(r.value))),
          h('td', r.set_by?.length ? { translate: 'no' } : {}, r.set_by?.length ? r.set_by.map(name).join(', ') : h('span', { class: 'muted' }, '–')))))));
  }

  function draw() {
    const focused = document.activeElement as HTMLElement | null;
    const active = focused?.id;
    // Vehicle rows have no id: keep the focus on the row at the same place (a combine reply redraws).
    const activeGroup = focused && root.contains(focused) && focused.matches('li[data-group]') ? focused.dataset.group : undefined;
    const scrollTop = root.querySelector('.groups')?.scrollTop;
    const parts: (HTMLElement | null)[] = [h('h3', { id: 'trains-title', class: 'lbl' }, t('builder.yourTrains', { n: trains.length }))];
    // The list of trains, and how to start one.
    const pick = h('select', { class: 'fld', 'aria-label': t('builder.open') },
      h('option', { value: '' }, trains.length ? t('builder.openPrompt') : t('builder.noTrains')),
      trains.length ? h('optgroup', { label: t('builder.yours') }, ...trains.map((x) => h('option', { value: `own:${x.id}`, translate: 'no' }, x.label))) : null,
      h('optgroup', { label: t('builder.fromExample') }, ...exampleTrains.map((x) => h('option', { value: `ex:${x.id}`, translate: 'no' }, x.label))));
    pick.value = current && trains.some((x) => x.id === current!.id) ? `own:${current.id}` : '';
    pick.addEventListener('change', () => {
      const [src, id] = pick.value.split(':');
      if (src === 'own') open(trains.find((x) => x.id === id) ?? null);
      if (src === 'ex') { const ex = exampleTrains.find((x) => x.id === id)!; open({ ...structuredClone(ex), id: newId('t'), label: ex.label.replace(/ \(example\)$/, '') }); dirty = true; draw(); }
    });
    const fresh = h('button', { type: 'button', class: 'btn' }, t('builder.new'));
    fresh.addEventListener('click', () => { open({ id: newId('t'), label: t('builder.new'), vehicles: [], groups: [] }); dirty = true; draw(); root.querySelector<HTMLInputElement>('#train-name')?.select(); });
    parts.push(h('div', { class: 'row' }, pick, fresh));

    if (current) {
      const nameField = h('input', { id: 'train-name', class: 'fld', value: current.label });
      nameField.addEventListener('input', () => { current!.label = nameField.value; dirty = true; note = ''; });
      const add = h('select', { class: 'fld', id: 'add-vehicle' }, h('option', { value: '' }, t('builder.addPrompt')),
        ...catalogue().map((v) => h('option', { value: v.id, translate: 'no' }, v.label)));
      add.addEventListener('change', () => { if (add.value) { addVehicle(add.value); root.querySelector<HTMLSelectElement>('#add-vehicle')?.focus(); } });
      const rev = h('button', { type: 'button', class: 'btn small', title: t('builder.reverseTitle'), disabled: current.groups.length < 2 }, t('builder.reverse'));
      rev.addEventListener('click', reverse);
      const saveBtn = h('button', { type: 'button', class: 'btn pri small' }, t('builder.save'));
      saveBtn.addEventListener('click', save);
      const del = h('button', { type: 'button', class: 'link' }, trains.some((x) => x.id === current!.id) ? t('builder.delete') : t('builder.discard'));
      del.addEventListener('click', remove);
      const lead = current.groups.findIndex((g) => g.roles?.includes('leading_cab'));
      parts.push(
        h('div', { class: 'train-edit' },
          h('div', {}, h('label', { class: 'lbl', for: 'train-name' }, t('builder.name')), nameField),
          serviceField(),
          responseField(),
          stoppingDistanceField(),
          current.groups.length ? drawing() : h('p', { class: 'muted small' }, t('builder.empty')),
          lead > 0 ? h('p', { class: 'err' }, t('builder.cabNotFront')) : null,
          current.groups.length && lead < 0 ? h('p', { class: 'help' }, t('builder.noCab')) : null,
          h('ol', { class: 'groups', 'aria-label': t('builder.vehicles') }, ...current.groups.map(groupLine)),
          current.groups.length > 1 ? h('p', { class: 'help' }, t('builder.reorder')) : null,
          h('div', { class: 'row' }, h('label', { class: 'sr', for: 'add-vehicle' }, t('builder.add')), add, rev),
          combinedTable(),
          deriveBox(),
          h('div', { class: 'row' }, saveBtn, del, dirty ? h('span', { class: 'muted small' }, t('builder.unsaved')) : null),
          note ? h('p', { class: 'small', role: 'status' }, note) : null));
    }
    root.replaceChildren(...parts.filter((x): x is HTMLElement => !!x));
    const g = root.querySelector('.groups');
    if (g && scrollTop) g.scrollTop = scrollTop;
    if (active && root.contains(document.getElementById(active))) document.getElementById(active)!.focus(); // keep the place after a redraw
    else if (activeGroup !== undefined) root.querySelector<HTMLElement>(`li[data-group="${activeGroup}"]`)?.focus();
  }

  draw();
  return root;
}
