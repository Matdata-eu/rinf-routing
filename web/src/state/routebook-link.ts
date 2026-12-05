// "Open in Routebook" (rinf-routebook#55): a plan as a link to RINF Routebook, which then shows the
// driver's view of that same route. Routebook names operational points by UOPID (`?from=`, `?to=`,
// `?via=`, in order) and routes leg by leg through the via points, so the link carries the plan's
// points where its route could otherwise go another way. Only the route and the environment
// travel: never the train or drivers (ADR 0007).
import type { Plan } from '../api/types';

/** Via points at most: Routebook routes one leg per point, and an address stays readable. */
export const MAX_VIA = 25;

const norm = (u: string | null | undefined) => (u ?? '').trim();

/**
 * The points a plan's route passes where it could otherwise differ: where one segment ends and the
 * next begins (a change of line, infrastructure manager or level), and the handover places between
 * legs. Only points RINF gives a UOPID for; in order, each once, without the two ends. More than
 * MAX_VIA are thinned evenly, keeping the first and the last.
 */
export function viaPoints(plan: Plan, from: string, to: string): string[] {
  const out: string[] = [];
  const add = (u: string | null | undefined) => {
    const x = norm(u);
    if (x && x !== from && x !== to && !out.includes(x)) out.push(x);
  };
  plan.legs.forEach((leg, i) => {
    const segs = leg.segments;
    segs.forEach((s, n) => { if (n < segs.length - 1) add(s.to_place_uopid); });
    if (i < plan.legs.length - 1) add(segs.at(-1)?.to_place_uopid ?? leg.place_uopids?.at(-1));
  });
  if (out.length <= MAX_VIA) return out;
  const step = (out.length - 1) / (MAX_VIA - 1);
  return Array.from({ length: MAX_VIA }, (_, k) => out[Math.round(k * step)]);
}

/** The plan's first and last operational point with a UOPID; null when RINF gives none. */
export function planEnds(plan: Plan): { from: string; to: string } | null {
  const first = plan.legs[0], last = plan.legs.at(-1);
  const from = norm(first?.segments[0]?.from_place_uopid ?? first?.place_uopids?.find((u) => !!u));
  const to = norm(last?.segments.at(-1)?.to_place_uopid ?? last?.place_uopids?.slice().reverse().find((u) => !!u));
  return from && to && from !== to ? { from, to } : null;
}

/** Routebook's link for a plan on an environment; null without a base URL or without both ends. */
export function routebookLink(base: string | null | undefined, env: string, plan: Plan): string | null {
  if (!base || !/^https?:\/\//i.test(base)) return null;
  const ends = planEnds(plan);
  if (!ends) return null;
  const q = new URLSearchParams({ env, from: ends.from, to: ends.to });
  const via = viaPoints(plan, ends.from, ends.to);
  if (via.length) q.set('via', via.join(','));
  const url = new URL(base);
  url.hash = '';
  url.search = q.toString().replace(/%2C/g, ',');
  return url.toString();
}
