// Plans: three to five ways to make the journey, compared side by side (UI mockups, Plans
// screen). Runs the request the Plan screen built. Until the planner computes journeys (it
// answers 501), it shows example plans from api/fixtures and says so.
import EXAMPLE from '../api/fixtures/journey-antwerpen-milano.json';
import { api, PlannerError, type JourneyResponse, type Level, type Plan } from '../api/client';
import { showPlans } from '../map/routes';
import { h } from '../ui/dom';
import { LEVEL_ORDER, LEVEL_TEXT, levelBadge, levelLegend } from '../ui/levels';
import type { ScreenDef } from './index';
import { currentRequest, currentTitle } from './plan';

const NETWORK: Record<string, string> = { micro: 'micro topology', sol: 'sections of line', border: 'border links', connector: 'connectors' };

const hm = (min: number) => `${Math.floor(min / 60)} h ${String(Math.round(min % 60)).padStart(2, '0')}`;
const uniq = <T>(xs: T[]) => [...new Set(xs)];
const km = (n: number) => Math.round(n).toLocaleString('en');

/** Share of the plan's length on each network level, e.g. "micro topology 81 % · sections of line 19 %". */
function networkShare(p: Plan): string {
  const by = new Map<string, number>();
  for (const s of p.legs.flatMap((l) => l.segments)) by.set(s.network_level, (by.get(s.network_level) ?? 0) + (s.to_km - s.from_km));
  const total = [...by.values()].reduce((a, b) => a + b, 0) || 1;
  return [...by].sort((a, b) => b[1] - a[1]).map(([k, v]) => `${NETWORK[k] ?? k} ${Math.round((v / total) * 100)} %`).join(' · ');
}

/** A title from the places that set this plan apart: the rarest among all plans, in route order. */
function titles(plans: Plan[]): Map<string, string> {
  const placesOf = (p: Plan) => uniq(p.legs.flatMap((l) => l.segments).slice(1).map((s) => s.from_place).filter((x): x is string => !!x));
  const freq = new Map<string, number>();
  for (const p of plans) for (const x of placesOf(p)) freq.set(x, (freq.get(x) ?? 0) + 1);
  return new Map(plans.map((p) => {
    const own = placesOf(p);
    const keep = new Set([...own].sort((a, b) => freq.get(a)! - freq.get(b)!).slice(0, 2));
    const via = own.filter((x) => keep.has(x));
    const t = via.length ? `Via ${via.join(' and ')}` : `Plan ${p.rank}`;
    return [p.id, p.is_shortest ? `${t} (shortest route)` : t];
  }));
}

function card(p: Plan, name: string, selected: boolean, onPick: () => void): HTMLElement {
  const segs = p.legs.flatMap((l) => l.segments);
  const findings = segs.flatMap((s) => s.findings ?? []);
  const ims = uniq(segs.map((s) => s.infrastructure_manager).filter(Boolean));
  const tech = findings.filter((f) => f.category === 'technical').length;
  const counts = p.finding_counts?.length ? p.finding_counts : LEVEL_ORDER.filter((l) => l !== 'A').map((l) => ({ level: l, count: segs.filter((s) => s.level === l).length })).filter((c) => c.count);
  const pick = h('button', { type: 'button', class: 'plan-title', 'aria-pressed': String(selected) }, name);
  pick.addEventListener('click', onPick);
  const worst = segs.find((s) => s.level === p.level && s.findings?.length)?.findings?.[0];
  return h('article', { class: `plan-card${selected ? ' on' : ''}`, 'aria-label': `Plan ${p.rank}` },
    h('div', { class: 'plan-head' }, h('span', { class: 'rank' }, String(p.rank)), levelBadge(p.level), p.is_shortest ? h('span', { class: 'tag' }, 'Shortest') : null),
    pick,
    h('div', { class: 'facts' },
      h('span', {}, h('b', {}, km(p.length_km)), ' km'),
      p.est_minutes ? h('span', {}, 'about ', h('b', {}, hm(p.est_minutes))) : null,
      h('span', {}, p.handovers?.length ? `${p.handovers.length} handover${p.handovers.length > 1 ? 's' : ''}` : 'no handover'),
      h('span', { class: 'muted' }, (p.countries ?? []).join(' · '))),
    ims.length ? h('div', { class: 'muted small' }, `Infrastructure managers: ${ims.join(', ')}`) : null,
    worst ? h('div', { class: 'why' }, worst.message) : null,
    h('div', { class: 'chips' },
      ...counts.map((c) => h('span', { class: 'chip', style: `background:${LEVEL_TEXT[c.level as Level].bg};color:${LEVEL_TEXT[c.level as Level].ink}` }, `${c.count} × ${c.level}`)),
      findings.length ? h('span', { class: 'muted small' }, `${findings.length} finding${findings.length === 1 ? '' : 's'}: ${tech} technical, ${findings.length - tech} operational`) : h('span', { class: 'muted small' }, 'no findings'),
    ),
    h('div', { class: 'muted small' }, `Network: ${networkShare(p)}`),
  );
}

export const plansScreen: ScreenDef = {
  id: 'plans',
  label: 'Plans',
  render(panel, { store, map }) {
    const routes = showPlans(map);
    // Open on wide screens; folded on a phone, where it would cover the map.
    const legend = h('details', { class: 'map-legend', role: 'region', 'aria-label': 'Outcome levels', open: !matchMedia('(max-width: 720px)').matches }, h('summary', { class: 'lbl' }, 'Outcome levels'), levelLegend());
    map.getContainer().append(legend);
    const heading = h('h2', { id: 'screen-title', tabindex: '-1' }, 'Plans');
    const body = h('div', { class: 'plans', 'aria-live': 'polite' });
    panel.replaceChildren(heading, body);
    let alive = true;

    const planLink = (text: string) => {
      const a = h('a', { href: '#screen=plan' }, text);
      a.addEventListener('click', (ev) => { ev.preventDefault(); store.set({ screen: 'plan' }); });
      return a;
    };
    const toPlan = planLink('Plan screen');
    const req = currentRequest();
    if (!req) {
      body.replaceChildren(h('p', {}, 'No journey asked yet. Say where from, where to and with which train on the ', toPlan, '.'));
      return () => { routes.remove(); legend.remove(); };
    }

    const show = (res: JourneyResponse, example: boolean) => {
      let selected = res.plans[0]?.id ?? null;
      const names = titles(res.plans);
      const render = () => {
        body.replaceChildren(...[
          h('div', { class: 'journey' }, h('b', {}, currentTitle()), ' ', planLink('Change')),
          example ? h('div', { class: 'note', role: 'status' }, h('b', {}, 'Example plans. '), 'The planner cannot compute journeys yet, so these come from example data and are not your journey.') : null,
          h('h3', {}, res.plans.length === 1 ? '1 plan found' : `${res.plans.length} plans found`),
          ...res.plans.map((p) => card(p, names.get(p.id)!, p.id === selected, () => { selected = p.id; routes.select(selected); render(); })),
        ].filter((x): x is HTMLElement => !!x));
      };
      if (!res.plans.length) {
        body.replaceChildren(h('div', { class: 'note' }, h('b', {}, 'No plan found. '), res.diagnosis_available ? 'No route reaches the levels you accept. Accept more levels on the ' : 'The network does not connect these places for this train. Try other places or another train on the ', toPlan, '.'));
        return;
      }
      render();
      routes.set(res.plans, selected).then(() => routes.fit(res.plans));
    };

    // Loading: long journeys can take a while, so say how long it has been.
    let tick: ReturnType<typeof setInterval> | undefined;
    const run = () => {
      const started = Date.now();
      const status = h('p', { class: 'loading', role: 'status' }, 'Finding routes…');
      body.replaceChildren(status);
      tick = setInterval(() => {
        const s = Math.round((Date.now() - started) / 1000);
        if (s >= 3) status.textContent = `Finding routes… ${s} s. Journeys across several countries can take up to a minute.`;
      }, 1000);
      api.journeys(req).then(
        (res) => alive && show(res, false),
        (e: unknown) => {
          if (!alive) return;
          const st = e instanceof PlannerError ? e.status : 0;
          if (st === 501) return show(EXAMPLE as JourneyResponse, true);
          const what = st === 404 ? 'One of the places is not on the RINF network.' : st === 422 ? 'The planner did not accept this journey.' : 'The planner cannot be reached or failed.';
          const retry = h('button', { type: 'button', class: 'btn' }, 'Try again');
          retry.addEventListener('click', run);
          body.replaceChildren(h('div', { class: 'note err-box', role: 'alert' }, `${what} Change the journey on the `, toPlan, '.', st === 404 || st === 422 ? null : h('div', {}, retry)));
        },
      ).finally(() => clearInterval(tick));
    };
    run();

    return () => { alive = false; clearInterval(tick); routes.remove(); legend.remove(); };
  },
};
