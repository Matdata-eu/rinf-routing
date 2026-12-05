// Trains: the vehicles kept in this browser and where they come from (UI mockups, Vehicle editor,
// "Start from something"). This first part looks vehicle types up in ERATV, as RINF Atlas does
// (rinf-atlas web/src/eratv.ts @ 46923b5): search the stored types, look one up by Type ID or
// link (the worker fetches it; we follow the queued request), or upload ERATV's XML export.
// Each vehicle's values are edited in ui/vehicle-editor.ts, one card per parameter (#28).
// Trains are composed from these vehicles in ui/train-builder.ts.
import { api, PlannerError, type EratvInfo, type EratvRequest, type EratvType, type EratvTypeItem } from '../api/client';
import { savedVehicles, saveVehicles, type SavedVehicle } from '../state/storage';
import { h } from '../ui/dom';
import { trainBuilder } from '../ui/train-builder';
import { filesBox } from '../ui/files';
import { checkable, vehicleEditor } from '../ui/vehicle-editor';
import { lastMeta, whenMeta } from '../api/client';
import { eratvValues } from '../state/eratv-values';
import type { ParamPath } from '../state/transfer';
import type { ScreenDef } from './index';

const TYPE_ID = /\d{2}-\d{3}-\d{4}-\d(?:-\d{3}){1,2}/;
const POLL_MS = 1500;
const WAIT_MS = 4 * 60_000;
const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

/** The parts of ERATV's summary the screen shows (the worker's conversion, as in RINF Atlas). */
interface Summary {
  name?: string | null;
  altName?: string | null;
  category?: string | null;
  subcategory?: string | null;
  manufacturer?: string | null;
  configurations?: string[];
  maxDesignSpeed?: number | null;
  authorisations?: { title?: string; areaOfUse?: string[]; status?: string | null; validUntil?: string | null }[];
}
const summaryOf = (t: EratvType) => (t.summary ?? {}) as Summary;

/** Why a lookup failed, in words, from the request's reason or the HTTP status. */
function failure(e: unknown): { text: string; upload: boolean } {
  if (e instanceof PlannerError) {
    const text: Record<number, string> = {
      0: 'The planner cannot be reached.',
      400: 'ERATV did not accept this Type ID or file.',
      404: 'ERATV has no type with this Type ID.',
      413: 'The file is larger than 5 MB.',
      429: 'Too many lookups are waiting. Try again in a few minutes.',
      503: 'Looking types up in ERATV is turned off here. Upload the type’s XML export instead.',
    };
    return { text: text[e.status] ?? `The lookup failed (error ${e.status}).`, upload: e.status === 503 };
  }
  const r = e as { message?: string; reason?: string };
  return { text: r.message || 'The lookup failed.', upload: ['captcha', 'blocked', 'limit', 'disabled', 'timeout'].includes(r.reason ?? '') };
}

export const trainsScreen: ScreenDef = {
  id: 'trains',
  label: 'Trains',
  render(panel) {
    let alive = true;
    let run = 0; // a newer lookup makes an older one stop
    let info: EratvInfo | null = null;
    let found: EratvTypeItem[] = [];
    let status: { text: string; error?: boolean; upload?: boolean; busy?: boolean } | null = null;
    let loaded: { type: EratvType; picked: Set<number> } | null = null;

    const heading = h('h2', { id: 'screen-title', tabindex: '-1' }, 'Trains');
    const vehiclesBox = h('section', { class: 'vehicles', 'aria-labelledby': 'vehicles-title' });
    const eratvBox = h('section', { class: 'eratv', 'aria-labelledby': 'eratv-title' });
    let builder = trainBuilder();
    // After an import the builder and the list read the browser's storage again.
    const files = filesBox(() => { const b = trainBuilder(); builder.replaceWith(b); builder = b; drawVehicles(); });
    panel.replaceChildren(heading, h('p', { class: 'muted' }, 'Your trains and vehicles, kept in this browser only. Start from an authorised type in ERATV rather than typing every value.'), builder, eratvBox, vehiclesBox, files);

    // ---- saved vehicles ----
    let editing: string | null = null;
    function drawVehicles(focusId?: string) {
      if (editing) {
        const id = editing;
        vehiclesBox.replaceChildren(vehicleEditor(id, () => { editing = null; drawVehicles(`edit-${id}`); }));
        vehiclesBox.querySelector<HTMLElement>('#veh-name')?.focus();
        return;
      }
      const list = savedVehicles();
      const rules = lastMeta()?.rules ?? [];
      const fresh = h('button', { type: 'button', class: 'btn small', id: 'new-vehicle' }, 'New vehicle');
      fresh.addEventListener('click', () => {
        const v: SavedVehicle = { id: `v-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 7)}`, label: 'New vehicle', values: {} };
        if (!saveVehicles([...savedVehicles(), v])) return;
        editing = v.id;
        drawVehicles();
        (document.getElementById('veh-name') as HTMLInputElement | null)?.select();
      });
      vehiclesBox.replaceChildren(
        h('div', { class: 'veditor-head' }, h('h3', { id: 'vehicles-title', class: 'lbl' }, `Your vehicles (${list.length})`), fresh),
        list.length
          ? h('ul', { class: 'vehicle-list' }, ...list.map((v) => {
            const edit = h('button', { type: 'button', class: 'link', id: `edit-${v.id}`, 'aria-label': `Edit ${v.label}` }, 'Edit');
            edit.addEventListener('click', () => { editing = v.id; drawVehicles(); });
            const del = h('button', { type: 'button', class: 'link', 'aria-label': `Remove ${v.label}` }, 'Remove');
            del.addEventListener('click', () => { saveVehicles(savedVehicles().filter((x) => x.id !== v.id)); drawVehicles('new-vehicle'); });
            const c = checkable(rules, v.values ?? {});
            return h('li', {},
              h('div', {}, h('b', {}, v.label), v.eratv ? h('span', { class: 'mono' }, ` ERATV ${v.eratv}`) : null),
              h('div', { class: 'muted small' }, rules.length ? `${c.can} of ${c.of} rules can be checked` : `${Object.keys(v.values ?? {}).length} values`),
              h('div', { class: 'row' }, edit, del));
          }))
          : h('p', { class: 'muted small' }, 'No vehicles yet. Look one up in ERATV, or start a new one.'),
      );
      if (focusId) document.getElementById(focusId)?.focus();
    }

    // ---- ERATV ----
    async function follow(req: EratvRequest, mine: number): Promise<string | null> {
      const until = Date.now() + WAIT_MS;
      while (req.status === 'queued' || req.status === 'running') {
        if (mine !== run || !alive) return null;
        if (Date.now() > until) throw { message: 'ERATV is taking too long to answer. Try again later, or upload the XML export.', reason: 'timeout' };
        status = { text: req.status === 'queued' ? 'Waiting in the ERATV queue…' : 'ERATV is answering…', busy: true };
        drawEratv();
        await sleep(POLL_MS);
        if (req.id == null) break;
        req = await api.eratv.request(req.id);
      }
      if (req.status === 'failed') throw { message: req.message || 'The lookup failed.', reason: req.reason };
      return req.typeId ?? null;
    }

    async function lookup(start: () => Promise<EratvRequest>, what: string) {
      const mine = ++run;
      loaded = null;
      status = { text: what, busy: true };
      drawEratv();
      try {
        const typeId = await follow(await start(), mine);
        if (mine !== run || !alive || !typeId) return;
        const type = await api.eratv.type(typeId);
        if (mine !== run || !alive) return;
        const cfgs = summaryOf(type).configurations ?? [];
        loaded = { type, picked: new Set(cfgs.map((_, i) => i)) };
        status = null;
      } catch (e) {
        if (mine !== run || !alive) return;
        const f = failure(e);
        status = { text: f.text, error: true, upload: f.upload };
      }
      drawEratv();
    }

    const loadId = (raw: string, refresh = false) => {
      const m = raw.match(TYPE_ID);
      if (!m) { status = { text: 'Enter a Type ID such as 11-256-0001-3-002-001, or the link to the type’s page in ERATV.', error: true }; drawEratv(); return; }
      lookup(() => api.eratv.fetch(m[0], refresh), refresh ? `Fetching ${m[0]} from ERATV again…` : `Looking up ${m[0]}…`);
    };

    function add() {
      if (!loaded) return;
      const { type, picked } = loaded;
      const s = summaryOf(type);
      const name = s.name || s.altName || type.typeId;
      const cfgs = s.configurations ?? [];
      const labels = cfgs.length > 1 ? cfgs.filter((_, i) => picked.has(i)).map((c) => `${name} · ${c}`) : [name];
      const date = (type.fetchedAt ?? '').slice(0, 10);
      // Each configuration's values from the type's Turtle, for the values the rules read (#132).
      const params = (lastMeta()?.rules ?? []).flatMap((r) => r.vehicle ?? []) as ParamPath[];
      const chosen = cfgs.length > 1 ? cfgs.filter((_, i) => picked.has(i)) : [cfgs[0] ?? null];
      let unread = false;
      const made: SavedVehicle[] = labels.map((label, i) => {
        let values: SavedVehicle['values'] = {};
        try {
          if (type.ttl && params.length) values = eratvValues(type.ttl, params, chosen[i]);
        } catch {
          unread = true;
        }
        const keys = Object.keys(values ?? {});
        return {
          id: `v-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 7)}`,
          label, eratv: type.typeId, values,
          note: `ERATV ${type.typeId}${chosen[i] ? `, configuration ${chosen[i]}` : ''}${date ? `, loaded ${date}` : ''}: ${type.url}`,
          ...(keys.length ? { fromEratv: keys } : {}),
        };
      });
      const ok = saveVehicles([...savedVehicles(), ...made]);
      loaded = null;
      const filled = made.reduce((n, v) => n + (v.fromEratv?.length ?? 0), 0);
      const what = made.length === 1 ? made[0].label : `${made.length} vehicles`;
      status = !ok ? { text: 'This browser refused to store the vehicle (storage full or blocked).', error: true }
        : { text: `Added ${what}. ${unread ? 'The ERATV data could not be read, so no values were filled in.' : filled ? `${filled} value${filled === 1 ? '' : 's'} filled in from ERATV: check them, and complete the rest.` : 'ERATV gave none of the values the rules read: fill them in.'}` };
      drawEratv();
      drawVehicles();
    }

    function result(): HTMLElement | null {
      if (!loaded) return null;
      const { type: t, picked } = loaded;
      const s = summaryOf(t);
      const cfgs = s.configurations ?? [];
      const facts = [s.category, s.subcategory, s.manufacturer, s.maxDesignSpeed ? `${s.maxDesignSpeed} km/h` : null].filter(Boolean).join(' · ');
      const again = h('button', { type: 'button', class: 'link', disabled: !info?.lookup }, 'Fetch again');
      again.addEventListener('click', () => loadId(t.typeId, true));
      const addBtn = h('button', { type: 'button', class: 'btn pri small', disabled: cfgs.length > 1 && !picked.size }, cfgs.length > 1 ? `Add ${picked.size} vehicle${picked.size === 1 ? '' : 's'}` : 'Add as a vehicle');
      addBtn.addEventListener('click', add);
      const cancel = h('button', { type: 'button', class: 'btn small' }, 'Cancel');
      cancel.addEventListener('click', () => { loaded = null; drawEratv(); });
      const auth = s.authorisations ?? [];
      return h('article', { class: 'eratv-result', 'aria-label': `ERATV type ${t.typeId}` },
        h('p', {}, h('b', {}, s.name || t.typeId), ' ', /^https?:\/\//.test(t.url) ? h('a', { href: t.url, target: '_blank', rel: 'noopener' }, t.typeId) : t.typeId),
        facts ? h('p', { class: 'muted small' }, facts) : null,
        h('p', { class: 'muted small' }, t.fetchedAt ? `Fetched ${t.fetchedAt.slice(0, 10)}. ` : '', t.coverage != null ? `${Math.round(t.coverage * 100)} % of ERATV’s values converted. ` : '', t.source === 'upload' ? 'From an uploaded file. ' : '', again),
        cfgs.length > 1
          ? h('fieldset', { class: 'configs' }, h('legend', {}, `${cfgs.length} configurations: each becomes a vehicle`),
            ...cfgs.map((c, i) => {
              const box = h('input', { type: 'checkbox', id: `cfg-${i}`, checked: picked.has(i) });
              box.addEventListener('change', () => { if (box.checked) picked.add(i); else picked.delete(i); drawEratv(); document.getElementById(`cfg-${i}`)?.focus(); });
              return h('div', { class: 'opt' }, box, h('label', { for: `cfg-${i}` }, c));
            }))
          : null,
        auth.length ? h('details', {}, h('summary', {}, `Authorisations (${auth.length}), for information`),
          h('ul', { class: 'small' }, ...auth.map((a) => h('li', {}, h('b', {}, a.title || 'Authorisation'), a.areaOfUse?.length ? ` · area of use ${a.areaOfUse.join(', ')}` : '', a.status ? ` · ${a.status}` : '', a.validUntil ? ` · valid until ${a.validUntil}` : ''))),
          h('p', { class: 'muted small' }, 'Not part of the check: RINF Routing compares technical characteristics. The authorisation decides where a vehicle may run.')) : null,
        h('div', { class: 'row' }, addBtn, cancel));
    }

    let searchTimer: ReturnType<typeof setTimeout> | undefined;
    let query = '';
    function drawEratv() {
      const off = info?.lookup === false;
      const field = h('input', { type: 'search', id: 'eratv-q', class: 'fld', value: query, autocomplete: 'off', spellcheck: 'false', placeholder: off ? 'Type ID of a type loaded before' : 'Type ID, ERATV link, name or manufacturer', 'aria-describedby': 'eratv-help' });
      field.addEventListener('input', () => {
        query = field.value;
        clearTimeout(searchTimer);
        searchTimer = setTimeout(() => {
          if (TYPE_ID.test(query)) { found = []; drawEratv(); refocus(); return; }
          api.eratv.types(query.trim()).then((l) => { if (alive) { found = l; drawEratv(); refocus(); } }, () => undefined);
        }, 250);
      });
      field.addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); loadId(query); } });
      const load = h('button', { type: 'button', class: 'btn', disabled: !!status?.busy }, status?.busy ? 'Loading…' : 'Look up');
      load.addEventListener('click', () => loadId(query));
      const file = h('input', { type: 'file', accept: '.xml,application/xml,text/xml', hidden: true });
      file.addEventListener('change', () => { const f = file.files?.[0]; if (f) lookup(() => api.eratv.upload(f), `Reading ${f.name}…`); file.value = ''; });
      const up = h('button', { type: 'button', class: status?.upload ? 'btn pri' : 'btn', disabled: !!status?.busy, title: 'Upload the XML export of a type, downloaded from its page in ERATV' }, 'Upload XML…');
      up.addEventListener('click', () => file.click());
      const m = query.match(TYPE_ID);
      eratvBox.replaceChildren(...[
        h('h3', { id: 'eratv-title', class: 'lbl' }, 'From ERATV'),
        h('p', { id: 'eratv-help', class: 'help' }, 'The European register of authorised types of vehicles. Search the types loaded before, or enter a Type ID or the link to its page',
          off ? '. Looking types up in ERATV is turned off here: upload its XML export.' : '. Each configuration becomes a vehicle.'),
        h('label', { class: 'sr', for: 'eratv-q' }, 'ERATV type'),
        h('div', { class: 'row' }, field, load, up, file),
        found.length && !loaded
          ? h('ul', { class: 'eratv-found', 'aria-label': 'Types loaded before' }, ...found.map((x) => {
            const b = h('button', { type: 'button', class: 'pick' }, h('b', {}, x.name || x.typeId), h('span', { class: 'muted small' }, [x.typeId, x.manufacturer, x.category].filter(Boolean).join(' · ')));
            b.addEventListener('click', () => { query = x.typeId; found = []; loadId(x.typeId); });
            return h('li', {}, b);
          }))
          : null,
        status ? h('p', { class: status.error ? 'err' : 'muted small', role: status.error ? 'alert' : 'status' }, status.text) : null,
        status?.upload && m ? h('p', { class: 'small' }, h('a', { href: `https://eratv.era.europa.eu/Eratv/Home/View/${m[0]}`, target: '_blank', rel: 'noopener' }, `Open ${m[0]} in ERATV`), ', choose the XML export, then upload the file here.') : null,
        result(),
      ].filter((x): x is HTMLElement => !!x));
    }
    const refocus = () => { const f = document.getElementById('eratv-q') as HTMLInputElement | null; f?.focus(); f?.setSelectionRange(f.value.length, f.value.length); };

    drawEratv();
    drawVehicles();
    // Opened from a link before the planner answered: the vehicle cards need its rules.
    if (!lastMeta()) whenMeta().then(() => { if (alive) drawVehicles(); });
    api.eratv.info().then((i) => {
      info = i;
      if (!alive) return;
      drawEratv();
      if (i.stored) api.eratv.types('').then((l) => { if (alive && !query) { found = l; drawEratv(); } }, () => undefined);
    }, () => { /* no ERATV here: the search box still works on stored types if any */ });

    return () => { alive = false; run++; clearTimeout(searchTimer); };
  },
};
