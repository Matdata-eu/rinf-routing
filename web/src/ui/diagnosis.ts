// Why no route reaches the levels the user accepts (#157), from POST /api/journeys/diagnose:
// either the networks of the two places don't touch, or rules leave out every way. One card per
// cut with its sentence and places; the places are marked on the map. The diagnosis has no
// geometry of the reached area or of the cut tracks yet, so the map marks the cut places only.
import * as maplibregl from 'maplibre-gl';
import { lastMeta, type Cut, type Diagnosis, type Level, type Place } from '../api/client';
import { h } from './dom';
import { LEVELS, levelBadge } from './levels';
import { uniq } from './plan-text';

/** The level a cut sets on its own (as a finding, ADR 0004). */
export function cutLevel(c: Cut): Level {
  if (c.result === 'fail') return c.category === 'operational' ? 'C' : c.derogable ? 'D' : 'E';
  return 'B';
}

const HELP: Record<string, string> = {
  other_route: 'Try other via points, or avoid this place.',
  traction_change: 'Change the locomotive here.',
  transloading: 'Transload to another train here.',
  exceptional_transport: 'Ask the infrastructure manager for an exceptional transport, and accept level D.',
  replan_train: 'Plan the train differently: shorter, slower or with another stop.',
  complete_data: 'Complete the missing values, or accept level B.',
};

const ruleLabel = (c: Cut) => lastMeta()?.rules.find((r) => r.key === c.key || r.iri === c.rule)?.label ?? c.key;
const names = (ps: Place[]) => {
  const l = uniq(ps.map((p) => p.label));
  return l.length > 1 ? `${l.slice(0, -1).join(', ')} and ${l.at(-1)}` : l[0] ?? '';
};

/** "These networks don't touch" or one card per rule, worst first as the planner sends them. */
export function diagnosisBox(d: Diagnosis, opts: { onShow: (c: Cut) => void; legs: number }): HTMLElement {
  const leg = opts.legs > 1 && d.leg != null ? ` Between stop ${d.leg + 1} and stop ${d.leg + 2} of the journey.` : '';
  if (d.kind === 'connected') {
    return h('div', { class: 'note diag', role: 'status' }, 'A route reaches the levels you accept. Ask again to see it.');
  }
  if (d.kind === 'not-connected') {
    const ds = d.datasets ?? [];
    return h('section', { class: 'diag', 'aria-labelledby': 'diag-title' },
      h('h3', { id: 'diag-title' }, 'These networks don’t touch'),
      h('p', {}, d.message, leg),
      ds.length ? h('div', {}, h('b', {}, ds.length > 1 ? 'Datasets of the two places' : 'Dataset of both places'),
        h('ul', { class: 'plain' }, ...ds.map((x) => h('li', {}, x.label, x.published ? h('span', { class: 'muted' }, ` · published ${x.published}`) : null)))) : null,
      h('p', { class: 'muted small' }, 'No train can make this journey on the published network. Try other places, or another date when a line opens.'),
    );
  }
  const cuts = d.cuts ?? [];
  // The user's own via or avoid places leave no route (#155): say so first, then any rule cuts.
  const kind = d.kind as string;
  const own = kind === 'cut-by-avoid' ? 'The places you avoid leave no route' : kind === 'cut-by-via' ? 'A via point leaves no route' : null;
  return h('section', { class: 'diag', 'aria-labelledby': 'diag-title' },
    h('h3', { id: 'diag-title' }, own ?? (cuts.length === 1 ? 'One rule cuts the network' : `${cuts.length} rules cut the network`)),
    own
      ? h('p', {}, d.message, leg, ' ', kind === 'cut-by-avoid' ? 'Avoid fewer places, or other ones.' : 'Try another via point, or none.')
      : h('p', { class: 'muted small' }, `The tracks join these places, but no way through passes the rules at the levels you accept.${leg}`),
    ...cuts.map((c) => {
      const show = h('button', { type: 'button', class: 'link' }, 'Show on the map');
      show.addEventListener('click', () => opts.onShow(c));
      const help = (lastMeta()?.rules.find((r) => r.key === c.key)?.mitigation ?? []).map((m) => HELP[m]).filter(Boolean);
      return h('article', { class: 'finding cut' },
        h('div', { class: 'plan-head' }, levelBadge(cutLevel(c), { short: true }), h('b', {}, ruleLabel(c)),
          h('span', { class: 'muted small' }, `${c.edges} track${c.edges === 1 ? '' : 's'} left out`)),
        h('p', { class: 'msg' }, c.message.replace(/\.$/, ''), c.places.length ? ` at ${names(c.places)}.` : '.'),
        help.length ? h('ul', { class: 'acts', 'aria-label': 'What you can do' }, ...help.map((x) => h('li', {}, x))) : null,
        c.places.length ? h('div', { class: 'row' }, show) : null,
      );
    }),
  );
}

/** Marks every cut place on the map in its cut's level colour, with the place's name. */
export function showCuts(map: maplibregl.Map, d: Diagnosis) {
  const markers: maplibregl.Marker[] = [];
  for (const c of d.cuts ?? []) {
    const lv = cutLevel(c);
    for (const p of c.places) {
      if (p.lon == null || p.lat == null) continue;
      const el = h('div', { class: `cut-marker lv-${lv}`, 'aria-hidden': 'true', title: `${ruleLabel(c)} at ${p.label}` }, h('span', { class: 'cut-dot', style: `--cut:${LEVELS[lv].colour};--cut-edge:${LEVELS[lv].edge}` }), h('span', { class: 'cut-name' }, p.label));
      markers.push(new maplibregl.Marker({ element: el, anchor: 'left', offset: [-8, 0] }).setLngLat([p.lon, p.lat]).addTo(map));
    }
  }
  const fit = (ps: Place[]) => {
    const pts = ps.filter((p) => p.lon != null && p.lat != null).map((p) => [p.lon!, p.lat!] as [number, number]);
    if (!pts.length) return;
    const b = pts.reduce((bb, x) => bb.extend(x), new maplibregl.LngLatBounds(pts[0], pts[0]));
    map.fitBounds(b, { padding: matchMedia('(min-width: 721px)').matches ? { top: 80, right: 200, bottom: 80, left: 380 } : 60, maxZoom: 10, duration: 0 });
  };
  fit((d.cuts ?? []).flatMap((c) => c.places).concat(d.frontier ?? []));
  return {
    show: (c: Cut) => fit(c.places),
    remove: () => markers.forEach((m) => m.remove()),
  };
}
