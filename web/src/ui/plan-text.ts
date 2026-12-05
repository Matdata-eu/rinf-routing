// Words and numbers about a plan, shared by the Plans and Plan detail screens.
import type { Finding, Level, Plan, Segment } from '../api/types';
import { km, list, rich, t } from '../i18n';
import { h } from './dom';

/** The network levels' names, read when shown. */
export const NETWORK: Record<string, string> = {
  get micro() { return t('net.micro'); },
  get sol() { return t('net.sol'); },
  get border() { return t('net.border'); },
  get connector() { return t('net.connector'); },
};

export const hm = (min: number) => t('plan.hm', { h: Math.floor(min / 60), m: String(Math.round(min % 60)).padStart(2, '0') });
export const uniq = <T>(xs: T[]) => [...new Set(xs)];
export { km };

/** Share of the plan's length on each network level, e.g. "micro topology 81 % · sections of line 19 %". */
export function networkShare(p: Plan): string {
  const by = new Map<string, number>();
  for (const s of p.legs.flatMap((l) => l.segments)) by.set(s.network_level, (by.get(s.network_level) ?? 0) + (s.to_km - s.from_km));
  const total = [...by.values()].reduce((a, b) => a + b, 0) || 1;
  return [...by].sort((a, b) => b[1] - a[1]).map(([k, v]) => t('net.share', { name: NETWORK[k] ?? k, pct: Math.round((v / total) * 100) })).join(' · ');
}

/** A title from the places that set this plan apart: the rarest among all plans, in route order. */
export function titles(plans: Plan[]): Map<string, string> {
  const placesOf = (p: Plan) => uniq(p.legs.flatMap((l) => l.segments).slice(1).map((s) => s.from_place).filter((x): x is string => !!x));
  const freq = new Map<string, number>();
  for (const p of plans) for (const x of placesOf(p)) freq.set(x, (freq.get(x) ?? 0) + 1);
  return new Map(plans.map((p) => {
    const own = placesOf(p);
    const keep = new Set([...own].sort((a, b) => freq.get(a)! - freq.get(b)!).slice(0, 2));
    const via = own.filter((x) => keep.has(x));
    const title = via.length ? t('plan.titleVia', { places: list(via) }) : t('plan.titleRank', { n: p.rank });
    return [p.id, p.is_shortest ? t('plan.titleShortest', { title }) : title];
  }));
}

/** A finding that is B because the track asks for a specific check, not for missing data
 *  (mitigation specific_check, rinf-atlas#162, PR 322). */
export const needsCheck = (f: Finding) => f.result === 'unknown' && !!f.mitigation?.includes('specific_check');

/** The level one finding sets on its own (ADR 0004). */
export function findingLevel(f: Finding): Level {
  if (f.result === 'fail') return f.category === 'operational' ? 'C' : f.derogable ? 'D' : 'E';
  if (f.result === 'unknown' || f.result === 'not_checked') return 'B';
  return 'A';
}

/** A segment's facts in a line: what the code says (span, network) and what the data says
 *  (country, infrastructure manager), the data kept out of translation. */
export function segFacts(s: Segment, span: string): (Node | string)[] {
  const parts: (Node | string)[] = [span];
  for (const d of [s.country, s.infrastructure_manager]) if (d) parts.push(h('span', { translate: 'no' }, d));
  const net = NETWORK[s.network_level];
  if (net) parts.push(net);
  return parts.flatMap((p, i) => (i ? [' · ', p] : [p]));
}

/** "Brig – Domodossola", or "Segment 5" when the planner names no places. */
export const placeOf = (s: Segment) => (s.from_place && s.to_place ? t('plan.between', { from: s.from_place, to: s.to_place }) : t('plan.segment', { n: s.index + 1 }));

/** The train of a one-train plan that the planner only checked along the main train's routes,
 *  without a search of its own (`trains_not_searched`, #260); null for every other plan. */
export function checkedOnlyTrain(p: Plan, notSearched: string[] | undefined): string | null {
  if (!notSearched?.length || p.legs.length !== 1 || p.handovers?.length) return null;
  const id = p.legs[0].train;
  return notSearched.includes(id) ? id : null;
}

/** The note on a plan whose train was only checked along the main train's routes. */
export function checkedOnlyNote(p: Plan, notSearched: string[] | undefined, trains: { id: string; label: string }[]): HTMLElement | null {
  const id = checkedOnlyTrain(p, notSearched);
  if (!id) return null;
  const name = h('b', { translate: 'no' }, trains.find((x) => x.id === id)?.label ?? id);
  return h('div', { class: 'not-searched small' }, ...rich('plans.checkedOnly', { train: name }));
}
