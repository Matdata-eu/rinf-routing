// Driver cover on Plan detail (#236, ADR 0016): which of my drivers can take which stretch of
// each leg, the smallest cover with its driver changes, and the stretches no driver can take.
// Drivers leave the browser only when the user asks for the check (POST /api/drivers/cover).
// It asks for detail=runs (#428): a few gaps and runs instead of every stretch per driver.
import { api, getEnv, type CoverageRun, type CoverResponse, type DriverCoverage, type GapRun, type JourneyRequest, type LegCover, type Plan, type Stretch } from '../api/client';
import { forPlanner, savedDrivers, type SavedDriver } from '../state/drivers';
import { displayName } from '../state/journey';
import { h } from './dom';
import { problemBox, problemOf } from './problem';
import { km } from './plan-text';
import { rich, t } from '../i18n';

type Reason = 'route_knowledge' | 'vehicle' | 'system' | 'language' | 'category' | 'expired';
const REASONS: Reason[] = ['route_knowledge', 'vehicle', 'system', 'language', 'category', 'expired'];
const reasonText = (r: string) => (REASONS.includes(r as Reason) ? t(`cover.reason.${r as Reason}`) : r.replaceAll('_', ' '));
const stretchName = (s: Stretch) => t('cover.stretch', { from: displayName(s.from_place), to: displayName(s.to_place) });

/** The Drivers tab: pick a pool, run the check, and read the answer per leg. */
export function driverCoverPanel(plan: Plan, req: JourneyRequest, opts: { onDriversScreen(): void }): HTMLElement {
  const root = h('div', { class: 'cover' });
  const all = savedDrivers();
  if (!all.length) {
    const go = h('a', { href: '#screen=drivers' }, t('cover.driversScreen'));
    go.addEventListener('click', (ev) => { ev.preventDefault(); opts.onDriversScreen(); });
    root.append(h('p', {}, ...rich('cover.noDrivers', { link: go })));
    return root;
  }
  const pools = [...new Set(all.map((d) => d.pool).filter((p): p is string => !!p))].sort();
  const pool = h('select', { id: 'cover-pool', class: 'fld' }, h('option', { value: '' }, t('cover.all', { n: all.length })),
    ...pools.map((p) => h('option', { value: p }, t('cover.pool', { pool: p, n: all.filter((d) => d.pool === p).length })))) as HTMLSelectElement;
  const run = h('button', { type: 'button', class: 'btn pri small' }, t('cover.run'));
  const out = h('div', { class: 'cover-out', 'aria-live': 'polite' });
  root.append(
    h('p', { class: 'help' }, t('cover.privacy')),
    pools.length ? h('div', { class: 'field' }, h('label', { for: 'cover-pool', class: 'lbl' }, t('cover.which')), pool) : '',
    h('div', { class: 'row' }, run),
    out);

  let n = 0;
  run.addEventListener('click', async () => {
    const drivers = all.filter((d) => !pool.value || d.pool === pool.value);
    const mine = ++n;
    run.disabled = true;
    out.replaceChildren(h('p', { class: 'loading', role: 'status' }, t('cover.checking', { n: drivers.length })));
    try {
      const env = getEnv();
      const res = await api.cover({ ...(env === 'prod' || env === 'uat' ? { env } : {}), date: req.date ?? null, plan, trains: req.trains, drivers: drivers.map((d) => forPlanner(d)), detail: 'runs' });
      if (mine === n) out.replaceChildren(...result(res, drivers));
    } catch (e) {
      if (mine !== n) return;
      // Never the request: it holds the drivers (ADR 0016).
      const p = problemOf(e, { doing: t('cover.doing'), notYet: t('cover.notYet'), status: { 404: t('cover.notYet'), 422: t('cover.refused') } });
      if (p) out.replaceChildren(problemBox(p, () => run.click()));
    } finally {
      run.disabled = false;
    }
  });
  return root;
}

function result(res: CoverResponse, drivers: SavedDriver[]): Node[] {
  const code = (id: string) => drivers.find((d) => d.id === id)?.code ?? id;
  const many = res.legs.length > 1;
  return res.legs.map((leg) => legView(leg, code, many));
}

/** A driver's answer grouped into runs (#428): sent by the planner, or built from the parts. */
export function runsOf(c: DriverCoverage): CoverageRun[] {
  if (c.runs?.length) return c.runs;
  const out: CoverageRun[] = [];
  for (const p of [...c.parts].sort((a, b) => a.stretch - b.stretch)) {
    const last = out.at(-1);
    const same = last && last.ok === p.ok && (last.reasons ?? []).join() === (p.reasons ?? []).join() && last.to_stretch + 1 === p.stretch;
    if (same) last.to_stretch = p.stretch;
    else out.push({ from_stretch: p.stretch, to_stretch: p.stretch, ok: p.ok, reasons: [...(p.reasons ?? [])] });
  }
  return out;
}

/** The gaps grouped where they follow each other (#428): sent by the planner, or built from gaps. */
export function gapRunsOf(leg: LegCover): GapRun[] {
  if (leg.gap_runs) return leg.gap_runs;
  const out: GapRun[] = [];
  for (const g of leg.gaps ?? []) {
    const i = leg.stretches.findIndex((s) => s.from_place === g.from_place && s.to_place === g.to_place);
    if (i < 0) continue;
    const last = out.at(-1);
    if (last && last.to_stretch + 1 === i) Object.assign(last, { to_stretch: i, to_place: g.to_place, length_km: last.length_km + g.length_km });
    else out.push({ from_stretch: i, to_stretch: i, from_place: g.from_place, to_place: g.to_place, length_km: g.length_km });
  }
  return out;
}

function legView(leg: LegCover, code: (id: string) => string, many: boolean): HTMLElement {
  const n = leg.stretches.length;
  const total = leg.stretches.reduce((s, x) => s + x.length_km, 0) || 1;
  const pct = (x: Stretch) => `${Math.max(2, (x.length_km / total) * 100).toFixed(2)}%`;
  const gaps = gapRunsOf(leg);
  const isGap = (i: number) => gaps.some((g) => g.from_stretch <= i && i <= g.to_stretch);
  const runs = leg.coverage.map((c) => ({ driver: c.driver, runs: runsOf(c) }));
  const title = many ? t('cover.leg', { n: leg.leg + 1 }) : t('cover.plan');

  // The proposed cover, in words: who drives from where to where, and where they change.
  const cover = leg.cover.length
    ? h('ol', { class: 'cover-parts' }, ...leg.cover.map((c, i) => h('li', {},
      ...rich('cover.drives', { driver: h('b', { translate: 'no' }, code(c.driver)), from: displayName(c.from_place), to: displayName(c.to_place) }),
      i < leg.cover.length - 1 ? h('span', { class: 'muted' }, t('cover.change', { place: displayName(c.to_place) })) : '', '.')))
    : h('p', {}, t('cover.none'));

  // Why no driver can take stretches a..b: each reason with how many drivers it stops there.
  const why = (a: number, b: number) => {
    const counts = new Map<string, Set<string>>();
    for (const d of runs) for (const r of d.runs) {
      if (r.ok || r.to_stretch < a || r.from_stretch > b) continue;
      for (const x of r.reasons ?? []) counts.set(x, (counts.get(x) ?? new Set()).add(d.driver));
    }
    return [...counts].sort((x, y) => y[1].size - x[1].size).map(([r, s]) => t('cover.why', { reason: reasonText(r), n: s.size })).join(', ');
  };
  const needs = (a: number, b: number) => {
    const langs = [...new Set(leg.stretches.slice(a, b + 1).map((s) => s.language).filter((l): l is string => !!l))];
    return langs.length ? t('cover.needs', { language: langs.map((l) => l.toUpperCase()).join(', ') }) : '';
  };
  const because = (text: string) => (text ? h('span', { class: 'muted' }, `: ${text}`) : '');

  // The gaps, one per run of stretches nobody can take; a longer one opens into its stretches.
  const gapView = gaps.length ? h('div', { class: 'cover-gaps', role: 'group', 'aria-label': t('cover.gaps') },
    h('p', {}, h('b', {}, t('cover.gapCount', { n: gaps.length }))),
    h('ul', {}, ...gaps.map((g) => {
      const name = t('cover.stretchKm', { stretch: t('cover.stretch', { from: displayName(g.from_place), to: displayName(g.to_place) }), km: km(g.length_km) });
      const line = [name, needs(g.from_stretch, g.to_stretch), because(why(g.from_stretch, g.to_stretch))];
      if (g.to_stretch === g.from_stretch) return h('li', {}, ...line);
      const parts = leg.stretches.slice(g.from_stretch, g.to_stretch + 1).map((s, k) => {
        const i = g.from_stretch + k;
        return h('li', {}, t('cover.stretchKm', { stretch: stretchName(s), km: km(s.length_km) }), needs(i, i), because(why(i, i)));
      });
      return h('li', {}, ...line, h('details', { class: 'cover-gap-more' },
        h('summary', {}, t('cover.gapStretches', { n: g.to_stretch - g.from_stretch + 1 })), h('ol', { start: String(g.from_stretch + 1) }, ...parts)));
    }))) : null;

  // Coverage: a row per driver, a cell per run of stretches with the same answer, to scale.
  const cols = h('colgroup', {}, h('col', { class: 'cover-who' }), ...leg.stretches.map((s) => h('col', { style: `width:${pct(s)}` })));
  const head = h('tr', {}, h('th', { scope: 'col' }, t('cover.driver')), ...leg.stretches.map((s, i) => h('th', { scope: 'col', class: isGap(i) ? 'gap' : '', title: t('cover.stretchKm', { stretch: stretchName(s), km: km(s.length_km) }) },
    h('span', { class: 'cover-stretch' }, `${i + 1}`), h('span', { class: 'sr' }, `: ${t('cover.stretchKm', { stretch: stretchName(s), km: km(s.length_km) })}${isGap(i) ? t('cover.noDriver') : ''}`))));
  const cell = (span: number, r: CoverageRun | null) => {
    const text = !r ? t('cover.notChecked') : r.ok ? t('cover.canDrive') : (r.reasons ?? []).map(reasonText).join(', ') || t('cover.cannotDrive');
    return h('td', { class: `cover-cell ${r?.ok ? 'ok' : 'no'}`, title: text, ...(span > 1 ? { colspan: String(span) } : {}) },
      h('span', { class: 'sr' }, text), h('span', { 'aria-hidden': 'true' }, r?.ok ? '✓' : '✕'));
  };
  const cells = (rs: CoverageRun[]) => {
    const out: HTMLElement[] = [];
    let i = 0;
    for (const r of [...rs].sort((a, b) => a.from_stretch - b.from_stretch)) {
      const from = Math.max(r.from_stretch, i), to = Math.min(r.to_stretch, n - 1);
      if (to < from) continue;
      if (from > i) out.push(cell(from - i, null));
      out.push(cell(to - from + 1, r));
      i = to + 1;
    }
    if (i < n) out.push(cell(n - i, null));
    return out;
  };
  const okKm = (rs: CoverageRun[]) => rs.filter((r) => r.ok).reduce((s, r) => s + leg.stretches.slice(r.from_stretch, r.to_stretch + 1).reduce((a, x) => a + x.length_km, 0), 0);
  const rows = runs
    .map((d) => ({ ...d, ok: okKm(d.runs) }))
    .sort((a, b) => b.ok - a.ok)
    .map((d) => h('tr', {},
      h('th', { scope: 'row' }, h('span', { translate: 'no' }, code(d.driver)), h('span', { class: 'muted small' }, ` ${t('ds.pct', { n: Math.round((d.ok / total) * 100) })}`)),
      ...cells(d.runs)));

  return h('section', { class: 'cover-leg', 'aria-label': title },
    many ? h('h3', {}, title) : '',
    h('p', { class: 'small' }, t('cover.split', { n, km: km(total) })),
    h('div', {}, h('b', {}, t('cover.proposed'))), cover,
    gapView ?? '',
    h('div', { class: 'cover-scroll' }, h('table', { class: 'cover-table' },
      h('caption', { class: 'sr' }, many ? t('cover.captionLeg', { n: leg.leg + 1 }) : t('cover.captionPlan')), cols, h('thead', {}, head), h('tbody', {}, ...rows))),
    h('ol', { class: 'cover-key muted small' }, ...leg.stretches.map((s) => h('li', {}, t('cover.stretchKm', { stretch: stretchName(s), km: km(s.length_km) }), s.im ? h('span', { translate: 'no' }, ` · ${displayName(s.im)}`) : '', s.language ? h('span', { translate: 'no' }, ` · ${s.language.toUpperCase()}`) : ''))),
  );
}
