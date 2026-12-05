// Plans: three to five ways to make the journey, compared side by side (UI mockups, Plans
// screen). Runs the request the Plan screen built. Until the planner computes journeys (it
// answers 501), it shows example plans from api/fixtures and says so.
import { PlannerError, type JourneyResponse, type Plan } from '../api/client';
import type { Train } from '../api/types';
import { isStagedPlan, legTimeline } from '../ui/legs';
import { loadDiagnosis, loadJourney } from '../state/journey';
import { diagnosisBox, showCuts } from '../ui/diagnosis';
import { hm, km, networkShare, titles, uniq } from '../ui/plan-text';
import { showPlans } from '../map/routes';
import { h } from '../ui/dom';
import { LEVEL_ORDER, levelBadge, levelLegend } from '../ui/levels';
import type { ScreenDef } from './index';
import { currentRequest, currentTitle, missingTrain } from './plan';
import { helpLink } from './help';
import { shareButton } from '../ui/share';

function card(p: Plan, name: string, selected: boolean, onPick: () => void, detail: HTMLElement, trains: Train[]): HTMLElement {
  const segs = p.legs.flatMap((l) => l.segments);
  const findings = segs.flatMap((s) => s.findings ?? []);
  const ims = uniq(segs.map((s) => s.infrastructure_manager).filter(Boolean));
  const tech = findings.filter((f) => f.category === 'technical').length;
  const counts = p.finding_counts?.length ? p.finding_counts : LEVEL_ORDER.filter((l) => l !== 'A').map((l) => ({ level: l, count: segs.filter((s) => s.level === l).length })).filter((c) => c.count);
  const pick = h('button', { type: 'button', class: 'plan-title', 'aria-pressed': String(selected) }, name);
  pick.addEventListener('click', onPick);
  const cost = p.constraint_cost;
  const worst = segs.find((s) => s.level === p.level && s.findings?.length)?.findings?.[0];
  return h('article', { class: `plan-card${selected ? ' on' : ''}`, 'aria-label': `Plan ${p.rank}` },
    h('div', { class: 'plan-head' }, h('span', { class: 'rank' }, String(p.rank)), levelBadge(p.level), p.is_shortest ? h('span', { class: 'tag' }, 'Shortest') : null),
    pick,
    h('div', { class: 'facts' },
      h('span', {}, h('b', {}, km(p.length_km)), ' km'),
      p.est_minutes ? h('span', {}, 'about ', h('b', {}, hm(p.est_minutes))) : null,
      h('span', {}, p.handovers?.length ? `${p.handovers.length} handover${p.handovers.length > 1 ? 's' : ''}` : 'no handover'),
      h('span', { class: 'muted' }, (p.countries ?? []).join(' · '))),
    isStagedPlan(p) ? legTimeline(p, trains) : null,
    ims.length ? h('div', { class: 'muted small' }, `Infrastructure managers: ${ims.join(', ')}`) : null,
    worst ? h('div', { class: 'why' }, worst.message) : null,
    // What the via and avoid places cost this plan (#155): the best route without them.
    cost ? h('div', { class: 'cost small' }, h('b', {}, 'Without your via and avoid places: '), levelBadge(cost.level, { short: true }), ` ${km(cost.length_km)} km. `, cost.message) : null,
    h('div', { class: 'chips' },
      ...counts.map((c) => h('span', { class: `chip lv-${c.level}` }, `${c.count} × ${c.level}`)),
      findings.length ? h('span', { class: 'muted small' }, `${findings.length} finding${findings.length === 1 ? '' : 's'}: ${tech} technical, ${findings.length - tech} operational`) : h('span', { class: 'muted small' }, 'no findings'),
    ),
    h('div', { class: 'muted small' }, `Network: ${networkShare(p)}`),
    detail,
  );
}

export const plansScreen: ScreenDef = {
  id: 'plans',
  label: 'Plans',
  render(panel, { store, map }) {
    const routes = showPlans(map);
    // Open on wide screens; folded on a phone, where it would cover the map.
    const legend = h('details', { class: 'map-legend', role: 'region', 'aria-label': 'Outcome levels', open: !matchMedia('(max-width: 720px)').matches }, h('summary', { class: 'lbl' }, 'Outcome levels'), levelLegend(), h('p', { class: 'small' }, helpLink('levels', store, 'What the levels mean')));
    map.getContainer().append(legend);
    const heading = h('h2', { id: 'screen-title', tabindex: '-1' }, 'Plans');
    const body = h('div', { class: 'plans', 'aria-live': 'polite' });
    panel.replaceChildren(heading, body);
    let alive = true;
    let cuts: ReturnType<typeof showCuts> | null = null;

    const planLink = (text: string) => {
      const a = h('a', { href: '#screen=plan' }, text);
      a.addEventListener('click', (ev) => { ev.preventDefault(); store.set({ screen: 'plan' }); });
      return a;
    };
    const toPlan = planLink('Plan screen');
    const compareLink = () => {
      const a = h('a', { href: '#screen=compare' }, 'Compare trains');
      a.addEventListener('click', (ev) => { ev.preventDefault(); store.set({ screen: 'compare' }); });
      return a;
    };
    const detailLink = (p: Plan) => {
      const a = h('a', { href: `#screen=detail&plan=${encodeURIComponent(p.id)}`, class: 'more' }, `Why ${p.level}? Findings and data of plan ${p.rank}`);
      a.addEventListener('click', (ev) => { ev.preventDefault(); store.set({ screen: 'detail', plan: p.id }); });
      return a;
    };
    const req = currentRequest(store.get());
    if (!req) {
      const s = store.get();
      body.replaceChildren(missingTrain(s)
        ? h('p', {}, `This link names the train “${s.trn || 'unnamed'}”, which this browser does not have, and carries none of its values. Choose a train on the `, toPlan, '.')
        : h('p', {}, 'No journey asked yet. Say where from, where to and with which train on the ', toPlan, '.'));
      return () => { routes.remove(); legend.remove(); };
    }

    const show = (res: JourneyResponse, example: boolean) => {
      let selected = res.plans[0]?.id ?? null;
      const names = titles(res.plans);
      const render = () => {
        body.replaceChildren(...[
          h('div', { class: 'journey' }, h('b', {}, currentTitle()), ' ', planLink('Change'), ' ', example ? null : compareLink(), ' ', shareButton()),
          example ? h('div', { class: 'note', role: 'status' }, h('b', {}, 'Example plans. '), 'The planner cannot compute journeys yet, so these come from example data and are not your journey.') : null,
          why,
          h('h3', {}, res.plans.length === 1 ? '1 plan found' : `${res.plans.length} plans found`),
          res.diagnosis_available ? h('p', { class: 'muted small' }, 'None of these reaches the levels you accept: they show where the shortest ways fail.') : null,
          ...res.plans.map((p) => card(p, names.get(p.id)!, p.id === selected, () => { selected = p.id; routes.select(selected); render(); }, detailLink(p), req!.trains)),
        ].filter((x): x is HTMLElement => !!x));
      };
      // No plan at the accepted levels: ask the planner where and why the network is cut (#157).
      const why = res.diagnosis_available && !example ? diagnosis() : null;
      if (!res.plans.length) {
        body.replaceChildren(h('div', { class: 'journey' }, h('b', {}, currentTitle()), ' ', planLink('Change')),
          h('div', { class: 'note' }, h('b', {}, 'No plan found. '), res.diagnosis_available ? 'No route reaches the levels you accept.' : 'The network does not connect these places for this train. Try other places or another train on the ', res.diagnosis_available ? null : toPlan, res.diagnosis_available ? null : '.'),
          ...(why ? [why] : []));
        return;
      }
      render();
      routes.set(res.plans, selected).then(() => routes.fit(res.plans));
    };

    function diagnosis(): HTMLElement {
      const box = h('div', { class: 'diag-box', 'aria-live': 'polite' }, h('p', { class: 'loading', role: 'status' }, 'Finding out why…'));
      const ask = () => loadDiagnosis(req!).then((d) => {
        if (!alive) return;
        cuts?.remove();
        cuts = showCuts(map, d);
        box.replaceChildren(diagnosisBox(d, { onShow: (c) => cuts?.show(c), legs: (req!.via?.length ?? 0) + 1 }));
      }, () => {
        if (!alive) return;
        const retry = h('button', { type: 'button', class: 'btn small' }, 'Try again');
        retry.addEventListener('click', () => { box.replaceChildren(h('p', { class: 'loading', role: 'status' }, 'Finding out why…')); ask(); });
        box.replaceChildren(h('div', { class: 'note err-box', role: 'alert' }, 'The planner could not say why. ', retry));
      });
      ask();
      return box;
    }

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
      loadJourney(req).then(
        ({ res, example }) => alive && show(res, example),
        (e: unknown) => {
          if (!alive) return;
          const st = e instanceof PlannerError ? e.status : 0;
          const what = st === 404 ? 'One of the places is not on the RINF network.' : st === 422 ? 'The planner did not accept this journey.' : 'The planner cannot be reached or failed.';
          const retry = h('button', { type: 'button', class: 'btn' }, 'Try again');
          retry.addEventListener('click', run);
          body.replaceChildren(h('div', { class: 'note err-box', role: 'alert' }, `${what} Change the journey on the `, toPlan, '.', st === 404 || st === 422 ? null : h('div', {}, retry)));
        },
      ).finally(() => clearInterval(tick));
    };
    run();

    return () => { alive = false; clearInterval(tick); routes.remove(); legend.remove(); cuts?.remove(); };
  },
};
