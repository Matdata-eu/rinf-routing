// Datasets dialog: every provider graph of the current environment, as RINF Atlas's dialog
// (rinf-atlas web/src/datasets.ts @ 46923b5), with RINF Routebook's routing column: is micro
// topology published, is the dataset routable, on which level, and why not (GET /api/datasets).
import { api, PlannerError, type DatasetInfo, type DatasetList, type Environment } from '../api/client';
import { h } from './dom';

const fmt = new Intl.NumberFormat('en');
const pct = (x: number | null | undefined) => (x == null ? '–' : `${Math.round(x * 100)} %`);
const code = (graph: string) => graph.replace(/\/$/, '').split('/').pop() ?? graph;
const name = (d: DatasetInfo) => d.provider ?? d.title ?? `Dataset ${code(d.graph)}`;
const day = (iso: string | null | undefined) => (iso ? new Date(iso).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' }) : '–');
const STATUS: Record<string, string> = { loaded: 'Processed', loading: 'Processing', pending: 'Waiting', failed: 'Failed' };

type SortKey = 'name' | 'country' | 'published' | 'sol' | 'routing';
const ROUTING_ORDER = (d: DatasetInfo) => (!d.routing.routable ? 2 : d.routing.level === 'micro' ? 0 : 1);

let dlg: HTMLDialogElement | null = null;
let sortKey: SortKey = 'name';
let sortDesc = false;
let needle = '';

/** What routing does with one dataset, in words; the reason goes underneath. */
function routingCell(d: DatasetInfo): HTMLElement {
  const r = d.routing;
  const [cls, text] = !r.routable ? ['no', 'Not routable'] : r.level === 'micro' ? ['micro', 'Micro topology'] : ['sol', 'Sections of line'];
  const gate = r.micro_published && (r.micro_share != null || r.placed_points != null)
    ? h('small', { class: 'muted' }, `Gate: ${r.placed_points ?? 0} points placed, micro ${pct(r.micro_share)} of sample pairs, sections of line ${pct(r.sol_share)}`)
    : null;
  return h('td', { class: 'ds-routing' },
    h('span', { class: `route-pill ${cls}` }, text),
    r.reason ? h('small', {}, r.reason) : null,
    gate);
}

function sorted(list: DatasetInfo[]): DatasetInfo[] {
  const v = (d: DatasetInfo): string | number => {
    switch (sortKey) {
      case 'country': return d.country ?? '~';
      case 'published': return d.published ?? '';
      case 'sol': return d.sections_of_line ?? 0;
      case 'routing': return ROUTING_ORDER(d);
      default: return name(d).toLowerCase();
    }
  };
  const out = [...list].sort((a, b) => (v(a) < v(b) ? -1 : v(a) > v(b) ? 1 : 0));
  return sortDesc ? out.reverse() : out;
}

function render(env: Environment | undefined, res: DatasetList) {
  const all = res.datasets;
  const q = needle.trim().toLowerCase();
  const list = sorted(all.filter((d) => !q || [name(d), d.country, d.title, code(d.graph)].some((x) => x?.toLowerCase().includes(q))));
  const micro = all.filter((d) => d.routing.routable && d.routing.level === 'micro').length;
  const routable = all.filter((d) => d.routing.routable).length;
  const published = all.filter((d) => d.routing.micro_published).length;

  const th = (k: SortKey, label: string, cls = '') => h('th', { scope: 'col', class: cls, 'aria-sort': sortKey === k ? (sortDesc ? 'descending' : 'ascending') : 'none' },
    (() => {
      const b = h('button', { type: 'button', class: 'sort' }, label, sortKey === k ? (sortDesc ? ' ↓' : ' ↑') : '');
      b.addEventListener('click', () => { sortDesc = sortKey === k ? !sortDesc : k === 'published' || k === 'sol'; sortKey = k; render(env, res); dlg!.querySelector<HTMLButtonElement>(`th[aria-sort]:not([aria-sort=none]) button`)?.focus(); });
      return b;
    })());

  const filter = h('input', { type: 'search', class: 'fld', placeholder: 'Filter by manager, country or file', value: needle, 'aria-label': 'Filter datasets' });
  filter.addEventListener('input', () => {
    needle = filter.value;
    const pos = filter.selectionStart;
    render(env, res);
    const f = dlg!.querySelector<HTMLInputElement>('input[type=search]');
    f?.focus();
    f?.setSelectionRange(pos, pos);
  });

  dlg!.replaceChildren(...[
    head(env),
    h('dl', { class: 'ds-stats' },
      h('div', {}, h('dt', {}, 'Datasets'), h('dd', {}, h('strong', {}, String(all.length)))),
      h('div', {}, h('dt', {}, 'Routable'), h('dd', {}, h('strong', {}, `${routable} of ${all.length}`))),
      h('div', {}, h('dt', {}, 'On micro topology'), h('dd', {}, h('strong', {}, String(micro)), ` (${published} publish it)`)),
      h('div', {}, h('dt', {}, 'Network built'), h('dd', {}, res.network_built_at ? new Date(res.network_built_at).toLocaleString('en-GB', { dateStyle: 'medium', timeStyle: 'short' }) : 'not yet'))),
    h('details', { class: 'ds-about' }, h('summary', {}, 'How routing uses a dataset'),
      h('p', {}, 'Where an infrastructure manager publishes micro topology (tracks and how they connect), the planner routes track by track. A quality gate checks it first: operational points must sit on it and sample journeys must connect at least as well as on sections of line. Otherwise, or where no micro topology is published, the planner routes on sections of line and judges each by its best running track.')),
    h('div', { class: 'ds-tools' }, filter),
    h('div', { class: 'ds-scroll' },
      h('table', { class: 'ds-table' },
        h('caption', { class: 'sr' }, `Datasets of ${env?.label ?? res.env.toUpperCase()}`),
        h('thead', {}, h('tr', {}, th('name', 'Dataset'), th('country', 'Country'), th('published', 'Published'), h('th', { scope: 'col' }, 'Status'), th('sol', 'Sections of line', 'num'), h('th', { scope: 'col' }, 'Micro topology'), th('routing', 'Routing'))),
        h('tbody', {}, ...list.map((d) => h('tr', {},
          h('th', { scope: 'row' }, name(d), d.provider || d.title ? h('small', { class: 'mono' }, code(d.graph)) : null),
          h('td', {}, d.country ?? '–'),
          h('td', {}, day(d.published)),
          h('td', {}, d.status ? STATUS[d.status] ?? d.status : '–'),
          h('td', { class: 'num' }, d.sections_of_line == null ? '–' : fmt.format(d.sections_of_line), d.sections_of_line && d.sections_with_tracks != null && d.sections_with_tracks < d.sections_of_line ? h('small', { class: 'muted' }, `${fmt.format(d.sections_with_tracks)} with tracks`) : null),
          h('td', {}, d.routing.micro_published ? 'Published' : 'Not published'),
          routingCell(d)))))),
    list.length ? null : h('p', { class: 'muted' }, 'No datasets match.'),
  ].filter((x): x is HTMLElement => !!x));
}

function head(env: Environment | undefined): HTMLElement {
  const close = h('button', { type: 'button', class: 'icon-btn', 'aria-label': 'Close' }, '×');
  close.addEventListener('click', () => dlg?.close());
  return h('div', { class: 'dlg-head' },
    h('h2', { id: 'datasets-title' }, `Datasets · ${env?.label ?? ''}`),
    env?.data_version ? h('span', { class: 'muted small' }, `data ${env.data_version}`) : null,
    close);
}

export async function openDatasets(env: Environment | undefined) {
  if (!dlg) {
    dlg = h('dialog', { class: 'datasets-dialog', 'aria-labelledby': 'datasets-title' });
    dlg.addEventListener('click', (e) => { if (e.target === dlg) dlg!.close(); }); // backdrop
    document.body.append(dlg);
  }
  dlg.replaceChildren(head(env), h('p', { class: 'muted', role: 'status' }, 'Loading datasets…'));
  if (!dlg.open) dlg.showModal();
  try {
    const res = await api.datasets();
    render(env, res);
  } catch (e) {
    const st = e instanceof PlannerError ? e.status : 0;
    const retry = h('button', { type: 'button', class: 'btn' }, 'Try again');
    retry.addEventListener('click', () => openDatasets(env));
    dlg.replaceChildren(head(env), h('div', { class: 'note err-box', role: 'alert' }, `The datasets could not be loaded (${st ? `error ${st}` : 'the planner cannot be reached'}).`, h('div', {}, retry)));
  }
}
