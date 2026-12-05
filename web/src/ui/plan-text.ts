// Words and numbers about a plan, shared by the Plans and Plan detail screens.
import type { Finding, Level, Plan, Segment } from '../api/types';

export const NETWORK: Record<string, string> = { micro: 'micro topology', sol: 'sections of line', border: 'border links', connector: 'connectors' };

export const hm = (min: number) => `${Math.floor(min / 60)} h ${String(Math.round(min % 60)).padStart(2, '0')}`;
export const uniq = <T>(xs: T[]) => [...new Set(xs)];
export const km = (n: number) => Math.round(n).toLocaleString('en');

/** Share of the plan's length on each network level, e.g. "micro topology 81 % · sections of line 19 %". */
export function networkShare(p: Plan): string {
  const by = new Map<string, number>();
  for (const s of p.legs.flatMap((l) => l.segments)) by.set(s.network_level, (by.get(s.network_level) ?? 0) + (s.to_km - s.from_km));
  const total = [...by.values()].reduce((a, b) => a + b, 0) || 1;
  return [...by].sort((a, b) => b[1] - a[1]).map(([k, v]) => `${NETWORK[k] ?? k} ${Math.round((v / total) * 100)} %`).join(' · ');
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
    const t = via.length ? `Via ${via.join(' and ')}` : `Plan ${p.rank}`;
    return [p.id, p.is_shortest ? `${t} (shortest route)` : t];
  }));
}

/** The level one finding sets on its own (ADR 0004). */
export function findingLevel(f: Finding): Level {
  if (f.result === 'fail') return f.category === 'operational' ? 'C' : f.derogable ? 'D' : 'E';
  if (f.result === 'unknown' || f.result === 'not_checked') return 'B';
  return 'A';
}

/** "Brig – Domodossola", or "Segment 5" when the planner names no places. */
export const placeOf = (s: Segment) => (s.from_place && s.to_place ? `${s.from_place} – ${s.to_place}` : `Segment ${s.index + 1}`);
