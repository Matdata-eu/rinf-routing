// The print view of Plan detail (#144): one sheet for A4 that the browser prints or saves as PDF.
// It holds the map (a picture of it), a bar of the route by level, the findings by segment, the
// train, the date and the dataset versions. It is built from the plan and the request only (no
// driver data) and always uses the light colours, whatever the theme (style.css, .print-sheet).
import type { Finding, JourneyRequest, JourneyResponse, Plan, Segment } from '../api/types';
import { h } from './dom';
import { LEVEL_ORDER, LEVEL_TEXT, levelBadge } from './levels';
import { findingLevel, hm, km, NETWORK, placeOf } from './plan-text';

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

const worse = (a: Finding, b: Finding) => LEVEL_ORDER.indexOf(findingLevel(b)) - LEVEL_ORDER.indexOf(findingLevel(a));
const lastPart = (iri: string) => decodeURIComponent(iri.replace(/[#/]+$/, '').split(/[#/]/).pop() ?? iri);

export function printSheet(x: SheetInput): HTMLElement {
  const { plan, req } = x;
  const segs = plan.legs.flatMap((l) => l.segments.map((s) => ({ s, leg: l.train })));
  const total = segs.reduce((a, { s }) => a + s.to_km - s.from_km, 0) || 1;
  const withFindings = segs.filter(({ s }) => s.findings?.length);
  const clean = segs.filter(({ s }) => !s.findings?.length);
  const trains = [...new Set(plan.legs.map((l) => l.train))].map((id) => req.trains.find((t) => t.id === id) ?? req.trains[0]).filter((t) => !!t);

  const bar = h('div', { class: 'ps-bar', 'aria-hidden': 'true' },
    ...segs.map(({ s }) => h('span', { class: `lv-${s.level}`, style: `width:${((s.to_km - s.from_km) / total) * 100}%` }, (s.to_km - s.from_km) / total > 0.03 ? s.level : '')));

  return h('article', { class: 'print-sheet' },
    h('header', { class: 'ps-head' },
      h('div', {},
        h('div', { class: 'ps-kicker' }, 'RINF Routing · route compatibility plan'),
        h('h1', {}, x.title),
        h('p', {}, x.journey)),
      levelBadge(plan.level)),
    h('dl', { class: 'ps-facts' },
      h('dt', {}, 'Length'), h('dd', {}, `${km(plan.length_km)} km`),
      plan.est_minutes ? h('dt', {}, 'Running time') : null, plan.est_minutes ? h('dd', {}, `about ${hm(plan.est_minutes)}`) : null,
      h('dt', {}, 'Countries'), h('dd', {}, (plan.countries ?? []).join(' · ') || '–'),
      h('dt', {}, 'Handovers'), h('dd', {}, String(plan.handovers?.length ?? 0)),
      h('dt', {}, 'Date'), h('dd', {}, req.date || 'today'),
      h('dt', {}, 'Data'), h('dd', {}, x.data),
      h('dt', {}, 'Plan'), h('dd', {}, `${plan.rank} of ${x.res.plans.length}, search tier ${plan.tier}`)),
    h('p', { class: `ps-summary lv-${plan.level}` }, h('b', {}, `${plan.level}: ${LEVEL_TEXT[plan.level].short}. `), LEVEL_TEXT[plan.level].help),
    x.mapImage ? h('img', { class: 'ps-map', src: x.mapImage, alt: '' }) : h('p', { class: 'ps-muted' }, 'The map could not be pictured in this browser.'),
    h('section', {},
      h('h2', {}, 'Along the route'),
      bar,
      h('div', { class: 'ps-ends' }, h('span', {}, segs[0]?.s.from_place ?? ''), h('span', {}, segs.at(-1)?.s.to_place ?? ''))),
    h('section', {},
      h('h2', {}, trains.length > 1 ? 'Trains' : 'Train'),
      ...trains.map((t) => h('p', {}, h('b', {}, t.label), ': ',
        t.groups.map((g) => `${g.count ?? 1} × ${t.vehicles.find((v) => v.id === g.vehicle)?.label ?? g.vehicle}${g.kind ? ` (${g.kind})` : ''}`).join(', '), '.'))),
    h('section', {},
      h('h2', {}, `Findings by segment (${withFindings.reduce((a, { s }) => a + s.findings!.length, 0)})`),
      ...withFindings.map(({ s, leg }) => h('div', { class: 'ps-seg' },
        h('h3', {}, levelBadge(s.level, { short: true }), ' ', placeOf(s)),
        h('p', { class: 'ps-muted' }, [`km ${km(s.from_km)} to ${km(s.to_km)}`, s.country, s.infrastructure_manager, NETWORK[s.network_level]].filter(Boolean).join(' · ')),
        h('table', { class: 'ps-findings ps-rules' },
          h('thead', {}, h('tr', {}, h('th', {}, 'Level'), h('th', {}, 'Rule'), h('th', {}, 'Finding'), h('th', {}, 'Infrastructure'), h('th', {}, 'Train'))),
          h('tbody', {}, ...s.findings!.slice().sort(worse).map((f) => h('tr', {},
            h('td', {}, findingLevel(f)),
            h('td', {}, x.ruleLabel(f)),
            h('td', {}, f.message,
              x.actions(f, s).length ? h('div', { class: 'ps-muted' }, x.actions(f, s).join(' ')) : null,
              (f.elements ?? []).length ? h('div', { class: 'ps-muted' }, `Elements: ${f.elements!.map(lastPart).join(', ')}`) : null),
            h('td', {}, f.infra_value ?? (f.result === 'unknown' ? 'no value in RINF' : '–')),
            h('td', {}, f.train_value ?? (f.result === 'not_checked' ? 'no value' : '–'), f.set_by?.length ? h('div', { class: 'ps-muted' }, x.setBy(f, leg)) : null))))))),
      clean.length ? h('p', {}, `${clean.length} of ${segs.length} segments pass every rule: ${clean.map(({ s }) => placeOf(s)).join(', ')}.`) : null,
      withFindings.length ? null : h('p', {}, 'No findings: every rule passes on every segment.')),
    h('section', {},
      h('h2', {}, 'Datasets'),
      (x.res.datasets ?? []).length
        ? h('table', { class: 'ps-findings' },
          h('thead', {}, h('tr', {}, h('th', {}, 'Dataset'), h('th', {}, 'Published'))),
          h('tbody', {}, ...(x.res.datasets ?? []).map((d) => h('tr', {}, h('td', {}, d.label), h('td', {}, d.published ?? 'unknown')))))
        : h('p', {}, 'The planner listed no datasets.')),
    h('footer', { class: 'ps-foot' },
      h('p', {}, 'This plan supports, and does not replace, the route compatibility check of the railway undertaking (Directive (EU) 2016/797, art. 23).'),
      h('p', { class: 'ps-link' }, x.link)),
  );
}
