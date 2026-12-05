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
import { findingLevel, hm, km, NETWORK, placeOf, titles, uniq } from '../ui/plan-text';
import { routeStrip } from '../ui/route-strip';
import { driverCoverPanel } from '../ui/driver-cover';
import { dayText } from '../ui/date-field';
import { printSheet } from '../ui/print-sheet';
import { download, exportName, planCsv, planGeoJson } from '../state/plan-export';
import type { ScreenDef } from './index';
import { helpLink } from './help';
import { currentRequest, currentTitle } from './plan';

export { findingLevel };

const worse = (a: Level, b: Level) => LEVEL_ORDER.indexOf(b) - LEVEL_ORDER.indexOf(a);
const place = placeOf;
const span = (s: Segment) => `km ${km(s.from_km)} to ${km(s.to_km)}, ${km(s.to_km - s.from_km)} km`;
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
  const t = fromMeta || import.meta.env.VITE_DESCRIBE_URL;
  return safe(t ? t.replaceAll('{iri}', encodeURIComponent(iri)).replaceAll('{env}', encodeURIComponent(env)) : iri);
}

function setBy(f: Finding, req: JourneyRequest, leg: string): string {
  const train = req.trains.find((t) => t.id === leg) ?? req.trains[0];
  if (!f.set_by?.length) return 'The whole train';
  return f.set_by.map((id) => train?.vehicles.find((v) => v.id === id)?.label ?? id).join(', ');
}

function actions(f: Finding, s: Segment): string[] {
  const im = s.infrastructure_manager ?? 'the infrastructure manager';
  // A value is missing: completing it is what helps, not the rule's remedies for a failure.
  if (f.result === 'not_checked') return ['Add the missing value to the train.'];
  if (f.result === 'unknown') return [`Ask ${im} to publish the value in RINF.`];
  const text: Record<string, string> = {
    other_route: 'Find a route that avoids this segment.',
    traction_change: 'Change the locomotive before this segment.',
    transloading: 'Transload to another train.',
    exceptional_transport: `Ask ${im} for an exceptional transport.`,
    replan_train: 'Plan the train differently: shorter, slower or with another stop.',
    complete_data: `Ask ${im} to publish the value in RINF.`,
  };
  return (f.mitigation ?? []).map((m) => text[m]).filter(Boolean);
}

const SUMMARY: Record<Level, (n: string) => [string, string]> = {
  A: () => ['Every rule passes on the whole route.', ''],
  B: (n) => ['Nothing fails', `, but ${n} km lack a value for at least one rule. Check those values before you rely on the plan.`],
  C: (n) => ['The train fits the track everywhere', `, but an operational rule fails on ${n} km. Plan the train differently, or pick a plan without failures.`],
  D: (n) => ['A technical rule fails', ` on ${n} km that the infrastructure manager may waive. Ask for an exceptional transport, or pick another plan.`],
  E: (n) => ['A technical rule fails', ` on ${n} km that cannot be waived. This plan needs another route or another train.`],
};

export const detailScreen: ScreenDef = {
  id: 'detail',
  label: 'Plan detail',
  navAs: 'plans',
  render(panel, { store, map }) {
    const routes = showPlans(map);
    const legend = h('details', { class: 'map-legend', role: 'region', 'aria-label': 'Outcome levels', open: !matchMedia('(max-width: 720px)').matches }, h('summary', { class: 'lbl' }, 'Outcome levels'), levelLegend(), h('p', { class: 'small' }, helpLink('levels', store, 'What the levels mean')));
    map.getContainer().append(legend);
    const back = h('a', { href: '#screen=plans', class: 'back' }, '← All plans');
    back.addEventListener('click', (ev) => { ev.preventDefault(); store.set({ screen: 'plans', plan: '' }); });
    const heading = h('h2', { id: 'screen-title', tabindex: '-1' }, 'Plan detail');
    const body = h('div', { class: 'detail', 'aria-live': 'polite' });
    panel.replaceChildren(back, heading, body);
    let alive = true;
    let strip: HTMLElement | null = null;
    let sheet: HTMLElement | null = null;
    let makeSheet: ((img: string | null) => HTMLElement) | null = null;
    // Ctrl+P works too: the sheet is then built at once, without waiting for a picture of the map.
    const beforePrint = () => { if (!sheet && makeSheet) { sheet = makeSheet(lastImage); document.body.append(sheet); } };
    const afterPrint = () => { sheet?.remove(); sheet = null; };
    let lastImage: string | null = null;
    addEventListener('beforeprint', beforePrint);
    addEventListener('afterprint', afterPrint);
    const done = () => {
      alive = false; routes.remove(); legend.remove(); strip?.remove(); map.getContainer().classList.remove('has-strip');
      afterPrint(); removeEventListener('beforeprint', beforePrint); removeEventListener('afterprint', afterPrint);
    };

    /** A picture of the map once it has drawn the whole plan (WebGL keeps no buffer, so it is taken
     *  in the render event). Null when the map does not draw within a few seconds. */
    function mapPicture(): Promise<string | null> {
      return new Promise((ok) => {
        const give = (v: string | null) => { clearTimeout(t); ok(v); };
        const t = setTimeout(() => give(null), 4000);
        const snap = () => {
          map.once('render', () => { try { give(map.getCanvas().toDataURL('image/png')); } catch { give(null); } });
          map.triggerRepaint();
        };
        if (map.loaded() && map.areTilesLoaded()) snap(); else map.once('idle', snap);
      });
    }

    const req = currentRequest(store.get());
    const toPlan = h('a', { href: '#screen=plan' }, 'Plan screen');
    toPlan.addEventListener('click', (ev) => { ev.preventDefault(); store.set({ screen: 'plan', plan: '' }); });
    if (!req) {
      body.replaceChildren(h('p', {}, 'This link has no journey, or names a train this browser does not have. Ask for the journey on the ', toPlan, '.'));
      return done;
    }

    const load = () => {
    body.replaceChildren(h('p', { class: 'loading', role: 'status' }, 'Loading the plan…'));
    loadJourney(req).then(({ res, example }) => {
      if (!alive) return;
      const plan = res.plans.find((p) => p.id === store.get().plan);
      if (!plan) {
        body.replaceChildren(h('p', {}, 'This plan is not among the plans found for this journey. ', back.cloneNode(true) as HTMLElement));
        body.querySelector('a')?.addEventListener('click', (ev) => { ev.preventDefault(); store.set({ screen: 'plans', plan: '' }); });
        return;
      }
      back.textContent = `← All ${res.plans.length} plans`;
      heading.textContent = titles(res.plans).get(plan.id)!;
      routes.set([plan], plan.id).then(() => routes.fit([plan]));
      renderPlan(plan, res, example, req);
    }, (e: unknown) => {
      if (!alive) return;
      const p = problemOf(e, { doing: 'load this plan', status: { 404: 'One of the places is not on the RINF network.', 422: 'The planner did not accept this journey.' } });
      const toPlans = h('a', { href: '#screen=plans' }, 'all plans');
      toPlans.addEventListener('click', (ev) => { ev.preventDefault(); store.set({ screen: 'plans', plan: '' }); });
      if (p) body.replaceChildren(problemBox(p, load, [' Go back to ', toPlans, '.']));
    });
    };
    load();

    function renderPlan(plan: Plan, res: JourneyResponse, example: boolean, req: JourneyRequest) {
      const segs = plan.legs.flatMap((l) => l.segments.map((s) => ({ s, leg: l.train })));
      const ims = uniq(segs.map(({ s }) => s.infrastructure_manager).filter((x): x is string => !!x));
      const worstKm = segs.filter(({ s }) => s.level === plan.level).reduce((a, { s }) => a + s.to_km - s.from_km, 0);
      const [lead, rest] = SUMMARY[plan.level](km(worstKm));
      const withFindings = segs.filter(({ s }) => s.findings?.length).sort((a, b) => worse(a.s.level, b.s.level) || a.s.from_km - b.s.from_km);
      const nFindings = withFindings.reduce((a, { s }) => a + s.findings!.length, 0);
      const clean = segs.filter(({ s }) => !s.findings?.length);

      const head = h('div', { class: 'detail-head' },
        h('div', { class: 'plan-head' }, levelBadge(plan.level), h('span', { class: 'muted small' }, `plan ${plan.rank} of ${res.plans.length} · search tier ${plan.tier}`)),
        h('div', { class: 'facts' },
          h('span', {}, h('b', {}, km(plan.length_km)), ' km'),
          plan.est_minutes ? h('span', {}, 'about ', h('b', {}, hm(plan.est_minutes))) : null,
          h('span', {}, plan.handovers?.length ? `${plan.handovers.length} handover${plan.handovers.length > 1 ? 's' : ''}` : 'no handover'),
          h('span', { class: 'muted' }, (plan.countries ?? []).join(' · '))),
        ims.length ? h('div', { class: 'muted small' }, `Infrastructure managers: ${ims.join(', ')}`) : null,
        h('div', { class: `summary lv-${plan.level}` }, h('b', {}, lead), rest),
        h('div', { class: 'journey' }, h('span', {}, currentTitle())),
        example ? h('div', { class: 'note', role: 'status' }, h('b', {}, 'Example plan. '), 'The planner cannot compute journeys yet, so this comes from example data and is not your journey.') : null,
      );

      // Findings, worst segment first. Opening a finding marks its segment on the map.
      const findings = h('div', { class: 'findings' },
        ...withFindings.map(({ s, leg }) => h('section', { class: 'seg-group', 'aria-label': place(s) },
          h('h3', {}, levelBadge(s.level, { short: true }), ' ', place(s)),
          h('div', { class: 'muted small' }, [span(s), s.country, s.infrastructure_manager, NETWORK[s.network_level]].filter(Boolean).join(' · ')),
          ...s.findings!.slice().sort((a, b) => worse(findingLevel(a), findingLevel(b))).map((f) => findingCard(f, s, leg, plan, req)),
        )),
        clean.length ? h('details', { class: 'pass' }, h('summary', {}, levelBadge('A', { short: true }), ` ${clean.length} of ${segs.length} segments pass every rule`),
          h('ul', {}, ...clean.map(({ s }) => h('li', {}, `${place(s)} · ${span(s)}`)))) : null,
        nFindings ? null : h('p', {}, 'No findings: every rule passes on every segment.'),
      );

      // Take the plan out: print or PDF, CSV for a spreadsheet, GeoJSON for a GIS (#144).
      const title = heading.textContent ?? `Plan ${plan.rank}`;
      const env = lastMeta()?.environments.find((e) => e.id === store.get().env);
      makeSheet = (img) => printSheet({
        plan, res, req, title, journey: currentTitle(), mapImage: img, link: location.href,
        data: `RINF ${env?.label ?? store.get().env.toUpperCase()}${env?.data_version ? ` (data ${env.data_version})` : ''}`,
        ruleLabel, setBy: (f, leg) => setBy(f, req, leg), actions,
      });
      const printBtn = h('button', { type: 'button', class: 'btn small' }, 'Print or save as PDF');
      printBtn.addEventListener('click', async () => {
        printBtn.disabled = true;
        routes.highlight(null, 0, 0, { zoom: false });
        routes.fit([plan]);
        lastImage = await mapPicture();
        printBtn.disabled = false;
        if (!alive) return;
        afterPrint();
        sheet = makeSheet!(lastImage);
        document.body.append(sheet);
        print();
      });
      const csvBtn = h('button', { type: 'button', class: 'btn small' }, 'Download CSV');
      csvBtn.addEventListener('click', () => download(exportName(plan, title, 'csv'), planCsv(plan, req, lastMeta()?.rules ?? []), 'text/csv;charset=utf-8'));
      const geoBtn = h('button', { type: 'button', class: 'btn small' }, 'Download GeoJSON');
      geoBtn.addEventListener('click', () => download(exportName(plan, title, 'geojson'), `${JSON.stringify(planGeoJson(plan, req, title), null, 1)}\n`, 'application/geo+json'));
      head.append(h('div', { class: 'row exports', role: 'group', 'aria-label': 'Take this plan out' }, printBtn, csvBtn, geoBtn));

      const data = dataPanel(plan, res, req);
      const drivers = driverCoverPanel(plan, req, { onDriversScreen: () => store.set({ screen: 'drivers' }) });
      const tabs = tablist([[`Findings (${nFindings})`, findings], ['Data and coverage', data], ['Drivers', drivers]]);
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
      const changes = [starts.length ? `${uniq(starts).join(', ')} from here` : '', ends.length ? `${uniq(ends).join(', ')} no longer` : ''].filter(Boolean);
      const help = uniq(fs.flatMap((f) => actions(f, s)));
      return h('div', {},
        h('div', { class: 'plan-head' }, levelBadge(s.level, { short: true }), h('b', {}, place(s)),
          h('span', { class: 'muted small' }, [span(s), s.country, s.infrastructure_manager, NETWORK[s.network_level]].filter(Boolean).join(' · '))),
        prev && changes.length ? h('p', { class: 'small' }, h('b', {}, 'Changes here: '), changes.join('; '), '.') : null,
        fs.length
          ? h('ul', { class: 'strip-findings' }, ...fs.map((f) => h('li', {}, levelBadge(findingLevel(f), { short: true }), ' ', h('b', {}, ruleLabel(f)), ': ', f.message,
            f.set_by?.length ? h('span', { class: 'muted' }, ` (${setBy(f, req, leg)})`) : null)))
          : h('p', { class: 'small' }, 'Every rule passes here.'),
        help.length ? h('div', { class: 'small' }, h('b', {}, 'What would help here: '), help.join(' ')) : null,
      );
    }

    function findingCard(f: Finding, s: Segment, leg: string, plan: Plan, req: JourneyRequest): HTMLElement {
      const lv = findingLevel(f);
      const cls = `${f.category}${f.category === 'technical' ? (f.derogable ? ', can be waived' : ', cannot be waived') : ''}`;
      const acts = actions(f, s);
      const env = store.get().env;
      const help = ruleHelp(f);
      const els = f.elements?.length ? f.elements : s.elements ?? [];
      const more = h('details', { class: 'finding-more' },
        h('summary', {}, 'Values, elements and how this is checked'),
        h('dl', { class: 'kv' },
          h('dt', {}, 'Infrastructure'), h('dd', {}, f.infra_value ?? (f.result === 'unknown' ? 'no value in RINF' : '–')),
          h('dt', {}, 'Train'), h('dd', {}, f.train_value ?? (f.result === 'not_checked' ? 'no value' : '–')),
          h('dt', {}, 'Set by'), h('dd', {}, setBy(f, req, leg)),
          h('dt', {}, 'Elements'), h('dd', {}, els.length ? h('ul', { class: 'els' }, ...els.map((iri) => h('li', {}, h('a', { href: describeUrl(iri, env), target: '_blank', rel: 'noopener', title: iri }, lastPart(iri)), h('span', { class: 'sr' }, ' (RINF Describe, opens in a new tab)')))) : 'not listed'),
          h('dt', {}, 'Dataset'), h('dd', {}, f.dataset ?? 'not listed'),
          // The rule IRIs do not resolve yet (w3id redirect, #81): name the rule, no link.
          h('dt', {}, 'Rule'), h('dd', {}, ruleLabel(f), ' ', h('span', { class: 'mono' }, f.key)),
        ),
        help ? h('p', {}, h('b', {}, 'How is this checked? '), help) : null,
      );
      more.addEventListener('toggle', () => { if (more.open) routes.highlight(plan, s.from_km, s.to_km); });
      const show = h('button', { type: 'button', class: 'link' }, 'Show on the map');
      show.addEventListener('click', () => routes.highlight(plan, s.from_km, s.to_km));
      return h('article', { class: 'finding' },
        h('div', { class: 'plan-head' }, levelBadge(lv, { short: true }), h('span', { class: 'muted small' }, `${ruleLabel(f)} · ${cls}`)),
        h('p', { class: 'msg' }, f.message),
        acts.length ? h('ul', { class: 'acts', 'aria-label': 'What you can do' }, ...acts.map((a) => h('li', {}, a))) : null,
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
      for (const s of segs) for (const f of s.findings ?? []) {
        if (f.result !== 'unknown' && f.result !== 'not_checked') continue;
        const m = missing.get(f.key) ?? { km: 0, who: new Set(), train: f.result === 'not_checked' };
        m.km += s.to_km - s.from_km;
        if (s.infrastructure_manager) m.who.add(s.infrastructure_manager);
        missing.set(f.key, m);
      }
      const label = (key: string) => ruleLabel({ key, rule: '' } as Finding);
      return h('div', { class: 'data' },
        h('p', {}, h('b', {}, 'Computed for '), ((d) => (d ? dayText(d) : 'today'))((res as JourneyResponse & { date?: string | null }).date ?? req.date), ` on RINF ${env?.label ?? store.get().env.toUpperCase()}`, env?.data_version ? ` (data ${env.data_version})` : '', '.'),
        h('div', {}, h('b', {}, 'Network used'),
          h('div', { class: 'share', 'aria-hidden': 'true' }, ...shares.map(([k, v]) => h('span', { class: `share-${k}`, style: `width:${(v / total) * 100}%` }))),
          h('ul', { class: 'plain' }, ...shares.map(([k, v]) => h('li', {}, `${NETWORK[k] ?? k}: ${Math.round((v / total) * 100)} %, ${km(v)} km`))),
          sol.length ? h('p', { class: 'muted small' }, `On sections of line the best running track counts, as RINF publishes no tracks there: ${sol.map(place).join(', ')}.`) : null),
        h('table', { class: 'datasets' },
          h('caption', {}, 'Datasets'),
          h('thead', {}, h('tr', {}, h('th', { scope: 'col' }, 'Dataset'), h('th', { scope: 'col' }, 'Published'))),
          h('tbody', {}, ...(res.datasets ?? []).map((d) => h('tr', {}, h('td', {}, d.label), h('td', {}, d.published ?? 'unknown'))))),
        h('div', {}, h('b', {}, 'Missing data on this route'),
          missing.size
            ? h('ul', { class: 'plain' }, ...[...missing].map(([k, m]) => h('li', {}, `${label(k)}: ${km(m.km)} km not checked, ${m.train ? 'the train has no value' : `no value in RINF (${[...m.who].join(', ')})`}.`)))
            : h('p', {}, 'None: every rule had values on both sides.')),
        h('p', { class: 'muted small' }, 'This plan supports, and does not replace, the route compatibility check of the railway undertaking (Directive (EU) 2016/797, art. 23).'),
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
  const pick = (i: number) => tabs.forEach((t, j) => { t.setAttribute('aria-selected', String(i === j)); t.tabIndex = i === j ? 0 : -1; panels[j].hidden = i !== j; });
  tabs.forEach((t, i) => {
    t.addEventListener('click', () => pick(i));
    t.addEventListener('keydown', (ev) => {
      const k = ev.key === 'ArrowRight' ? 1 : ev.key === 'ArrowLeft' ? -1 : 0;
      if (!k) return;
      const n = (i + k + tabs.length) % tabs.length;
      pick(n);
      tabs[n].focus();
    });
  });
  return h('div', { class: 'tabs' }, h('div', { role: 'tablist', 'aria-label': 'Plan detail' }, ...tabs), ...panels);
}


