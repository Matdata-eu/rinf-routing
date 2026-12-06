// Plans: three to five ways to make the journey, compared side by side (UI mockups, Plans
// screen). Runs the request the Plan screen built. Until the planner computes journeys (it
// answers 501), it shows example plans from api/fixtures and says so.
import { compareOn } from '../state/limits';
import type { JourneyResponse, Plan } from '../api/client';
import { busyBox, cancelledBox, problemBox, problemOf } from '../ui/problem';
import type { Train } from '../api/types';
import { isStagedPlan, legTimeline } from '../ui/legs';
import { loadDiagnosis, loadJourney } from '../state/journey';
import { diagnosisBox, showCuts } from '../ui/diagnosis';
import { checkedOnlyNote, hm, km, networkShare, titles, uniq } from '../ui/plan-text';
import { showPlans } from '../map/routes';
import { h } from '../ui/dom';
import { LEVEL_ORDER, levelBadge, levelLegend } from '../ui/levels';
import type { ScreenDef } from './index';
import { currentRequest, currentTitle, missingTrain } from './plan';
import { helpLink } from './help';
import { shareButton } from '../ui/share';
import { list, rich, t } from '../i18n';

function card(p: Plan, name: string, selected: boolean, onPick: () => void, detail: HTMLElement, trains: Train[], notSearched?: string[]): HTMLElement {
  const segs = p.legs.flatMap((l) => l.segments);
  const findings = segs.flatMap((s) => s.findings ?? []);
  const ims = uniq(segs.map((s) => s.infrastructure_manager).filter(Boolean));
  const tech = findings.filter((f) => f.category === 'technical').length;
  const counts = p.finding_counts?.length ? p.finding_counts : LEVEL_ORDER.filter((l) => l !== 'A').map((l) => ({ level: l, count: segs.filter((s) => s.level === l).length })).filter((c) => c.count);
  const pick = h('button', { type: 'button', class: 'plan-title', 'aria-pressed': String(selected) }, name);
  pick.addEventListener('click', onPick);
  const cost = p.constraint_cost;
  const worst = segs.find((s) => s.level === p.level && s.findings?.length)?.findings?.[0];
  return h('article', { class: `plan-card${selected ? ' on' : ''}`, 'aria-label': t('plans.card', { n: p.rank }) },
    h('div', { class: 'plan-head' }, h('span', { class: 'rank' }, String(p.rank)), levelBadge(p.level), p.is_shortest ? h('span', { class: 'tag' }, t('plans.shortest')) : null),
    pick,
    h('div', { class: 'facts' },
      h('span', {}, ...rich('plans.km', { km: km(p.length_km) })),
      p.est_minutes ? h('span', {}, ...rich('plans.about', { time: hm(p.est_minutes) })) : null,
      h('span', {}, t('plans.handovers', { n: p.handovers?.length ?? 0 })),
      h('span', { class: 'muted', translate: 'no' }, (p.countries ?? []).join(' · '))),
    isStagedPlan(p) ? legTimeline(p, trains) : null,
    checkedOnlyNote(p, notSearched, trains),
    p.changes?.length ? h('div', { class: 'small changes-count' }, t('changes.card', { n: p.changes.length })) : null,
    ims.length ? h('div', { class: 'muted small' }, t('plans.ims', { names: ims.join(', ') })) : null,
    worst ? h('div', { class: 'why', translate: 'no' }, worst.message) : null,
    // What the via and avoid places cost this plan (#155): the best route without them.
    cost ? h('div', { class: 'cost small' }, h('b', {}, `${t('plans.withoutPlaces')} `), levelBadge(cost.level, { short: true }), ` ${t('plans.costKm', { km: km(cost.length_km) })} `, h('span', { translate: 'no' }, cost.message)) : null,
    h('div', { class: 'chips' },
      ...counts.map((c) => h('span', { class: `chip lv-${c.level}` }, t('plans.count', { n: c.count, level: c.level }))),
      findings.length ? h('span', { class: 'muted small' }, t('plans.findings', { n: findings.length, technical: tech, operational: findings.length - tech })) : h('span', { class: 'muted small' }, t('plans.noFindings')),
    ),
    h('div', { class: 'muted small' }, t('plans.network', { share: networkShare(p) })),
    detail,
  );
}

/** Which trains the planner only checked along the main train's routes (#260). */
function notSearchedNote(res: JourneyResponse, trains: Train[]): HTMLElement | null {
  const ids = res.trains_not_searched ?? [];
  if (!ids.length) return null;
  const names = h('b', { translate: 'no' }, list(ids.map((id) => trains.find((x) => x.id === id)?.label ?? id)));
  return h('p', { class: 'not-searched small', id: 'not-searched' }, ...rich('plans.notSearched', { trains: names, n: ids.length }));
}

export const plansScreen: ScreenDef = {
  id: 'plans',
  render(panel, { store, map }) {
    const routes = showPlans(map);
    // Open on wide screens; folded on a phone, where it would cover the map.
    const legend = h('details', { class: 'map-legend', role: 'region', 'aria-label': t('plans.legend'), open: !matchMedia('(max-width: 720px)').matches }, h('summary', { class: 'lbl' }, t('plans.legend')), levelLegend(), h('p', { class: 'small' }, helpLink('levels', store, t('help.levelsLink'))));
    map.getContainer().append(legend);
    const heading = h('h2', { id: 'screen-title', tabindex: '-1' }, t('plans.title'));
    const body = h('div', { class: 'plans', 'aria-live': 'polite' });
    panel.replaceChildren(heading, body);
    let alive = true;
    let cuts: ReturnType<typeof showCuts> | null = null;

    const planLink = (text: string) => {
      const a = h('a', { href: '#screen=plan' }, text);
      a.addEventListener('click', (ev) => { ev.preventDefault(); store.set({ screen: 'plan' }); });
      return a;
    };
    const toPlan = planLink(t('plans.planScreen'));
    const compareLink = () => {
      const a = h('a', { href: '#screen=compare' }, t('plans.compare'));
      a.addEventListener('click', (ev) => { ev.preventDefault(); store.set({ screen: 'compare' }); });
      return a;
    };
    const detailLink = (p: Plan) => {
      const a = h('a', { href: `#screen=detail&plan=${encodeURIComponent(p.id)}`, class: 'more' }, t('plans.why', { level: p.level, n: p.rank }));
      a.addEventListener('click', (ev) => { ev.preventDefault(); store.set({ screen: 'detail', plan: p.id }); });
      return a;
    };
    const req = currentRequest(store.get());
    if (!req) {
      const s = store.get();
      body.replaceChildren(missingTrain(s)
        ? h('p', {}, ...rich('plans.missingTrain', { name: s.trn || t('plans.unnamed'), link: toPlan }))
        : h('p', {}, ...rich('plans.noJourney', { link: toPlan })));
      return () => { routes.remove(); legend.remove(); };
    }

    const show = (res: JourneyResponse, example: boolean) => {
      let selected = res.plans[0]?.id ?? null;
      const names = titles(res.plans);
      const render = () => {
        body.replaceChildren(...[
          h('div', { class: 'journey' }, h('b', { translate: 'no' }, currentTitle()), ' ', planLink(t('plans.change')), ' ', example || !compareOn() ? null : compareLink(), ' ', shareButton()),
          example ? h('div', { class: 'note', role: 'status' }, ...rich('plans.example')) : null,
          why,
          h('h3', {}, t('plans.found', { n: res.plans.length })),
          res.diagnosis_available ? h('p', { class: 'muted small' }, t('plans.noneAccepted')) : null,
          notSearchedNote(res, req!.trains),
          ...res.plans.map((p) => card(p, names.get(p.id)!, p.id === selected, () => { selected = p.id; routes.select(selected); render(); }, detailLink(p), req!.trains, res.trains_not_searched)),
        ].filter((x): x is HTMLElement => !!x));
      };
      // No plan at the accepted levels: ask the planner where and why the network is cut (#157).
      const why = res.diagnosis_available && !example ? diagnosis() : null;
      if (!res.plans.length) {
        body.replaceChildren(h('div', { class: 'journey' }, h('b', { translate: 'no' }, currentTitle()), ' ', planLink(t('plans.change'))),
          h('div', { class: 'note' }, ...(res.diagnosis_available ? rich('plans.noPlan') : rich('plans.noPlanNetwork', { link: toPlan }))),
          ...(why ? [why] : []));
        return;
      }
      render();
      routes.set(res.plans, selected).then(() => routes.fit(res.plans));
    };

    function diagnosis(): HTMLElement {
      const box = h('div', { class: 'diag-box', 'aria-live': 'polite' }, h('p', { class: 'loading', role: 'status' }, t('plans.findingWhy')));
      const ask = () => loadDiagnosis(req!).then((d) => {
        if (!alive) return;
        cuts?.remove();
        cuts = showCuts(map, d);
        box.replaceChildren(diagnosisBox(d, { onShow: (c) => cuts?.show(c), legs: (req!.via?.length ?? 0) + 1 }));
      }, (e: unknown) => {
        if (!alive) return;
        const p = problemOf(e, { doing: t('plans.doingWhy'), notYet: t('plans.notYetWhy') });
        if (p) box.replaceChildren(problemBox(p, () => { box.replaceChildren(h('p', { class: 'loading', role: 'status' }, t('plans.findingWhy'))); ask(); }));
      });
      ask();
      return box;
    }

    // Loading: long journeys can take a while, so say how long it has been, and let the user stop.
    let ctl: AbortController | null = null;
    let busy: ReturnType<typeof busyBox> | null = null;
    const run = () => {
      ctl?.abort();
      const mine = ctl = new AbortController();
      busy?.stop();
      busy = busyBox(t('plans.finding'), () => mine.abort(), { slowText: t('plans.slow') });
      body.replaceChildren(busy.el);
      loadJourney(req, mine.signal).then(
        ({ res, example }) => alive && show(res, example),
        (e: unknown) => {
          if (!alive || mine !== ctl) return;
          const p = problemOf(e, { doing: t('plans.doing'), status: { 404: t('plans.unknownPlace'), 422: t('plans.refused') } });
          body.replaceChildren(p
            ? problemBox(p, run, [' ', ...rich('plans.changeOn', { link: toPlan })])
            : h('div', {}, cancelledBox(t('plans.finding'), run), h('p', {}, ...rich('plans.changeOn', { link: planLink(t('plans.planScreen')) }))));
        },
      ).finally(() => { if (mine === ctl) busy?.stop(); });
    };
    run();

    return () => { alive = false; ctl?.abort(); busy?.stop(); routes.remove(); legend.remove(); cuts?.remove(); };
  },
};
