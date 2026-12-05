// Plan detail: why a plan has its outcome level (UI mockups, Plan detail screen). Findings read as
// sentences, grouped by segment and worst first, with the place, both values and the vehicle that
// sets the train's value; links to the element in RINF Describe and to the rule. A second tab
// says which data the plan was computed on. Under the map, the strip along the route (#133).
import { lastMeta, type Finding, type JourneyRequest, type JourneyResponse, type Level, type Plan, type Segment } from '../api/client';
import { showPlans } from '../map/routes';
import { loadJourney } from '../state/journey';
import { h } from '../ui/dom';
import { problemBox, problemOf } from '../ui/problem';
import { LEVEL_ORDER, levelBadge, levelLegend } from '../ui/levels';
import { changesPanel } from '../ui/changes';
import { showClosed } from '../map/closed-layer';
import { isNoMap } from '../map/no-map';
import { checkedOnlyNote, findingLevel, needsCheck, hm, km, NETWORK, placeOf, segFacts, titles, uniq } from '../ui/plan-text';
import { routeStrip } from '../ui/route-strip';
import { driverCoverPanel } from '../ui/driver-cover';
import { driversOn, exportsOn, noteDrivers, noteExports } from '../state/limits';
import { printSheet } from '../ui/print-sheet';
import { download, exportName, planCsv, planGeoJson } from '../state/plan-export';
import { routebookLink } from '../state/routebook-link';
import type { ScreenDef } from './index';
import { helpLink } from './help';
import { currentRequest, currentTitle } from './plan';
import { dayEl, rich, t } from '../i18n';

export { findingLevel };

const worse = (a: Level, b: Level) => LEVEL_ORDER.indexOf(b) - LEVEL_ORDER.indexOf(a);
const place = placeOf;
const span = (s: Segment) => t('detail.span', { from: km(s.from_km), to: km(s.to_km), length: km(s.to_km - s.from_km) });
const lastPart = (iri: string) => decodeURIComponent(iri.replace(/[#/]+$/, '').split(/[#/]/).pop() ?? iri);

/** Rule name from /api/meta, or the key in words until meta lists the rule. */
function ruleLabel(f: Finding): string {
  const r = lastMeta()?.rules.find((x) => x.key === f.key || x.iri === f.rule);
  if (r) return r.label;
  const words = f.key.replace(/([a-z])([A-Z])/g, '$1 $2').toLowerCase();
  return words.charAt(0).toUpperCase() + words.slice(1);
}
const ruleHelp = (f: Finding) => lastMeta()?.rules.find((x) => x.key === f.key || x.iri === f.rule)?.help;

/** Only http(s) links from planner data reach an href. */
const safe = (url: string) => (/^https?:\/\//i.test(url) ? url : '#');

/** The element's RINF Describe page: a template with {iri} and {env}, from the environment's
 *  describe_url in /api/meta once the planner sends it (#80), else VITE_DESCRIBE_URL; without
 *  either the link goes to the IRI itself, which ERA's server resolves. */
function describeUrl(iri: string, env: string): string {
  const fromMeta = (lastMeta()?.environments.find((e) => e.id === env) as { describe_url?: string | null } | undefined)?.describe_url;
  const tpl = fromMeta || import.meta.env.VITE_DESCRIBE_URL;
  return safe(tpl ? tpl.replaceAll('{iri}', encodeURIComponent(iri)).replaceAll('{env}', encodeURIComponent(env)) : iri);
}

/** A finding's level badge: "B · Check needed" when the track asks for a specific check. */
const findingBadge = (f: Finding) => levelBadge(findingLevel(f), { short: true, ...(needsCheck(f) ? { label: t('level.B.check') } : {}) });

function setBy(f: Finding, req: JourneyRequest, leg: string): string {
  const train = req.trains.find((x) => x.id === leg) ?? req.trains[0];
  if (!f.set_by?.length) return t('detail.wholeTrain');
  return f.set_by.map((id) => train?.vehicles.find((v) => v.id === id)?.label ?? id).join(', ');
}

function actions(f: Finding, s: Segment): string[] {
  const im = s.infrastructure_manager ?? t('detail.theIm');
  // A value is missing: completing it is what helps, not the rule's remedies for a failure.
  if (f.result === 'not_checked') return [t('act.addValue')];
  if (f.result === 'unknown' && !f.mitigation?.includes('specific_check')) return [t('act.publish', { im })];
  const text: Record<string, string> = {
    other_route: t('act.other_route'),
    special_permission: t('act.special_permission', { im }),
    traction_change: t('act.traction_change'),
    transloading: t('act.transloading'),
    exceptional_transport: t('act.exceptional_transport', { im }),
    replan_train: t('act.replan_train'),
    complete_data: t('act.publish', { im }),
    specific_check: t('act.specific_check', { im }),
  };
  return (f.mitigation ?? []).map((m) => text[m]).filter(Boolean);
}

/** What the plan's level means for this plan, with the length it concerns. */
const summary = (l: Level, n: string) => rich(`detail.summary.${l}`, { km: n });

export const detailScreen: ScreenDef = {
  id: 'detail',
  navAs: 'plans',
  render(panel, { store, map }) {
    const routes = showPlans(map);
    const legend = h('details', { class: 'map-legend', role: 'region', 'aria-label': t('plans.legend'), open: !matchMedia('(max-width: 720px)').matches }, h('summary', { class: 'lbl' }, t('plans.legend')), levelLegend(), h('p', { class: 'small' }, helpLink('levels', store, t('help.levelsLink'))));
    map.getContainer().append(legend);
    const back = h('a', { href: '#screen=plans', class: 'back' }, t('detail.allPlans'));
    back.addEventListener('click', (ev) => { ev.preventDefault(); store.set({ screen: 'plans', plan: '' }); });
    const heading = h('h2', { id: 'screen-title', tabindex: '-1' }, t('detail.title'));
    const body = h('div', { class: 'detail', 'aria-live': 'polite' });
    panel.replaceChildren(back, heading, body);
    let alive = true;
    let strip: HTMLElement | null = null;
    let closedOff: () => void = () => undefined;
    let sheet: HTMLElement | null = null;
    let makeSheet: ((img: string | null) => HTMLElement) | null = null;
    // Ctrl+P works too: the sheet is then built at once, without waiting for a picture of the map.
    const beforePrint = () => { if (!sheet && makeSheet) { sheet = makeSheet(lastImage); document.body.append(sheet); } };
    const afterPrint = () => { sheet?.remove(); sheet = null; };
    let lastImage: string | null = null;
    addEventListener('beforeprint', beforePrint);
    addEventListener('afterprint', afterPrint);
    const done = () => {
      alive = false; closedOff(); routes.remove(); legend.remove(); strip?.remove(); map.getContainer().classList.remove('has-strip');
      afterPrint(); removeEventListener('beforeprint', beforePrint); removeEventListener('afterprint', afterPrint);
    };

    /** A picture of the map once it has drawn the whole plan (WebGL keeps no buffer, so it is taken
     *  in the render event). Null when the map does not draw within a few seconds. */
    function mapPicture(): Promise<string | null> {
      return new Promise((ok) => {
        const give = (v: string | null) => { clearTimeout(timer); ok(v); };
        const timer = setTimeout(() => give(null), 4000);
        const snap = () => {
          map.once('render', () => { try { give(map.getCanvas().toDataURL('image/png')); } catch { give(null); } });
          map.triggerRepaint();
        };
        if (map.loaded() && map.areTilesLoaded()) snap(); else map.once('idle', snap);
      });
    }

    const req = currentRequest(store.get());
    const toPlan = h('a', { href: '#screen=plan' }, t('plans.planScreen'));
    toPlan.addEventListener('click', (ev) => { ev.preventDefault(); store.set({ screen: 'plan', plan: '' }); });
    if (!req) {
      body.replaceChildren(h('p', {}, ...rich('detail.noJourney', { link: toPlan })));
      return done;
    }

    const load = () => {
    body.replaceChildren(h('p', { class: 'loading', role: 'status' }, t('detail.loading')));
    loadJourney(req).then(({ res, example }) => {
      if (!alive) return;
      const plan = res.plans.find((p) => p.id === store.get().plan);
      if (!plan) {
        body.replaceChildren(h('p', {}, `${t('detail.notFound')} `, back.cloneNode(true) as HTMLElement));
        body.querySelector('a')?.addEventListener('click', (ev) => { ev.preventDefault(); store.set({ screen: 'plans', plan: '' }); });
        return;
      }
      back.textContent = t('detail.allPlansN', { n: res.plans.length });
      heading.textContent = titles(res.plans).get(plan.id)!;
      routes.set([plan], plan.id).then(() => routes.fit([plan]));
      closedOff();
      closedOff = showClosed(map, (res.closed_today ?? []).map((c) => c.element));
      renderPlan(plan, res, example, req);
    }, (e: unknown) => {
      if (!alive) return;
      const p = problemOf(e, { doing: t('detail.doing'), status: { 404: t('plans.unknownPlace'), 422: t('plans.refused') } });
      const toPlans = h('a', { href: '#screen=plans' }, t('detail.toPlans'));
      toPlans.addEventListener('click', (ev) => { ev.preventDefault(); store.set({ screen: 'plans', plan: '' }); });
      if (p) body.replaceChildren(problemBox(p, load, [' ', ...rich('detail.goBack', { link: toPlans })]));
    });
    };
    load();

    function renderPlan(plan: Plan, res: JourneyResponse, example: boolean, req: JourneyRequest) {
      const segs = plan.legs.flatMap((l) => l.segments.map((s) => ({ s, leg: l.train })));
      const ims = uniq(segs.map(({ s }) => s.infrastructure_manager).filter((x): x is string => !!x));
      const worstKm = segs.filter(({ s }) => s.level === plan.level).reduce((a, { s }) => a + s.to_km - s.from_km, 0);
      const said = summary(plan.level, km(worstKm));
      const withFindings = segs.filter(({ s }) => s.findings?.length).sort((a, b) => worse(a.s.level, b.s.level) || a.s.from_km - b.s.from_km);
      const nFindings = withFindings.reduce((a, { s }) => a + s.findings!.length, 0);
      const clean = segs.filter(({ s }) => !s.findings?.length);

      const head = h('div', { class: 'detail-head' },
        h('div', { class: 'plan-head' }, levelBadge(plan.level), h('span', { class: 'muted small' }, t('detail.rank', { n: plan.rank, total: res.plans.length, tier: plan.tier }))),
        h('div', { class: 'facts' },
          h('span', {}, ...rich('plans.km', { km: km(plan.length_km) })),
          plan.est_minutes ? h('span', {}, ...rich('plans.about', { time: hm(plan.est_minutes) })) : null,
          h('span', {}, t('plans.handovers', { n: plan.handovers?.length ?? 0 })),
          h('span', { class: 'muted', translate: 'no' }, (plan.countries ?? []).join(' · '))),
        ims.length ? h('div', { class: 'muted small' }, t('plans.ims', { names: ims.join(', ') })) : null,
        checkedOnlyNote(plan, res.trains_not_searched, req.trains),
        h('div', { class: `summary lv-${plan.level}` }, ...said),
        changesPanel(plan, res.closed_today ?? [], {
          date: res.date ?? req.date,
          element: (iri) => h('a', { href: describeUrl(iri, store.get().env), target: '_blank', rel: 'noopener', title: iri, translate: 'no' }, lastPart(iri), h('span', { class: 'sr' }, ` ${t('detail.newTab')}`)),
          rule: (key) => ruleLabel({ key, rule: '' } as Finding),
          show: (s) => routes.highlight(plan, s.from_km, s.to_km),
        }),
        h('div', { class: 'journey' }, h('span', { translate: 'no' }, currentTitle())),
        example ? h('div', { class: 'note', role: 'status' }, ...rich('detail.example')) : null,
      );

      // Findings, worst segment first. Opening a finding marks its segment on the map.
      const findings = h('div', { class: 'findings' },
        ...withFindings.map(({ s, leg }) => h('section', { class: 'seg-group', 'aria-label': place(s) },
          h('h3', {}, levelBadge(s.level, { short: true }), ' ', place(s)),
          h('div', { class: 'muted small' }, ...segFacts(s, span(s))),
          ...s.findings!.slice().sort((a, b) => worse(findingLevel(a), findingLevel(b))).map((f) => findingCard(f, s, leg, plan, req)),
        )),
        clean.length ? h('details', { class: 'pass' }, h('summary', {}, levelBadge('A', { short: true }), ` ${t('detail.passing', { n: clean.length, total: segs.length })}`),
          h('ul', {}, ...clean.map(({ s }) => h('li', {}, `${place(s)} · ${span(s)}`)))) : null,
        nFindings ? null : h('p', {}, t('detail.noFindings')),
      );

      // Take the plan out: print or PDF, CSV for a spreadsheet, GeoJSON for a GIS (#144).
      const title = heading.textContent ?? t('plan.titleRank', { n: plan.rank });
      const env = lastMeta()?.environments.find((e) => e.id === store.get().env);
      makeSheet = (img) => printSheet({
        plan, res, req, title, journey: currentTitle(), mapImage: img, link: location.href,
        data: env?.data_version ? t('detail.dataVersion', { env: env.label, version: env.data_version }) : t('detail.data', { env: env?.label ?? store.get().env.toUpperCase() }),
        ruleLabel, setBy: (f, leg) => setBy(f, req, leg), actions,
      });
      if (!exportsOn()) makeSheet = null; // a demo prints no report sheet either
      const printBtn = h('button', { type: 'button', class: 'btn small' }, t('detail.print'));
      printBtn.addEventListener('click', async () => {
        printBtn.disabled = true;
        routes.highlight(null, 0, 0, { zoom: false });
        routes.fit([plan]);
        lastImage = isNoMap(map) ? null : await mapPicture();
        printBtn.disabled = false;
        if (!alive) return;
        afterPrint();
        sheet = makeSheet!(lastImage);
        document.body.append(sheet);
        print();
      });
      const csvBtn = h('button', { type: 'button', class: 'btn small' }, t('detail.csv'));
      csvBtn.addEventListener('click', () => download(exportName(plan, title, 'csv'), planCsv(plan, req, lastMeta()?.rules ?? []), 'text/csv;charset=utf-8'));
      const geoBtn = h('button', { type: 'button', class: 'btn small' }, t('detail.geojson'));
      geoBtn.addEventListener('click', () => download(exportName(plan, title, 'geojson'), `${JSON.stringify(planGeoJson(plan, req, title), null, 1)}\n`, 'application/geo+json'));
      // The same route in RINF Routebook (rinf-routebook#55): only the route and the environment travel.
      const rbHref = routebookLink(env?.routebook_url, store.get().env, plan);
      const rbLink = rbHref ? h('a', { class: 'btn small routebook-link', href: rbHref, target: '_blank', rel: 'noopener', title: t('detail.routebookTitle') }, t('detail.routebook')) : null;
      head.append(exportsOn()
        ? h('div', { class: 'row exports', role: 'group', 'aria-label': t('detail.exports') }, printBtn, csvBtn, geoBtn, rbLink)
        : h('div', {}, rbLink ? h('div', { class: 'row exports' }, rbLink) : null, noteExports()));

      const data = dataPanel(plan, res, req);
      const drivers = driversOn() ? driverCoverPanel(plan, req, { onDriversScreen: () => store.set({ screen: 'drivers' }) }) : h('div', { class: 'cover' }, noteDrivers());
      const tabs = tablist([[t('detail.tabFindings', { n: nFindings }), findings], [t('detail.tabData'), data], [t('detail.tabDrivers'), drivers]]);
      body.replaceChildren(head, tabs);

      // The strip along the route, under the map.
      const legOf = (s: Segment) => segs.find((x) => x.s === s)?.leg ?? plan.legs[0]?.train ?? '';
      strip?.remove();
      strip = routeStrip(plan, {
        onShow: (s, zoom) => { if (s) routes.highlight(plan, s.from_km, s.to_km, { zoom }); else routes.highlight(null, 0, 0, { zoom: false }); },
        info: (s, prev) => stripInfo(s, prev, legOf(s), req),
      });
      map.getContainer().append(strip);
      map.getContainer().classList.add('has-strip');
    }

    /** One segment, for the strip: where, its level, what changes from the segment before, its
     *  findings, and what would help (from the findings' mitigations, not computed here). */
    function stripInfo(s: Segment, prev: Segment | null, leg: string, req: JourneyRequest): HTMLElement {
      const fs = (s.findings ?? []).slice().sort((a, b) => worse(findingLevel(a), findingLevel(b)));
      const keys = new Set(fs.map((f) => f.key));
      const before = new Set((prev?.findings ?? []).map((f) => f.key));
      const starts = fs.filter((f) => !before.has(f.key)).map(ruleLabel);
      const ends = (prev?.findings ?? []).filter((f) => !keys.has(f.key)).map(ruleLabel);
      const changes = [starts.length ? t('detail.from', { rules: uniq(starts).join(', ') }) : '', ends.length ? t('detail.noLonger', { rules: uniq(ends).join(', ') }) : ''].filter(Boolean);
      const help = uniq(fs.flatMap((f) => actions(f, s)));
      return h('div', {},
        h('div', { class: 'plan-head' }, levelBadge(s.level, { short: true }), h('b', { translate: 'no' }, place(s)),
          h('span', { class: 'muted small' }, ...segFacts(s, span(s)))),
        prev && changes.length ? h('p', { class: 'small' }, ...rich('detail.changes', { changes: changes.join('; ') })) : null,
        fs.length
          ? h('ul', { class: 'strip-findings' }, ...fs.map((f) => h('li', {}, findingBadge(f), ' ', h('b', { translate: 'no' }, ruleLabel(f)), ': ', h('span', { translate: 'no' }, f.message),
            f.set_by?.length ? h('span', { class: 'muted' }, ` (${setBy(f, req, leg)})`) : null)))
          : h('p', { class: 'small' }, t('detail.allPassHere')),
        help.length ? h('div', { class: 'small' }, ...rich('detail.helpHere', { help: help.join(' ') })) : null,
      );
    }

    function findingCard(f: Finding, s: Segment, leg: string, plan: Plan, req: JourneyRequest): HTMLElement {
      const category = f.category === 'technical' || f.category === 'operational' ? t(`category.${f.category}`) : f.category;
      const cls = f.category === 'technical' ? t(f.derogable ? 'detail.waivable' : 'detail.notWaivable', { category }) : category;
      const acts = actions(f, s);
      const env = store.get().env;
      const help = ruleHelp(f);
      const els = f.elements?.length ? f.elements : s.elements ?? [];
      const more = h('details', { class: 'finding-more' },
        h('summary', {}, t('detail.more')),
        h('dl', { class: 'kv' },
          h('dt', {}, t('detail.infra')), h('dd', f.infra_value ? { translate: 'no' } : {}, f.infra_value ?? (f.result === 'unknown' && !needsCheck(f) ? t('detail.noRinf') : '–')),
          h('dt', {}, t('detail.train')), h('dd', f.train_value ? { translate: 'no' } : {}, f.train_value ?? (f.result === 'not_checked' ? t('detail.noValue') : '–')),
          h('dt', {}, t('detail.setBy')), h('dd', {}, setBy(f, req, leg)),
          h('dt', {}, t('detail.elements')), h('dd', {}, els.length ? h('ul', { class: 'els' }, ...els.map((iri) => h('li', {}, h('a', { href: describeUrl(iri, env), target: '_blank', rel: 'noopener', title: iri, translate: 'no' }, lastPart(iri)), h('span', { class: 'sr' }, ` ${t('detail.newTab')}`)))) : t('detail.notListed')),
          h('dt', {}, t('detail.dataset')), h('dd', f.dataset ? { translate: 'no' } : {}, f.dataset ?? t('detail.notListed')),
          // The rule IRIs do not resolve yet (w3id redirect, #81): name the rule, no link.
          h('dt', {}, t('detail.rule')), h('dd', { translate: 'no' }, ruleLabel(f), ' ', h('span', { class: 'mono' }, f.key)),
        ),
        help ? h('p', {}, ...rich('detail.howChecked', { help })) : null,
      );
      more.addEventListener('toggle', () => { if (more.open) routes.highlight(plan, s.from_km, s.to_km); });
      const show = h('button', { type: 'button', class: 'link' }, t('detail.show'));
      show.addEventListener('click', () => routes.highlight(plan, s.from_km, s.to_km));
      return h('article', { class: 'finding' },
        h('div', { class: 'plan-head' }, findingBadge(f), h('span', { class: 'muted small' }, h('span', { translate: 'no' }, ruleLabel(f)), ` · ${cls}`)),
        h('p', { class: 'msg', translate: 'no' }, f.message),
        acts.length ? h('ul', { class: 'acts', 'aria-label': t('detail.whatToDo') }, ...acts.map((a) => h('li', {}, a))) : null,
        h('div', { class: 'row' }, show),
        more,
      );
    }

    function dataPanel(plan: Plan, res: JourneyResponse, req: JourneyRequest): HTMLElement {
      const meta = lastMeta();
      const env = meta?.environments.find((e) => e.id === store.get().env);
      const segs = plan.legs.flatMap((l) => l.segments);
      const total = segs.reduce((a, s) => a + s.to_km - s.from_km, 0) || 1;
      const by = new Map<string, number>();
      for (const s of segs) by.set(s.network_level, (by.get(s.network_level) ?? 0) + s.to_km - s.from_km);
      const shares = [...by].sort((a, b) => b[1] - a[1]);
      const sol = segs.filter((s) => s.network_level === 'sol');
      const missing = new Map<string, { km: number; who: Set<string>; train: boolean }>();
      const checks = new Map<string, number>();
      for (const s of segs) for (const f of s.findings ?? []) {
        if (f.result !== 'unknown' && f.result !== 'not_checked') continue;
        if (needsCheck(f)) { checks.set(f.key, (checks.get(f.key) ?? 0) + s.to_km - s.from_km); continue; }
        const m = missing.get(f.key) ?? { km: 0, who: new Set(), train: f.result === 'not_checked' };
        m.km += s.to_km - s.from_km;
        if (s.infrastructure_manager) m.who.add(s.infrastructure_manager);
        missing.set(f.key, m);
      }
      const label = (key: string) => ruleLabel({ key, rule: '' } as Finding);
      return h('div', { class: 'data' },
        h('p', {}, ...rich('detail.computedFor', {
          day: ((d) => (d ? dayEl(d) : t('detail.today')))((res as JourneyResponse & { date?: string | null }).date ?? req.date),
          data: env?.data_version ? t('detail.dataVersion', { env: env.label, version: env.data_version }) : t('detail.data', { env: env?.label ?? store.get().env.toUpperCase() }),
        })),
        h('div', {}, h('b', {}, t('detail.networkUsed')),
          h('div', { class: 'share', 'aria-hidden': 'true' }, ...shares.map(([k, v]) => h('span', { class: `share-${k}`, style: `width:${(v / total) * 100}%` }))),
          h('ul', { class: 'plain' }, ...shares.map(([k, v]) => h('li', {}, t('detail.share', { name: NETWORK[k] ?? k, pct: Math.round((v / total) * 100), km: km(v) })))),
          sol.length ? h('p', { class: 'muted small' }, t('detail.solNote', { places: sol.map(place).join(', ') })) : null),
        h('table', { class: 'datasets' },
          h('caption', {}, t('detail.datasets')),
          h('thead', {}, h('tr', {}, h('th', { scope: 'col' }, t('detail.dataset')), h('th', { scope: 'col' }, t('detail.published')))),
          h('tbody', {}, ...(res.datasets ?? []).map((d) => h('tr', {}, h('td', { translate: 'no' }, d.label), h('td', {}, d.published ? dayEl(d.published) : t('detail.unknown')))))),
        h('div', {}, h('b', {}, t('detail.missing')),
          missing.size
            ? h('ul', { class: 'plain' }, ...[...missing].map(([k, m]) => h('li', {}, m.train ? t('detail.missingTrain', { rule: label(k), km: km(m.km) }) : t('detail.missingRinf', { rule: label(k), km: km(m.km), ims: [...m.who].join(', ') }))))
            : h('p', {}, t('detail.noMissing'))),
        checks.size ? h('div', {}, h('b', {}, t('detail.checks')),
          h('ul', { class: 'plain' }, ...[...checks].map(([k, n]) => h('li', {}, t('detail.checkKm', { rule: label(k), km: km(n) }))))) : null,
        h('p', { class: 'muted small' }, t('detail.disclaimer')),
      );
    }

    return done;
  },
};

/** ARIA tabs: arrow keys move between tabs, as the WAI-ARIA tabs pattern. */
function tablist(items: [string, HTMLElement][]): HTMLElement {
  const id = (i: number) => `detail-tab-${i}`;
  const tabs = items.map(([label], i) => h('button', { type: 'button', role: 'tab', id: id(i), 'aria-controls': `${id(i)}-panel`, 'aria-selected': String(i === 0), tabindex: i === 0 ? '0' : '-1' }, label));
  const panels = items.map(([, el], i) => h('div', { role: 'tabpanel', id: `${id(i)}-panel`, 'aria-labelledby': id(i), tabindex: '0', hidden: i !== 0 }, el));
  const pick = (i: number) => tabs.forEach((tab, j) => { tab.setAttribute('aria-selected', String(i === j)); tab.tabIndex = i === j ? 0 : -1; panels[j].hidden = i !== j; });
  tabs.forEach((tab, i) => {
    tab.addEventListener('click', () => pick(i));
    tab.addEventListener('keydown', (ev) => {
      const k = ev.key === 'ArrowRight' ? 1 : ev.key === 'ArrowLeft' ? -1 : 0;
      if (!k) return;
      const n = (i + k + tabs.length) % tabs.length;
      pick(n);
      tabs[n].focus();
    });
  });
  return h('div', { class: 'tabs' }, h('div', { role: 'tablist', 'aria-label': t('detail.tabs') }, ...tabs), ...panels);
}


