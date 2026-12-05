// Why no route reaches the levels the user accepts (#157), from POST /api/journeys/diagnose:
// either the networks of the two places don't touch, or rules leave out every way. One card per
// cut with its sentence and places; the places are marked on the map. The diagnosis has no
// geometry of the reached area or of the cut tracks yet, so the map marks the cut places only.
import { addMarker } from '../map/no-map';
import type * as maplibregl from 'maplibre-gl';
import { boundsOf } from '../map/lib';
import { lastMeta, type Cut, type Diagnosis, type Level, type Place } from '../api/client';
import { h } from './dom';
import { LEVELS, levelBadge } from './levels';
import { uniq } from './plan-text';
import { dayEl, list, rich, t } from '../i18n';

/** The level a cut sets on its own (as a finding, ADR 0004). */
export function cutLevel(c: Cut): Level {
  if (c.result === 'fail') return c.category === 'operational' ? 'C' : c.derogable ? 'D' : 'E';
  return 'B';
}

const MITIGATIONS = ['other_route', 'special_permission', 'traction_change', 'transloading', 'exceptional_transport', 'replan_train', 'complete_data', 'specific_check'] as const;
const helpFor = (m: string) => ((MITIGATIONS as readonly string[]).includes(m) ? t(`mitigation.${m as (typeof MITIGATIONS)[number]}`) : '');

const ruleLabel = (c: Cut) => lastMeta()?.rules.find((r) => r.key === c.key || r.iri === c.rule)?.label ?? c.key;
const names = (ps: Place[]) => {
  const l = uniq(ps.map((p) => p.label));
  return l.length ? list(l) : '';
};

/** "These networks don't touch" or one card per rule, worst first as the planner sends them. */
export function diagnosisBox(d: Diagnosis, opts: { onShow: (c: Cut) => void; legs: number }): HTMLElement {
  const leg = opts.legs > 1 && d.leg != null ? ` ${t('diag.leg', { a: d.leg + 1, b: d.leg + 2 })}` : '';
  if (d.kind === 'connected') {
    return h('div', { class: 'note diag', role: 'status' }, t('diag.connected'));
  }
  if (d.kind === 'not-connected') {
    const ds = d.datasets ?? [];
    return h('section', { class: 'diag', 'aria-labelledby': 'diag-title' },
      h('h3', { id: 'diag-title' }, t('diag.notConnected')),
      h('p', {}, d.message, leg),
      ds.length ? h('div', {}, h('b', {}, ds.length > 1 ? t('diag.datasetsTwo') : t('diag.datasetsOne')),
        h('ul', { class: 'plain' }, ...ds.map((x) => h('li', {}, h('span', { translate: 'no' }, x.label), x.published ? h('span', { class: 'muted' }, ' · ', ...rich('diag.published', { date: dayEl(x.published) })) : null)))) : null,
      h('p', { class: 'muted small' }, t('diag.noTrain')),
    );
  }
  const cuts = d.cuts ?? [];
  // The user's own via or avoid places leave no route (#155): say so first, then any rule cuts.
  const kind = d.kind;
  const own = kind === 'cut-by-avoid' ? t('diag.byAvoid') : kind === 'cut-by-via' ? t('diag.byVia') : null;
  return h('section', { class: 'diag', 'aria-labelledby': 'diag-title' },
    h('h3', { id: 'diag-title' }, own ?? t('diag.cuts', { n: cuts.length })),
    own
      ? h('p', {}, d.message, leg, ' ', kind === 'cut-by-avoid' ? t('diag.avoidFewer') : t('diag.otherVia'))
      : h('p', { class: 'muted small' }, `${t('diag.noWay')}${leg}`),
    ...cuts.map((c) => {
      const show = h('button', { type: 'button', class: 'link' }, t('diag.show'));
      show.addEventListener('click', () => opts.onShow(c));
      const help = (lastMeta()?.rules.find((r) => r.key === c.key)?.mitigation ?? []).map(helpFor).filter(Boolean);
      return h('article', { class: 'finding cut' },
        h('div', { class: 'plan-head' }, levelBadge(cutLevel(c), { short: true }), h('b', { translate: 'no' }, ruleLabel(c)),
          h('span', { class: 'muted small' }, t('diag.leftOut', { n: c.edges }))),
        h('p', { class: 'msg', translate: 'no' }, c.places.length ? t('diag.at', { message: c.message.replace(/\.$/, ''), places: names(c.places) }) : `${c.message.replace(/\.$/, '')}.`),
        help.length ? h('ul', { class: 'acts', 'aria-label': t('diag.whatToDo') }, ...help.map((x) => h('li', {}, x))) : null,
        c.places.length ? h('div', { class: 'row' }, show) : null,
      );
    }),
  );
}

/** Marks every cut place on the map in its cut's level colour, with the place's name. */
export function showCuts(map: maplibregl.Map, d: Diagnosis) {
  const markers: { remove(): void }[] = [];
  for (const c of d.cuts ?? []) {
    const lv = cutLevel(c);
    for (const p of c.places) {
      if (p.lon == null || p.lat == null) continue;
      const el = h('div', { class: `cut-marker lv-${lv}`, 'aria-hidden': 'true', title: t('diag.ruleAt', { rule: ruleLabel(c), place: p.label }) }, h('span', { class: 'cut-dot', style: `--cut:${LEVELS[lv].colour};--cut-edge:${LEVELS[lv].edge}` }), h('span', { class: 'cut-name' }, p.label));
      const ll: [number, number] = [p.lon, p.lat];
      markers.push(addMarker(map, (ml) => new ml.Marker({ element: el, anchor: 'left', offset: [-8, 0] }).setLngLat(ll)));
    }
  }
  const fit = (ps: Place[]) => {
    const pts = ps.filter((p) => p.lon != null && p.lat != null).map((p) => [p.lon!, p.lat!] as [number, number]);
    if (!pts.length) return;
    const b = boundsOf(pts);
    map.fitBounds(b, { padding: matchMedia('(min-width: 721px)').matches ? { top: 80, right: 200, bottom: 80, left: 380 } : 60, maxZoom: 10, duration: 0 });
  };
  fit((d.cuts ?? []).flatMap((c) => c.places).concat(d.frontier ?? []));
  return {
    show: (c: Cut) => fit(c.places),
    remove: () => markers.forEach((m) => m.remove()),
  };
}
