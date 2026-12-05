// Drivers (#196): who may drive what and where, kept in this browser only (ADR 0007, ADR 0016).
// A list with filter by pool, an editor per driver (vehicles, route knowledge, train protection
// systems, languages) and JSON import and export. Sections of line can be picked on the map.
import * as maplibregl from 'maplibre-gl';
import { lastMeta, whenMeta, type Place } from '../api/client';
import { placeName } from '../api/places';
import { cleanDriver, driversJson, LEVELS, newDriverId, parseDrivers, savedDrivers, saveDrivers, type LanguageLevel, type RouteKnowledge, type SavedDriver, type SystemCompetence, type LanguageSkill, type VehicleCompetence } from '../state/drivers';
import { savedVehicles } from '../state/storage';
import { h } from '../ui/dom';
import { placeField, type PlaceValue } from '../ui/place-field';
import type { ScreenDef } from './index';

const LANGS = ['bg', 'cs', 'da', 'de', 'el', 'en', 'es', 'et', 'fi', 'fr', 'ga', 'hr', 'hu', 'it', 'lb', 'lt', 'lv', 'mt', 'nl', 'no', 'pl', 'pt', 'ro', 'sk', 'sl', 'sv'];
const COUNTRIES = ['AT', 'BE', 'BG', 'CH', 'CZ', 'DE', 'DK', 'EE', 'ES', 'FI', 'FR', 'GR', 'HR', 'HU', 'IE', 'IT', 'LT', 'LU', 'LV', 'NL', 'NO', 'PL', 'PT', 'RO', 'SE', 'SI', 'SK'];
const langName = new Intl.DisplayNames(['en'], { type: 'language' });
const regionName = new Intl.DisplayNames(['en'], { type: 'region' });
const lastPart = (iri: string) => decodeURIComponent(iri.replace(/[#/]+$/, '').split(/[#/]/).pop() || iri);
const plural = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;

/** Train protection and signalling systems a driver can be trained on: the options of the rules'
 *  vehicle parameters in the Signalling group (ADR 0016, `systems`). */
function systemOptions(): { group: string; values: { iri: string; label: string }[] }[] {
  const seen = new Set<string>();
  return (lastMeta()?.rules ?? []).flatMap((r) => (r.vehicle ?? []))
    .filter((p) => p.group === 'Signalling' && p.values?.length)
    .map((p) => ({ group: p.label, values: p.values!.filter((v) => !v.without && !seen.has(v.iri) && seen.add(v.iri)).map((v) => ({ iri: v.iri, label: v.label })) }))
    .filter((g) => g.values.length);
}

function download(name: string, text: string) {
  const url = URL.createObjectURL(new Blob([text], { type: 'application/json' }));
  const a = h('a', { href: url, download: name });
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

let seq = 0;
const keys = new WeakMap<object, string>();
/** A stable id prefix per row, so focus can return to a row's control after a redraw. */
const keyOf = (item: object, p: string) => keys.get(item) ?? (keys.set(item, `${p}-${++seq}`), keys.get(item)!);

export const driversScreen: ScreenDef = {
  id: 'drivers',
  label: 'Drivers',
  render(panel, { map }) {
    let alive = true;
    let cleanupEditor: (() => void) | null = null;
    const heading = h('h2', { id: 'screen-title', tabindex: '-1' }, 'Drivers');
    const intro = h('p', { class: 'help' }, 'Who may drive what and where. Drivers stay in this browser: they are never put in a link, and leave it only when you export them.');
    const status = h('div', { class: 'drv-status', role: 'status' });
    const body = h('div', { class: 'drivers' });
    panel.replaceChildren(heading, intro, status, body);
    const say = (text: string, ...extra: Node[]) => status.replaceChildren(text, ...extra);

    let pool = '';
    function list(focus?: string) {
      cleanupEditor?.();
      cleanupEditor = null;
      const all = savedDrivers();
      const pools = [...new Set(all.map((d) => d.pool).filter((p): p is string => !!p))].sort();
      if (pool && !pools.includes(pool)) pool = '';
      const shown = all.filter((d) => !pool || d.pool === pool).sort((a, b) => a.code.localeCompare(b.code));

      const add = h('button', { type: 'button', class: 'btn pri', id: 'drv-new' }, 'New driver');
      add.addEventListener('click', () => edit(null));
      const filter = pools.length ? (() => {
        const sel = h('select', { id: 'drv-pool', class: 'fld' }, h('option', { value: '' }, `All pools (${all.length})`), ...pools.map((p) => h('option', { value: p }, `${p} (${all.filter((d) => d.pool === p).length})`))) as HTMLSelectElement;
        sel.value = pool;
        sel.addEventListener('change', () => { pool = sel.value; list('drv-pool'); });
        return h('div', { class: 'field' }, h('label', { for: 'drv-pool', class: 'lbl' }, 'Pool'), sel);
      })() : null;

      const items = shown.map((d) => {
        const editBtn = h('button', { type: 'button', class: 'btn small', id: `drv-edit-${d.id}`, 'aria-label': `Edit ${d.code}` }, 'Edit');
        editBtn.addEventListener('click', () => edit(d));
        const del = h('button', { type: 'button', class: 'btn small', 'aria-label': `Remove ${d.code}` }, 'Remove');
        del.addEventListener('click', () => remove(d));
        const facts = [
          d.category === 'A' ? 'Category A' : 'Category B',
          d.pool ? `pool ${d.pool}` : '',
          plural(d.vehicles?.length ?? 0, 'vehicle'),
          plural(d.routes?.length ?? 0, 'route'),
          plural(d.systems?.length ?? 0, 'system'),
          (d.languages ?? []).map((l) => `${l.lang.toUpperCase()} ${l.level}`).join(', '),
        ].filter(Boolean).join(' · ');
        return h('li', { class: 'drv-card' },
          h('div', { class: 'drv-head' }, h('h3', {}, d.code, d.name ? h('span', { class: 'muted' }, ` · ${d.name}`) : null), h('div', { class: 'row' }, editBtn, del)),
          h('p', { class: 'muted small' }, facts));
      });

      const exp = h('button', { type: 'button', class: 'btn small' }, 'Export as JSON');
      exp.addEventListener('click', () => {
        if (!all.length) return say('There are no drivers to export yet.');
        download('drivers.json', driversJson(all));
        say(`Exported ${plural(all.length, 'driver')} to drivers.json. The file holds personal data: keep it safe.`);
      });
      const file = h('input', { type: 'file', id: 'drv-import', class: 'fld', accept: '.json,application/json' }) as HTMLInputElement;
      file.addEventListener('change', async () => {
        const f = file.files?.[0];
        if (!f) return;
        try {
          if (f.size > 5_000_000) throw new Error('the file is larger than 5 MB');
          const got = parseDrivers(await f.text());
          const have = savedDrivers();
          let added = 0;
          let replaced = 0;
          for (const d of got) {
            const i = have.findIndex((x) => x.id === d.id || x.code === d.code);
            if (i >= 0) { have[i] = { ...d, id: have[i].id }; replaced++; } else { have.push(d); added++; }
          }
          if (!saveDrivers(have)) throw new Error('this browser refused to store them');
          list('drv-import');
          say(`Imported ${plural(added, 'new driver')}${replaced ? ` and updated ${plural(replaced, 'driver')} with the same code` : ''}.`);
        } catch (e) {
          say(`The file could not be imported: ${e instanceof SyntaxError ? 'it is not JSON' : (e as Error).message}.`);
          file.value = '';
        }
      });

      body.replaceChildren(
        h('div', { class: 'row drv-actions' }, add),
        filter ?? '',
        shown.length ? h('ul', { class: 'drv-list', 'aria-label': `Drivers (${shown.length})` }, ...items)
          : h('p', { class: 'muted' }, all.length ? 'No driver in this pool.' : 'No drivers yet. Add one, or import a JSON file.'),
        h('section', { class: 'drv-files', 'aria-labelledby': 'drv-files-title' },
          h('h3', { id: 'drv-files-title' }, 'Files'),
          h('div', { class: 'row' }, exp),
          h('label', { for: 'drv-import', class: 'lbl' }, 'Import a file'), file,
          h('p', { class: 'help' }, 'A JSON list of drivers, as exported here. A driver with the same code is updated.')),
      );
      if (focus) (document.getElementById(focus) ?? heading).focus();
    }

    function remove(d: SavedDriver) {
      const before = savedDrivers();
      saveDrivers(before.filter((x) => x.id !== d.id));
      list();
      const undo = h('button', { type: 'button', class: 'link' }, 'Undo');
      undo.addEventListener('click', () => { saveDrivers(before); list(`drv-edit-${d.id}`); say(`${d.code} is back.`); });
      say(`Removed ${d.code}. `, undo);
      (document.getElementById('drv-new') as HTMLElement | null)?.focus();
    }

    function edit(existing: SavedDriver | null) {
      const d: SavedDriver = structuredClone(existing ?? { id: newDriverId(), code: '', category: 'B', vehicles: [], routes: [], systems: [], languages: [] });
      d.vehicles ??= []; d.routes ??= []; d.systems ??= []; d.languages ??= [];
      const labels: Record<string, string> = { ...(d.labels ?? {}) };
      const errors = h('div', { class: 'err-summary', role: 'alert', hidden: true });

      // Basics.
      const field = (id: string, label: string, value: string, help?: string, attrs: Record<string, string | boolean> = {}) => {
        const input = h('input', { id, class: 'fld', type: 'text', ...attrs, ...(help ? { 'aria-describedby': `${id}-help ${id}-err` } : { 'aria-describedby': `${id}-err` }) }) as HTMLInputElement;
        input.value = value;
        return { input, el: h('div', { class: 'field' }, h('label', { for: id, class: 'lbl' }, label), input, help ? h('div', { class: 'help', id: `${id}-help` }, help) : null, h('div', { class: 'err', id: `${id}-err` })) };
      };
      const code = field('drv-code', 'Code', d.code, 'What you call the driver. A staff number or initials are enough.', { required: true, maxlength: '100', autocomplete: 'off' });
      const name = field('drv-name', 'Name (optional)', d.name ?? '', 'Kept in this browser; never needed by the planner.', { maxlength: '200', autocomplete: 'off' });
      const pools = [...new Set(savedDrivers().map((x) => x.pool).filter(Boolean))] as string[];
      const poolF = field('drv-pool-name', 'Pool (optional)', d.pool ?? '', 'A group name to filter on, such as a depot.', { maxlength: '100', list: 'drv-pools', autocomplete: 'off' });
      const poolList = h('datalist', { id: 'drv-pools' }, ...pools.map((p) => h('option', { value: p })));
      const cat = (v: 'A' | 'B', label: string, help: string) => {
        const r = h('input', { type: 'radio', name: 'drv-cat', id: `drv-cat-${v}`, value: v }) as HTMLInputElement;
        r.checked = (d.category ?? 'B') === v;
        r.addEventListener('change', () => { if (r.checked) d.category = v; });
        return h('div', { class: 'opt' }, r, h('label', { for: `drv-cat-${v}` }, label, h('span', { class: 'help' }, ` ${help}`)));
      };
      const category = h('fieldset', { class: 'drv-fs' }, h('legend', { class: 'lbl' }, 'Licence category'), cat('A', 'A', 'shunting and works trains'), cat('B', 'B', 'passenger and freight trains'));

      // A repeatable list of rows.
      function rows<T>(opts: { id: string; title: string; help: string; addText: string; items: T[]; blank: () => T; row: (item: T, i: number) => Node[] }) {
        const box = h('fieldset', { class: 'drv-fs', id: opts.id });
        const draw = (focusLast = false) => {
          const add = h('button', { type: 'button', class: 'link' }, opts.addText);
          add.addEventListener('click', () => { opts.items.push(opts.blank()); draw(true); });
          box.replaceChildren(
            h('legend', { class: 'lbl' }, opts.title),
            h('p', { class: 'help' }, opts.help),
            opts.items.length ? h('ol', { class: 'drv-rows' }, ...opts.items.map((it, i) => {
              const rm = h('button', { type: 'button', class: 'btn small', 'aria-label': `Remove ${opts.title.toLowerCase()} ${i + 1}` }, 'Remove');
              rm.addEventListener('click', () => { opts.items.splice(i, 1); draw(); add.focus(); });
              return h('li', { class: 'drv-row' }, ...opts.row(it, i), rm);
            })) : '',
            add,
          );
          if (focusLast) (box.querySelector('.drv-row:last-of-type select, .drv-row:last-of-type input') as HTMLElement | null)?.focus();
          return add;
        };
        return { box, draw };
      }
      const until = (it: { valid_until?: string | null }, id: string) => {
        const inp = h('input', { type: 'date', id, class: 'fld' }) as HTMLInputElement;
        inp.value = it.valid_until ?? '';
        inp.addEventListener('change', () => { it.valid_until = inp.value || null; });
        return h('div', { class: 'field small' }, h('label', { for: id, class: 'lbl' }, 'Valid until'), inp);
      };
      const select = (id: string, label: string, value: string, options: [string, string][], onChange: (v: string) => void, groups?: { group: string; values: [string, string][] }[]) => {
        const s = h('select', { id, class: 'fld' }) as HTMLSelectElement;
        for (const [v, t] of options) s.append(h('option', { value: v }, t));
        for (const g of groups ?? []) s.append(h('optgroup', { label: g.group }, ...g.values.map(([v, t]) => h('option', { value: v }, t))));
        s.value = value;
        s.addEventListener('change', () => onChange(s.value));
        return h('div', { class: 'field' }, h('label', { for: id, class: 'lbl' }, label), s);
      };
      const text = (id: string, label: string, value: string, onInput: (v: string) => void, attrs: Record<string, string> = {}) => {
        const inp = h('input', { type: 'text', id, class: 'fld', autocomplete: 'off', ...attrs }) as HTMLInputElement;
        inp.value = value;
        inp.addEventListener('input', () => onInput(inp.value.trim()));
        return h('div', { class: 'field' }, h('label', { for: id, class: 'lbl' }, label), inp);
      };

      // Vehicles.
      const myVehicles = savedVehicles();
      type VKind = 'vehicle' | 'eratv' | 'series';
      const chosen = new WeakMap<VehicleCompetence, VKind>();
      const vKind = (v: VehicleCompetence): VKind => chosen.get(v) ?? (v.vehicle ? 'vehicle' : v.eratv ? 'eratv' : v.series != null || !myVehicles.length ? 'series' : 'vehicle');
      const vehicles = rows<VehicleCompetence>({
        id: 'drv-vehicles', title: 'Vehicles', help: 'Traction and vehicle types the driver may drive: one of your vehicles, an ERATV type or a series name.',
        addText: '+ Add a vehicle', items: d.vehicles!, blank: () => ({}),
        row: (v, i) => {
          const kind = vKind(v);
          const k = keyOf(v, 'veh');
          const kindSel = select(`${k}-kind`, `Vehicle ${i + 1}`, kind, [['vehicle', 'One of my vehicles'], ['eratv', 'ERATV type'], ['series', 'Series name']], (x) => {
            delete v.vehicle; delete v.eratv; delete v.series;
            chosen.set(v, x as VKind);
            if (x === 'vehicle' && myVehicles[0]) v.vehicle = myVehicles[0].id;
            vehicles.draw();
            (document.getElementById(`${k}-kind`) as HTMLElement | null)?.focus();
          });
          const value = kind === 'vehicle'
            ? (myVehicles.length
              ? select(`${k}-v`, 'Vehicle', v.vehicle ?? (v.vehicle = myVehicles[0].id), myVehicles.map((x) => [x.id, x.label ?? x.id]), (x) => { v.vehicle = x; })
              : h('p', { class: 'help' }, 'You have no vehicles yet: add them on the Trains screen, or pick ERATV type or series.'))
            : kind === 'eratv'
              ? text(`${k}-e`, 'ERATV type id', v.eratv ?? '', (x) => { v.eratv = x; }, { placeholder: '12-091-0001-4-001', inputmode: 'numeric' })
              : text(`${k}-s`, 'Series', v.series ?? '', (x) => { v.series = x; }, { placeholder: 'e.g. Vectron, BR 189' });
          return [kindSel, value, until(v, `${k}-until`)];
        },
      });

      // Route knowledge.
      let picking: RouteKnowledge | null = null;
      let pickNote: HTMLElement | null = null;
      const routes = rows<RouteKnowledge>({
        id: 'drv-routes', title: 'Route knowledge', help: 'Where the driver knows the route: a section of line (type it or pick it on the map), a national line, or every section between two places.',
        addText: '+ Add route knowledge', items: d.routes!, blank: () => ({ kind: 'section' as const }),
        row: (r, i) => {
          const k = keyOf(r, 'rt');
          const kindSel = select(`${k}-kind`, `Route ${i + 1}`, r.kind, [['section', 'Section of line'], ['line', 'National line'], ['between', 'Between two places']], (x) => {
            for (const key of ['section', 'line_id', 'country', 'from_op', 'to_op'] as const) delete r[key];
            r.kind = x as RouteKnowledge['kind'];
            routes.draw();
            (document.getElementById(`${k}-kind`) as HTMLElement | null)?.focus();
          });
          const out: Node[] = [kindSel];
          if (r.kind === 'section') {
            const pick = h('button', { type: 'button', class: 'btn small', 'aria-pressed': String(picking === r) }, picking === r ? 'Click a section on the map…' : 'Pick on the map');
            const shown = r.section ? labels[r.section] ?? lastPart(r.section) : '';
            const note = h('div', { class: 'help', 'aria-live': 'polite' }, shown ? `Section: ${shown}` : '');
            pick.addEventListener('click', () => {
              picking = picking === r ? null : r;
              pickNote = note;
              routes.draw();
              (document.querySelector(`#${k}-pick`) as HTMLElement | null)?.focus();
            });
            pick.id = `${k}-pick`;
            out.push(text(`${k}-sec`, 'Section of line IRI', r.section ?? '', (x) => { r.section = x; }, { placeholder: 'http://data.europa.eu/949/functionalInfrastructure/sectionsOfLine/…' }), h('div', { class: 'row' }, pick), note);
          } else if (r.kind === 'line') {
            out.push(text(`${k}-line`, 'Line number', r.line_id ?? '', (x) => { r.line_id = x; }, { maxlength: '40' }),
              select(`${k}-cc`, 'Country', r.country ?? '', [['', 'Choose…'], ...COUNTRIES.map((c): [string, string] => [c, `${regionName.of(c)} (${c})`])], (x) => { r.country = x || null; }));
          } else {
            const end = (key: 'from_op' | 'to_op', label: string) => {
              const iri = r[key];
              const value: PlaceValue = { place: iri ? { iri, label: labels[iri] ?? lastPart(iri) } as Place : null };
              return placeField({ label, help: 'An operational point by name or code.', value, onChange: (v) => { r[key] = v.place?.iri ?? null; if (v.place) labels[v.place.iri] = placeName(v.place); } }).el;
            };
            out.push(end('from_op', 'From'), end('to_op', 'To'));
          }
          out.push(until(r, `${k}-until`));
          return out;
        },
      });
      const onMapClick = (ev: maplibregl.MapMouseEvent) => {
        if (!picking) return;
        const p = ev.point;
        const hit = map.getLayer('rinf-sol') ? map.queryRenderedFeatures([[p.x - 6, p.y - 6], [p.x + 6, p.y + 6]], { layers: ['rinf-sol'] }) : [];
        const props = (hit[0]?.properties ?? {}) as Record<string, unknown>;
        const iri = typeof props.iri === 'string' ? props.iri : null;
        if (!iri) { if (pickNote) pickNote.textContent = 'No section of line there. Zoom in and click on a line.'; return; }
        const label = typeof props.label === 'string' ? props.label : typeof props.name === 'string' ? props.name : lastPart(iri);
        const picked = picking;
        picked.section = iri;
        labels[iri] = label;
        picking = null;
        if (pickNote) pickNote.textContent = `Section: ${label}`;
        routes.draw();
        const done = picked;
        (document.getElementById(`${keyOf(done, 'rt')}-pick`) as HTMLElement | null)?.focus();
      };
      map.on('click', onMapClick);

      // Systems.
      const sysOpts = systemOptions();
      const systems = rows<SystemCompetence>({
        id: 'drv-systems', title: 'Train protection and signalling', help: 'The systems the driver is trained on.',
        addText: '+ Add a system', items: d.systems!, blank: () => ({ system: sysOpts[0]?.values[0]?.iri ?? '' }),
        row: (s, i) => {
          const k = keyOf(s, 'sys');
          const known = sysOpts.some((g) => g.values.some((v) => v.iri === s.system));
          return [
            sysOpts.length
              ? select(`${k}-s`, `System ${i + 1}`, s.system, known || !s.system ? [] : [[s.system, labels[s.system] ?? lastPart(s.system)]], (x) => { s.system = x; },
                sysOpts.map((g) => ({ group: g.group, values: g.values.map((v): [string, string] => [v.iri, v.label]) })))
              : text(`${k}-s`, `System ${i + 1} (IRI)`, s.system, (x) => { s.system = x; }),
            until(s, `${k}-until`),
          ];
        },
      });

      // Languages.
      const languages = rows<LanguageSkill>({
        id: 'drv-languages', title: 'Languages', help: 'Operating languages, with the level (CEFR). Infrastructure managers usually ask for B1.',
        addText: '+ Add a language', items: d.languages!, blank: () => ({ lang: '', level: 'B1' as LanguageLevel }),
        row: (l, i) => {
          const k = keyOf(l, 'lang');
          const langs = LANGS.includes(l.lang) || !l.lang ? LANGS : [l.lang, ...LANGS];
          return [
            select(`${k}-l`, `Language ${i + 1}`, l.lang, [['', 'Choose…'], ...langs.map((c): [string, string] => [c, `${langName.of(c)} (${c})`])], (x) => { l.lang = x; }),
            select(`${k}-lv`, 'Level', l.level, LEVELS.map((v): [string, string] => [v, v === 'native' ? 'Native' : v]), (x) => { l.level = x as LanguageLevel; }),
          ];
        },
      });

      const save = h('button', { type: 'submit', class: 'btn pri' }, existing ? 'Save driver' : 'Add driver');
      const cancel = h('button', { type: 'button', class: 'btn' }, 'Cancel');
      cancel.addEventListener('click', () => list(existing ? `drv-edit-${existing.id}` : 'drv-new'));
      const back = h('a', { href: '#screen=drivers', class: 'back' }, '← All drivers');
      back.addEventListener('click', (ev) => { ev.preventDefault(); list(); });
      const form = h('form', { class: 'drv-form', novalidate: true, 'aria-labelledby': 'drv-form-title' },
        h('h3', { id: 'drv-form-title', tabindex: '-1' }, existing ? `Driver ${existing.code}` : 'New driver'),
        errors, code.el, name.el, category, poolF.el, poolList, vehicles.box, routes.box, systems.box, languages.box,
        h('div', { class: 'row' }, save, cancel));
      form.addEventListener('submit', (ev) => {
        ev.preventDefault();
        d.code = code.input.value.trim();
        d.name = name.input.value.trim() || null;
        d.pool = poolF.input.value.trim() || null;
        const problems: [string, string][] = [];
        const codeErr = document.getElementById('drv-code-err')!;
        codeErr.textContent = '';
        code.input.removeAttribute('aria-invalid');
        if (!d.code) problems.push(['drv-code', 'Give the driver a code.']);
        else if (savedDrivers().some((x) => x.code === d.code && x.id !== d.id)) problems.push(['drv-code', `Another driver already has the code ${d.code}.`]);
        const incomplete = (box: string, what: string, n: number) => { if (n) problems.push([box, `${plural(n, what)} ${n === 1 ? 'is' : 'are'} incomplete: fill ${n === 1 ? 'it' : 'them'} in or remove ${n === 1 ? 'it' : 'them'}.`]); };
        incomplete('drv-vehicles', 'vehicle', d.vehicles!.filter((v) => !(v.vehicle || v.eratv || v.series)).length);
        incomplete('drv-routes', 'route', d.routes!.filter((r) => (r.kind === 'section' ? !r.section : r.kind === 'line' ? !r.line_id || !r.country : !r.from_op || !r.to_op)).length);
        incomplete('drv-systems', 'system', d.systems!.filter((s) => !s.system).length);
        incomplete('drv-languages', 'language', d.languages!.filter((l) => !l.lang).length);
        if (problems.length) {
          const [first] = problems;
          if (first[0] === 'drv-code') { codeErr.textContent = first[1]; code.input.setAttribute('aria-invalid', 'true'); }
          errors.hidden = false;
          errors.replaceChildren(h('p', {}, problems.length === 1 ? 'One thing to fix:' : `${problems.length} things to fix:`), h('ul', {}, ...problems.map(([id, t]) => {
            const a = h('a', { href: `#${id}` }, t);
            a.addEventListener('click', (e) => { e.preventDefault(); const el = document.getElementById(id); (el?.matches('input, select') ? el : el?.querySelector('input, select, button') as HTMLElement | null)?.focus(); });
            return h('li', {}, a);
          })));
          (first[0] === 'drv-code' ? code.input : errors.querySelector('a') as HTMLElement).focus();
          return;
        }
        const used = new Set([...d.routes!.flatMap((r) => [r.section, r.from_op, r.to_op]), ...d.systems!.map((s) => s.system)].filter(Boolean) as string[]);
        const keep = Object.fromEntries(Object.entries(labels).filter(([iri]) => used.has(iri)));
        const clean = cleanDriver({ ...d, labels: keep })!;
        const all = savedDrivers();
        const i = all.findIndex((x) => x.id === clean.id);
        if (i >= 0) all[i] = clean; else all.push(clean);
        if (!saveDrivers(all)) { errors.hidden = false; errors.textContent = 'This browser refused to store the driver (storage full or blocked).'; errors.focus(); return; }
        list(`drv-edit-${clean.id}`);
        say(`${existing ? 'Saved' : 'Added'} ${clean.code}.`);
      });

      cleanupEditor = () => { map.off('click', onMapClick); };
      body.replaceChildren(back, form);
      vehicles.draw(); routes.draw(); systems.draw(); languages.draw();
      say('');
      code.input.focus();
    }

    list();
    // System labels come with /api/meta: draw again once it is there.
    whenMeta().then(() => { if (alive && !body.querySelector('form')) list(); });
    return () => { alive = false; cleanupEditor?.(); };
  },
};
