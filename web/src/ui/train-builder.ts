// The train builder: a train composed from vehicles, front to back, as RINF Atlas's train editor
// (rinf-atlas web/src/train-editor.ts @ 46923b5). A drawing to scale (direction of travel,
// leading cab, raised pantographs; long runs of one vehicle folded), one line per group of
// identical vehicles with its count, traction or load, and roles, and the train's combined value
// per rule with the vehicles that set it (POST /api/trains/combine). Reordering works by drag,
// by buttons and with Alt+Arrow keys. Trains are kept in this browser (ADR 0007).
import { api, lastMeta, PlannerError, type CombinedTrain, type CombinedValue, type Train, type Vehicle, type VehicleGroup } from '../api/client';
import { asVehicle, exampleTrains, savedTrains, saveTrains, savedVehicles } from '../state/storage';
import { h } from './dom';

const DEFAULT_LENGTH = 20; // m, a vehicle without a length in the drawing
const PX_PER_M = 4;
const FOLD = 3; // a group with more vehicles than this is folded in the drawing
const NO_COMMON = 'urn:rinf-routing:no-common-value';
const fmt = new Intl.NumberFormat('en', { maximumFractionDigits: 2 });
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
  const n = v?.values?.length;
  return typeof n === 'number' && n > 0 ? n : null;
};

const ruleLabel = (key: string) => lastMeta()?.rules.find((r) => r.key === key)?.label ?? key.replace(/([a-z])([A-Z])/g, '$1 $2').replace(/^./, (c) => c.toUpperCase());

function valueText(v: CombinedValue['value']): string {
  if (v === null || v === undefined) return '';
  if (Array.isArray(v)) return (v as (string | number)[]).includes(NO_COMMON) ? 'none in common' : v.map((x) => (typeof x === 'number' ? fmt.format(x) : String(x).split(/[/#]/).pop())).join(', ');
  if (typeof v === 'boolean') return v ? 'Yes' : 'No';
  return typeof v === 'number' ? fmt.format(v) : String(v);
}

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

  const vehicleOf = (id: string) => current?.vehicles.find((v) => v.id === id);
  const groupName = (g: VehicleGroup) => vehicleOf(g.vehicle)?.label ?? 'Missing vehicle';

  function changed() {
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
        const st = e instanceof PlannerError ? e.status : 0;
        combined = { error: st === 422 ? 'The planner did not accept this train: a value has the wrong shape.' : st ? `The combined values could not be computed (error ${st}).` : 'The planner cannot be reached, so the combined values are not shown.' };
        draw();
      },
    );
  }

  function open(t: Train | null) {
    current = t ? structuredClone(t) : null;
    derivePicked = null;
    dirty = false;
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
    current.label = current.label.trim() || 'Unnamed train';
    // Keep only the vehicles a group still uses.
    current.vehicles = current.vehicles.filter((v) => current!.groups.some((g) => g.vehicle === v.id));
    const i = trains.findIndex((t) => t.id === current!.id);
    trains = i < 0 ? [...trains, structuredClone(current)] : trains.map((t, j) => (j === i ? structuredClone(current!) : t));
    const ok = saveTrains(trains);
    dirty = !ok;
    note = ok ? `Saved “${current.label}”. It is offered on the Plan screen.` : 'This browser refused to store the train (storage full or blocked).';
    draw();
  }

  function remove() {
    if (!current) return;
    trains = trains.filter((t) => t.id !== current!.id);
    saveTrains(trains);
    open(null);
  }

  // ---------- the drawing ----------
  function drawing(): HTMLElement {
    const t = current!;
    const strip = h('div', { class: 'train-strip' });
    let k = 1;
    t.groups.forEach((g, gi) => {
      const v = vehicleOf(g.vehicle);
      const len = lengthOf(v);
      const w = Math.max(44, Math.round((len ?? DEFAULT_LENGTH) * PX_PER_M));
      const count = g.count ?? 1;
      const shown = count > FOLD ? [0, 1, count - 1] : [...Array(count).keys()];
      for (const j of shown) {
        if (count > FOLD && j === count - 1) strip.append(h('div', { class: 'tv fold' }, `… ${count - 3} more`));
        const cab = j === 0 && g.roles?.includes('leading_cab');
        const tail = gi === t.groups.length - 1 && j === count - 1;
        strip.append(h('div', { class: `tv${g.kind === 'traction' ? ' traction' : ''}${cab ? ' cab' : ''}${tail ? ' tail' : ''}${len ? '' : ' no-length'}`, style: `width:${w}px`, title: `${groupName(g)}${len ? `, ${fmt.format(len)} m` : ', no length: drawn as 20 m'}` },
          g.roles?.includes('pantograph_raised') ? h('span', { class: 'tv-panto' }) : null,
          h('span', { class: 'tv-name' }, `${k + j}`),
          h('span', { class: 'tv-axles' }, h('i'), h('i'), h('i'), h('i'))));
      }
      k += count;
    });
    const total = t.groups.reduce((s, g) => s + (lengthOf(vehicleOf(g.vehicle)) ?? 0) * (g.count ?? 1), 0);
    const n = t.groups.reduce((s, g) => s + (g.count ?? 1), 0);
    const missing = t.groups.some((g) => !lengthOf(vehicleOf(g.vehicle)));
    return h('figure', { class: 'train-drawing' },
      h('div', { class: 'train-dir', 'aria-hidden': 'true' }, '◀ Direction of travel'),
      h('div', { class: 'train-strip-wrap', 'aria-hidden': 'true' }, strip),
      h('figcaption', { class: 'muted small' }, `${n} vehicle${n === 1 ? '' : 's'}`, total ? ` · about ${fmt.format(total)} m${missing ? ' without the vehicles that have no length' : ''}` : '', '. Drawn to scale, front on the left.'));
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
    const kind = h('select', { id: `${id}-kind`, class: 'fld' }, h('option', { value: 'traction' }, 'Traction'), h('option', { value: 'load' }, 'Load'));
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
    const li = h('li', { class: 'group', 'data-group': String(gi), tabindex: '0', draggable: 'true', 'aria-label': `${gi + 1}. ${groupName(g)}, ${g.count ?? 1} ×, ${g.kind === 'traction' ? 'traction' : 'load'}` },
      h('div', { class: 'group-head' },
        h('span', { class: 'grip', 'aria-hidden': 'true' }, '⋮⋮'),
        h('b', {}, groupName(g)),
        h('span', { class: 'spacer' }),
        btn(`Move ${groupName(g)} towards the front`, '↑', () => move(gi, gi - 1, true), gi === 0),
        btn(`Move ${groupName(g)} towards the back`, '↓', () => move(gi, gi + 1, true), gi === last),
        btn(`Remove ${groupName(g)}`, '×', () => { current!.groups.splice(gi, 1); changed(); })),
      h('div', { class: 'group-fields' },
        h('span', { class: 'fld-inline' }, h('label', { for: `${id}-count` }, 'Count'), count),
        h('span', { class: 'fld-inline' }, h('label', { for: `${id}-kind` }, 'Kind'), kind),
        role('leading_cab', 'Leading cab'),
        role('pantograph_raised', 'Pantograph raised')));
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
    const t = current!;
    const load = t.groups.filter((g) => g.kind !== 'traction');
    const own = t.groups.filter((g) => g.kind === 'traction');
    if (!load.length || !own.length) return null;
    // My locomotives: my vehicles and the traction of my trains, without this train's own.
    const seen = new Set(own.map((g) => g.vehicle));
    const locos: Vehicle[] = [];
    for (const v of [...savedVehicles(), ...trains.flatMap((x) => x.groups.filter((g) => g.kind === 'traction').map((g) => x.vehicles.find((y) => y.id === g.vehicle)).filter((y): y is Vehicle => !!y))]) {
      if (seen.has(v.id) || !isTraction(v, trains)) continue;
      seen.add(v.id);
      locos.push(v);
    }
    const box = h('details', { class: 'derive', id: 'derive', open: deriveOpen }, h('summary', {}, 'Derive trains: this load with my other locomotives'));
    box.addEventListener('toggle', () => { deriveOpen = box.open; });
    if (!locos.length) {
      box.append(h('p', { class: 'help' }, 'No other locomotives yet. Add one on this screen (ERATV or New vehicle), or use one as traction in another train.'));
      return box;
    }
    derivePicked ??= new Set(locos.map((v) => v.id));
    const boxes = locos.map((v, i) => {
      const c = h('input', { type: 'checkbox', id: `derive-${i}`, checked: derivePicked!.has(v.id) }) as HTMLInputElement;
      c.addEventListener('change', () => { if (c.checked) derivePicked!.add(v.id); else derivePicked!.delete(v.id); });
      return h('div', { class: 'opt' }, c, h('label', { for: `derive-${i}` }, v.label ?? v.id));
    });
    const go = h('button', { type: 'button', class: 'btn small', id: 'derive-go' }, 'Create the trains');
    go.addEventListener('click', () => derive(locos.filter((v) => derivePicked!.has(v.id))));
    box.append(
      h('p', { class: 'help', id: 'derive-help' }, `Each new train keeps this train’s load (${load.map((g) => `${g.count ?? 1} × ${groupName(g)}`).join(', ')}) and puts the locomotive in place of ${own.map(groupName).join(' and ')}, with the same count and roles. The planner can then change traction between them.`),
      h('fieldset', { class: 'derive-list', 'aria-describedby': 'derive-help' }, h('legend', { class: 'lbl' }, 'Locomotives'), ...boxes),
      go);
    return box;
  }

  function derive(locos: Vehicle[]) {
    const t = current!;
    if (!locos.length) { note = 'Tick at least one locomotive.'; draw(); return; }
    const base = t.label.trim() || 'Unnamed train';
    const made: string[] = [];
    const skipped: string[] = [];
    for (const loco of locos) {
      const label = `${base} with ${loco.label ?? loco.id}`;
      if (trains.some((x) => x.label === label)) { skipped.push(label); continue; }
      const own = new Set(t.groups.filter((g) => g.kind === 'traction').map((g) => g.vehicle));
      const groups = t.groups.map((g) => (g.kind === 'traction' ? { ...structuredClone(g), vehicle: loco.id } : structuredClone(g)));
      const vehicles = [...t.vehicles.filter((v) => !own.has(v.id) && groups.some((g) => g.vehicle === v.id)).map((v) => structuredClone(v)), structuredClone(asVehicle(loco))];
      trains = [...trains, { id: newId('t'), label, vehicles, groups, ...(t.values ? { values: structuredClone(t.values) } : {}) }];
      made.push(label);
    }
    const ok = !made.length || saveTrains(trains);
    if (!ok) trains = savedTrains();
    note = !ok ? 'This browser refused to store the trains (storage full or blocked).'
      : `${made.length ? `Created ${made.length} train${made.length === 1 ? '' : 's'}: ${made.join('; ')}. They are offered on the Plan screen.` : 'No new trains.'}${skipped.length ? ` Already there: ${skipped.join('; ')}.` : ''}`;
    draw();
    root.querySelector<HTMLElement>('#derive-go')?.focus();
  }

  // ---------- combined values ----------
  function combinedTable(): HTMLElement | null {
    if (!current?.groups.length) return null;
    if (!combined) return h('p', { class: 'muted small', role: 'status' }, 'Combining the vehicles…');
    if ('error' in combined) return h('p', { class: 'err', role: 'alert' }, combined.error);
    const name = (id: string) => current!.vehicles.find((v) => v.id === id)?.label ?? id;
    const rows = combined.values;
    const checked = rows.filter((r) => r.value !== null && r.value !== undefined).length;
    return h('div', { class: 'combined' },
      h('p', { class: 'small' }, h('b', {}, `${checked} of ${rows.length} rules`), ' can be checked for this train. An empty value means the rule is not checked.'),
      h('table', { class: 'combined-table' },
        h('caption', { class: 'sr' }, 'The train’s value per rule'),
        h('thead', {}, h('tr', {}, h('th', { scope: 'col' }, 'Rule'), h('th', { scope: 'col' }, 'Train value'), h('th', { scope: 'col' }, 'Set by'))),
        h('tbody', {}, ...rows.map((r) => h('tr', {},
          h('th', { scope: 'row' }, ruleLabel(r.key)),
          h('td', {}, r.applicable === false ? h('span', { class: 'muted' }, 'not applicable: no vehicle it is about')
            : r.value === null || r.value === undefined ? h('span', { class: 'muted' }, 'not checked: a vehicle has no value') : valueText(r.value)),
          h('td', {}, r.set_by?.length ? r.set_by.map(name).join(', ') : h('span', { class: 'muted' }, '–')))))));
  }

  function draw() {
    const focused = document.activeElement as HTMLElement | null;
    const active = focused?.id;
    // Vehicle rows have no id: keep the focus on the row at the same place (a combine reply redraws).
    const activeGroup = focused && root.contains(focused) && focused.matches('li[data-group]') ? focused.dataset.group : undefined;
    const scrollTop = root.querySelector('.groups')?.scrollTop;
    const parts: (HTMLElement | null)[] = [h('h3', { id: 'trains-title', class: 'lbl' }, `Your trains (${trains.length})`)];
    // The list of trains, and how to start one.
    const pick = h('select', { class: 'fld', 'aria-label': 'Open a train' },
      h('option', { value: '' }, trains.length ? 'Open a train…' : 'No trains yet'),
      trains.length ? h('optgroup', { label: 'Your trains' }, ...trains.map((t) => h('option', { value: `own:${t.id}` }, t.label))) : null,
      h('optgroup', { label: 'Start from an example' }, ...exampleTrains.map((t) => h('option', { value: `ex:${t.id}` }, t.label))));
    pick.value = current && trains.some((t) => t.id === current!.id) ? `own:${current.id}` : '';
    pick.addEventListener('change', () => {
      const [src, id] = pick.value.split(':');
      if (src === 'own') open(trains.find((t) => t.id === id) ?? null);
      if (src === 'ex') { const ex = exampleTrains.find((t) => t.id === id)!; open({ ...structuredClone(ex), id: newId('t'), label: ex.label.replace(/ \(example\)$/, '') }); dirty = true; draw(); }
    });
    const fresh = h('button', { type: 'button', class: 'btn' }, 'New train');
    fresh.addEventListener('click', () => { open({ id: newId('t'), label: 'New train', vehicles: [], groups: [] }); dirty = true; draw(); root.querySelector<HTMLInputElement>('#train-name')?.select(); });
    parts.push(h('div', { class: 'row' }, pick, fresh));

    if (current) {
      const nameField = h('input', { id: 'train-name', class: 'fld', value: current.label });
      nameField.addEventListener('input', () => { current!.label = nameField.value; dirty = true; note = ''; });
      const add = h('select', { class: 'fld', id: 'add-vehicle' }, h('option', { value: '' }, 'Add a vehicle at the back…'),
        ...catalogue().map((v) => h('option', { value: v.id }, v.label)));
      add.addEventListener('change', () => { if (add.value) { addVehicle(add.value); root.querySelector<HTMLSelectElement>('#add-vehicle')?.focus(); } });
      const rev = h('button', { type: 'button', class: 'btn small', title: 'Turn the train around: the tail becomes the front', disabled: current.groups.length < 2 }, '⇄ Reverse');
      rev.addEventListener('click', reverse);
      const saveBtn = h('button', { type: 'button', class: 'btn pri small' }, 'Save train');
      saveBtn.addEventListener('click', save);
      const del = h('button', { type: 'button', class: 'link' }, trains.some((t) => t.id === current!.id) ? 'Delete this train' : 'Discard');
      del.addEventListener('click', remove);
      const lead = current.groups.findIndex((g) => g.roles?.includes('leading_cab'));
      parts.push(
        h('div', { class: 'train-edit' },
          h('div', {}, h('label', { class: 'lbl', for: 'train-name' }, 'Name'), nameField),
          current.groups.length ? drawing() : h('p', { class: 'muted small' }, 'No vehicles yet. Add the leading vehicle first, then the rest from front to back.'),
          lead > 0 ? h('p', { class: 'err' }, 'The leading cab is not at the front of the train.') : null,
          current.groups.length && lead < 0 ? h('p', { class: 'help' }, 'No leading cab: rules about the cab use the first vehicle.') : null,
          h('ol', { class: 'groups', 'aria-label': 'Vehicles, front to back' }, ...current.groups.map(groupLine)),
          current.groups.length > 1 ? h('p', { class: 'help' }, 'Reorder by dragging, with the arrow buttons, or with Alt+Up and Alt+Down on a line.') : null,
          h('div', { class: 'row' }, h('label', { class: 'sr', for: 'add-vehicle' }, 'Add a vehicle'), add, rev),
          combinedTable(),
          deriveBox(),
          h('div', { class: 'row' }, saveBtn, del, dirty ? h('span', { class: 'muted small' }, 'Not saved yet') : null),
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
