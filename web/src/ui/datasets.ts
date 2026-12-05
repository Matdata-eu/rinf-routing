// Datasets dialog: every provider graph of the current environment, as RINF Atlas's dialog
// (rinf-atlas web/src/datasets.ts @ 46923b5), with RINF Routebook's routing column: is micro
// topology published, is the dataset routable, on which level, and why not (GET /api/datasets).
import { api, type DatasetInfo, type DatasetList, type Environment } from '../api/client';
import { h } from './dom';
import { problemBox, problemOf } from './problem';
import { dateTime, dayEl, num, t } from '../i18n';

const pct = (x: number | null | undefined) => (x == null ? '–' : t('ds.pct', { n: Math.round(x * 100) }));
const code = (graph: string) => graph.replace(/\/$/, '').split('/').pop() ?? graph;
const name = (d: DatasetInfo) => d.provider ?? d.title ?? t('ds.dataset', { code: code(d.graph) });
const STATUSES = ['loaded', 'loading', 'pending', 'failed'] as const;
const status = (s: string) => ((STATUSES as readonly string[]).includes(s) ? t(`ds.status.${s as typeof STATUSES[number]}`) : s);

type SortKey = 'name' | 'country' | 'published' | 'sol' | 'routing';
const ROUTING_ORDER = (d: DatasetInfo) => (!d.routing.routable ? 2 : d.routing.level === 'micro' ? 0 : 1);

let dlg: HTMLDialogElement | null = null;
let sortKey: SortKey = 'name';
let sortDesc = false;
let needle = '';

/** What routing does with one dataset, in words; the reason goes underneath. */
function routingCell(d: DatasetInfo): HTMLElement {
  const r = d.routing;
  const [cls, text] = !r.routable ? ['no', t('ds.notRoutable')] : r.level === 'micro' ? ['micro', t('ds.micro')] : ['sol', t('ds.sol')];
  const gate = r.micro_published && (r.micro_share != null || r.placed_points != null)
    ? h('small', { class: 'muted' }, t('ds.gate', { points: num(r.placed_points ?? 0), micro: pct(r.micro_share), sol: pct(r.sol_share) }))
    : null;
  return h('td', { class: 'ds-routing' },
    h('span', { class: `route-pill ${cls}` }, text),
    r.reason ? h('small', { translate: 'no' }, r.reason) : null,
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

  const filter = h('input', { type: 'search', class: 'fld', placeholder: t('ds.filter'), value: needle, 'aria-label': t('ds.filterLabel') });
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
      h('div', {}, h('dt', {}, t('ds.datasets')), h('dd', {}, h('strong', {}, num(all.length)))),
      h('div', {}, h('dt', {}, t('ds.routable')), h('dd', {}, h('strong', {}, t('ds.routableOf', { n: num(routable), total: num(all.length) })))),
      h('div', {}, h('dt', {}, t('ds.onMicro')), h('dd', {}, h('strong', {}, num(micro)), t('ds.publishIt', { n: num(published) }))),
      h('div', {}, h('dt', {}, t('ds.built')), h('dd', {}, res.network_built_at ? h('time', { datetime: res.network_built_at }, dateTime(res.network_built_at)) : t('ds.notYet')))),
    h('details', { class: 'ds-about' }, h('summary', {}, t('ds.about')),
      h('p', {}, t('ds.aboutText'))),
    h('div', { class: 'ds-tools' }, filter),
    h('div', { class: 'ds-scroll' },
      h('table', { class: 'ds-table' },
        h('caption', { class: 'sr' }, t('ds.caption', { env: env?.label ?? res.env.toUpperCase() })),
        h('thead', {}, h('tr', {}, th('name', t('ds.colDataset')), th('country', t('ds.colCountry')), th('published', t('ds.colPublished')), h('th', { scope: 'col' }, t('ds.colStatus')), th('sol', t('ds.colSol'), 'num'), h('th', { scope: 'col' }, t('ds.colMicro')), th('routing', t('ds.colRouting')))),
        h('tbody', {}, ...list.map((d) => h('tr', {},
          h('th', { scope: 'row', translate: 'no' }, name(d), d.provider || d.title ? h('small', { class: 'mono' }, code(d.graph)) : null),
          h('td', { translate: 'no' }, d.country ?? '–'),
          h('td', {}, d.published ? dayEl(d.published) : '–'),
          h('td', {}, d.status ? status(d.status) : '–'),
          h('td', { class: 'num' }, d.sections_of_line == null ? '–' : num(d.sections_of_line), d.sections_of_line && d.sections_with_tracks != null && d.sections_with_tracks < d.sections_of_line ? h('small', { class: 'muted' }, t('ds.withTracks', { n: num(d.sections_with_tracks) })) : null),
          h('td', {}, d.routing.micro_published ? t('ds.published') : t('ds.notPublished')),
          routingCell(d)))))),
    list.length ? null : h('p', { class: 'muted' }, t('ds.noMatch')),
  ].filter((x): x is HTMLElement => !!x));
}

function head(env: Environment | undefined): HTMLElement {
  const close = h('button', { type: 'button', class: 'icon-btn', 'aria-label': t('ds.close') }, '×');
  close.addEventListener('click', () => dlg?.close());
  return h('div', { class: 'dlg-head' },
    h('h2', { id: 'datasets-title' }, t('ds.title', { env: env?.label ?? '' })),
    env?.data_version ? h('span', { class: 'muted small' }, t('app.dataVersion', { version: env.data_version })) : null,
    close);
}

export async function openDatasets(env: Environment | undefined) {
  if (!dlg) {
    dlg = h('dialog', { class: 'datasets-dialog', 'aria-labelledby': 'datasets-title' });
    dlg.addEventListener('click', (e) => { if (e.target === dlg) dlg!.close(); }); // backdrop
    document.body.append(dlg);
  }
  dlg.replaceChildren(head(env), h('p', { class: 'muted', role: 'status' }, t('ds.loading')));
  if (!dlg.open) dlg.showModal();
  try {
    const res = await api.datasets();
    render(env, res);
  } catch (e) {
    const p = problemOf(e, { doing: t('ds.doing') });
    if (p) dlg.replaceChildren(head(env), problemBox(p, () => openDatasets(env)));
  }
}
