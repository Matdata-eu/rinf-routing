// The print view of Plan detail (#144): one sheet for A4 that the browser prints or saves as PDF.
// It holds the map (a picture of it), a bar of the route by level, the findings by segment, the
// train, the date and the dataset versions. It is built from the plan and the request only (no
// driver data) and always uses the light colours, whatever the theme (style.css, .print-sheet).
import type { Finding, JourneyRequest, JourneyResponse, Plan, Segment } from '../api/types';
import { h } from './dom';
import { LEVEL_ORDER, LEVEL_TEXT, levelBadge } from './levels';
import { findingLevel, hm, km, placeOf, segFacts, needsCheck } from './plan-text';
import { dayEl, num, t } from '../i18n';

export interface SheetInput {
  plan: Plan;
  res: JourneyResponse;
  req: JourneyRequest;
  /** The plan's title, e.g. "Via Brig and Domodossola" */
  title: string;
  /** The journey in words, e.g. "Antwerpen to Milano with Container train" */
  journey: string;
  /** "RINF UAT (data 2026-11-30)" */
  data: string;
  /** A PNG data URL of the map, or null when the map could not be pictured */
  mapImage: string | null;
  link: string;
  ruleLabel: (f: Finding) => string;
  setBy: (f: Finding, leg: string) => string;
  actions: (f: Finding, s: Segment) => string[];
}

const onlyChecks = (fs: Finding[]) => { const b = fs.filter((f) => findingLevel(f) === 'B'); return b.length > 0 && b.every(needsCheck); };
const worse = (a: Finding, b: Finding) => LEVEL_ORDER.indexOf(findingLevel(b)) - LEVEL_ORDER.indexOf(findingLevel(a));
const lastPart = (iri: string) => decodeURIComponent(iri.replace(/[#/]+$/, '').split(/[#/]/).pop() ?? iri);

export function printSheet(x: SheetInput): HTMLElement {
  const { plan, req } = x;
  const segs = plan.legs.flatMap((l) => l.segments.map((s) => ({ s, leg: l.train })));
  const total = segs.reduce((a, { s }) => a + s.to_km - s.from_km, 0) || 1;
  const withFindings = segs.filter(({ s }) => s.findings?.length);
  const clean = segs.filter(({ s }) => !s.findings?.length);
  const trains = [...new Set(plan.legs.map((l) => l.train))].map((id) => req.trains.find((x) => x.id === id) ?? req.trains[0]).filter((x) => !!x);

  const bar = h('div', { class: 'ps-bar', 'aria-hidden': 'true' },
    ...segs.map(({ s }) => h('span', { class: `lv-${s.level}`, style: `width:${((s.to_km - s.from_km) / total) * 100}%` }, (s.to_km - s.from_km) / total > 0.03 ? s.level : '')));

  return h('article', { class: 'print-sheet' },
    h('header', { class: 'ps-head' },
      h('div', {},
        h('div', { class: 'ps-kicker' }, t('print.kicker')),
        h('h1', { translate: 'no' }, x.title),
        h('p', { translate: 'no' }, x.journey)),
      levelBadge(plan.level)),
    h('dl', { class: 'ps-facts' },
      h('dt', {}, t('print.length')), h('dd', {}, t('print.km', { km: km(plan.length_km) })),
      plan.est_minutes ? h('dt', {}, t('print.time')) : null, plan.est_minutes ? h('dd', {}, t('print.about', { time: hm(plan.est_minutes) })) : null,
      h('dt', {}, t('print.countries')), h('dd', { translate: 'no' }, (plan.countries ?? []).join(' · ') || '–'),
      h('dt', {}, t('print.handovers')), h('dd', {}, num(plan.handovers?.length ?? 0)),
      h('dt', {}, t('print.date')), h('dd', {}, req.date ? dayEl(req.date) : t('print.today')),
      h('dt', {}, t('print.data')), h('dd', {}, x.data),
      h('dt', {}, t('print.plan')), h('dd', {}, t('print.rank', { n: plan.rank, total: x.res.plans.length, tier: plan.tier }))),
    h('p', { class: `ps-summary lv-${plan.level}` }, h('b', {}, `${t('print.summary', { level: plan.level, label: LEVEL_TEXT[plan.level].short })} `), LEVEL_TEXT[plan.level].help),
    x.mapImage ? h('img', { class: 'ps-map', src: x.mapImage, alt: '' }) : h('p', { class: 'ps-muted' }, t('print.noMap')),
    h('section', {},
      h('h2', {}, t('strip.title')),
      bar,
      h('div', { class: 'ps-ends', translate: 'no' }, h('span', {}, segs[0]?.s.from_place ?? ''), h('span', {}, segs.at(-1)?.s.to_place ?? ''))),
    h('section', {},
      h('h2', {}, t('print.trains', { n: trains.length })),
      ...trains.map((tr) => h('p', { translate: 'no' }, h('b', {}, tr.label), ': ',
        tr.groups.map((g) => {
          const vehicle = tr.vehicles.find((v) => v.id === g.vehicle)?.label ?? g.vehicle;
          return g.kind ? t('print.groupKind', { n: g.count ?? 1, vehicle, kind: g.kind }) : t('print.group', { n: g.count ?? 1, vehicle });
        }).join(', '), '.'))),
    h('section', {},
      h('h2', {}, t('print.findings', { n: withFindings.reduce((a, { s }) => a + s.findings!.length, 0) })),
      ...withFindings.map(({ s, leg }) => h('div', { class: 'ps-seg' },
        // A B segment whose only open findings ask for a specific check says so, as Plan detail does.
        h('h3', {}, levelBadge(s.level, { short: true, ...(s.level === 'B' && onlyChecks(s.findings!) ? { label: t('level.B.check') } : {}) }), ' ', placeOf(s)),
        h('p', { class: 'ps-muted' }, ...segFacts(s, t('print.span', { from: km(s.from_km), to: km(s.to_km) }))),
        h('table', { class: 'ps-findings ps-rules' },
          h('thead', {}, h('tr', {}, h('th', {}, t('print.level')), h('th', {}, t('print.rule')), h('th', {}, t('print.finding')), h('th', {}, t('detail.infra')), h('th', {}, t('detail.train')))),
          h('tbody', {}, ...s.findings!.slice().sort(worse).map((f) => h('tr', {},
            h('td', {}, findingLevel(f)),
            h('td', { translate: 'no' }, x.ruleLabel(f)),
            h('td', {}, h('span', { translate: 'no' }, f.message),
              x.actions(f, s).length ? h('div', { class: 'ps-muted' }, x.actions(f, s).join(' ')) : null,
              (f.elements ?? []).length ? h('div', { class: 'ps-muted' }, t('print.elements', { list: f.elements!.map(lastPart).join(', ') })) : null),
            h('td', {}, f.infra_value ?? (f.result === 'unknown' && !needsCheck(f) ? t('detail.noRinf') : '–')),
            h('td', {}, f.train_value ?? (f.result === 'not_checked' ? t('detail.noValue') : '–'), f.set_by?.length ? h('div', { class: 'ps-muted' }, x.setBy(f, leg)) : null))))))),
      clean.length ? h('p', {}, t('print.passing', { n: clean.length, total: segs.length, places: clean.map(({ s }) => placeOf(s)).join(', ') })) : null,
      withFindings.length ? null : h('p', {}, t('detail.noFindings'))),
    h('section', {},
      h('h2', {}, t('detail.datasets')),
      (x.res.datasets ?? []).length
        ? h('table', { class: 'ps-findings' },
          h('thead', {}, h('tr', {}, h('th', {}, t('detail.dataset')), h('th', {}, t('detail.published')))),
          h('tbody', {}, ...(x.res.datasets ?? []).map((d) => h('tr', {}, h('td', { translate: 'no' }, d.label), h('td', {}, d.published ? dayEl(d.published) : t('detail.unknown'))))))
        : h('p', {}, t('print.noDatasets'))),
    h('footer', { class: 'ps-foot' },
      h('p', {}, t('detail.disclaimer')),
      h('p', { class: 'ps-link', translate: 'no' }, x.link)),
  );
}
