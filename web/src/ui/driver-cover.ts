// Driver cover on Plan detail (#236, ADR 0016): which of my drivers can take which stretch of
// each leg, the smallest cover with its driver changes, and the stretches no driver can take.
// Drivers leave the browser only when the user asks for the check (POST /api/drivers/cover).
import { api, getEnv, type CoverResponse, type JourneyRequest, type LegCover, type Plan, type Stretch } from '../api/client';
import { forPlanner, savedDrivers, type SavedDriver } from '../state/drivers';
import { displayName } from '../state/journey';
import { h } from './dom';
import { problemBox, problemOf } from './problem';
import { km } from './plan-text';

type Reason = 'route_knowledge' | 'vehicle' | 'system' | 'language' | 'category' | 'expired';
const REASON: Record<Reason, string> = {
  route_knowledge: 'no route knowledge',
  vehicle: 'not trained on the vehicle',
  system: 'not trained on the train protection',
  language: 'language level too low',
  category: 'wrong licence category',
  expired: 'a competence has expired',
};
const reasonText = (r: string) => REASON[r as Reason] ?? r.replaceAll('_', ' ');
const stretchName = (s: Stretch) => `${displayName(s.from_place)} – ${displayName(s.to_place)}`;

/** The Drivers tab: pick a pool, run the check, and read the answer per leg. */
export function driverCoverPanel(plan: Plan, req: JourneyRequest, opts: { onDriversScreen(): void }): HTMLElement {
  const root = h('div', { class: 'cover' });
  const all = savedDrivers();
  if (!all.length) {
    const go = h('a', { href: '#screen=drivers' }, 'Drivers screen');
    go.addEventListener('click', (ev) => { ev.preventDefault(); opts.onDriversScreen(); });
    root.append(h('p', {}, 'No drivers yet. Add them on the ', go, ' to see who can drive this plan and where a driver change is needed.'));
    return root;
  }
  const pools = [...new Set(all.map((d) => d.pool).filter((p): p is string => !!p))].sort();
  const pool = h('select', { id: 'cover-pool', class: 'fld' }, h('option', { value: '' }, `All my drivers (${all.length})`),
    ...pools.map((p) => h('option', { value: p }, `${p} (${all.filter((d) => d.pool === p).length})`))) as HTMLSelectElement;
  const run = h('button', { type: 'button', class: 'btn pri small' }, 'Check who can drive this plan');
  const out = h('div', { class: 'cover-out', 'aria-live': 'polite' });
  root.append(
    h('p', { class: 'help' }, 'Sends the chosen drivers to the planner for this check only. They are not stored there, and names are left out.'),
    pools.length ? h('div', { class: 'field' }, h('label', { for: 'cover-pool', class: 'lbl' }, 'Which drivers'), pool) : '',
    h('div', { class: 'row' }, run),
    out);

  let n = 0;
  run.addEventListener('click', async () => {
    const drivers = all.filter((d) => !pool.value || d.pool === pool.value);
    const mine = ++n;
    run.disabled = true;
    out.replaceChildren(h('p', { class: 'loading', role: 'status' }, `Checking ${drivers.length} driver${drivers.length === 1 ? '' : 's'}…`));
    try {
      const env = getEnv();
      const res = await api.cover({ ...(env === 'prod' || env === 'uat' ? { env } : {}), date: req.date ?? null, plan, trains: req.trains, drivers: drivers.map((d) => forPlanner(d)) });
      if (mine === n) out.replaceChildren(...result(res, drivers));
    } catch (e) {
      if (mine !== n) return;
      // Never the request: it holds the drivers (ADR 0016).
      const p = problemOf(e, { doing: 'check who can drive this plan', notYet: 'The planner cannot check drivers yet.', status: { 404: 'The planner cannot check drivers yet.', 422: 'The planner did not accept these drivers: export them and check the file.' } });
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

function legView(leg: LegCover, code: (id: string) => string, many: boolean): HTMLElement {
  const total = leg.stretches.reduce((s, x) => s + x.length_km, 0) || 1;
  const pct = (x: Stretch) => `${Math.max(2, (x.length_km / total) * 100).toFixed(2)}%`;
  const gaps = leg.gaps ?? [];
  const isGap = (s: Stretch) => gaps.some((g) => g.from_place === s.from_place && g.to_place === s.to_place);
  const title = many ? `Leg ${leg.leg + 1}` : 'This plan';

  // The proposed cover, in words: who drives from where to where, and where they change.
  const cover = leg.cover.length
    ? h('ol', { class: 'cover-parts' }, ...leg.cover.map((c, i) => h('li', {},
      h('b', {}, code(c.driver)), ` drives from ${displayName(c.from_place)} to ${displayName(c.to_place)}`,
      i < leg.cover.length - 1 ? h('span', { class: 'muted' }, `, then a driver change at ${displayName(c.to_place)}`) : '', '.')))
    : h('p', {}, 'No driver can take any part of this leg.');

  // Why no driver can take a gap: the reasons, with how many drivers each stops.
  const gapView = gaps.length ? h('div', { class: 'cover-gaps', role: 'group', 'aria-label': 'Gaps' },
    h('p', {}, h('b', {}, gaps.length === 1 ? 'One stretch no driver can take:' : `${gaps.length} stretches no driver can take:`)),
    h('ul', {}, ...gaps.map((g) => {
      const i = leg.stretches.findIndex((s) => s.from_place === g.from_place && s.to_place === g.to_place);
      const counts = new Map<string, number>();
      for (const c of leg.coverage) for (const p of c.parts) if (p.stretch === i && !p.ok) for (const r of p.reasons ?? []) counts.set(r, (counts.get(r) ?? 0) + 1);
      const why = [...counts].sort((a, b) => b[1] - a[1]).map(([r, n]) => `${reasonText(r)} (${n})`).join(', ');
      return h('li', {}, `${stretchName(g)}, ${km(g.length_km)} km`, g.language ? ` (needs ${g.language.toUpperCase()})` : '', why ? h('span', { class: 'muted' }, `: ${why}`) : '');
    }))) : null;

  // Coverage: a row per driver, a cell per stretch, to scale.
  const cols = h('colgroup', {}, h('col', { class: 'cover-who' }), ...leg.stretches.map((s) => h('col', { style: `width:${pct(s)}` })));
  const head = h('tr', {}, h('th', { scope: 'col' }, 'Driver'), ...leg.stretches.map((s, i) => h('th', { scope: 'col', class: isGap(s) ? 'gap' : '', title: `${stretchName(s)}, ${km(s.length_km)} km` },
    h('span', { class: 'cover-stretch' }, `${i + 1}`), h('span', { class: 'sr' }, `: ${stretchName(s)}, ${km(s.length_km)} km${isGap(s) ? ', no driver' : ''}`))));
  const rows = leg.coverage
    .map((c) => ({ c, ok: c.parts.filter((p) => p.ok).reduce((s, p) => s + (leg.stretches[p.stretch]?.length_km ?? 0), 0) }))
    .sort((a, b) => b.ok - a.ok)
    .map(({ c, ok }) => h('tr', {},
      h('th', { scope: 'row' }, code(c.driver), h('span', { class: 'muted small' }, ` ${Math.round((ok / total) * 100)} %`)),
      ...leg.stretches.map((_, i) => {
        const p = c.parts.find((x) => x.stretch === i);
        const text = !p ? 'not checked' : p.ok ? 'can drive' : (p.reasons ?? []).map(reasonText).join(', ') || 'cannot drive';
        return h('td', { class: `cover-cell ${p?.ok ? 'ok' : 'no'}`, title: text }, h('span', { class: 'sr' }, text), h('span', { 'aria-hidden': 'true' }, p?.ok ? '✓' : '✕'));
      })));

  return h('section', { class: 'cover-leg', 'aria-label': title },
    many ? h('h3', {}, title) : '',
    h('p', { class: 'small' }, `${leg.stretches.length} stretch${leg.stretches.length === 1 ? '' : 'es'}, ${km(total)} km, split where the route knowledge, vehicle, train protection or language needed changes.`),
    h('div', {}, h('b', {}, 'Proposed cover')), cover,
    gapView ?? '',
    h('div', { class: 'cover-scroll' }, h('table', { class: 'cover-table' },
      h('caption', { class: 'sr' }, `Who can drive each stretch of ${title.toLowerCase()}`), cols, h('thead', {}, head), h('tbody', {}, ...rows))),
    h('ol', { class: 'cover-key muted small' }, ...leg.stretches.map((s) => h('li', {}, `${stretchName(s)}, ${km(s.length_km)} km${s.im ? ` · ${displayName(s.im)}` : ''}${s.language ? ` · ${s.language.toUpperCase()}` : ''}`))),
  );
}
