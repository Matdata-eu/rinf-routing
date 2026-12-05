// Drivers kept in this browser (#196, ADR 0016). Personal data (ADR 0007): stored in
// localStorage only, never in a link, and sent to the planner only for one cover analysis.
// The shape mirrors Driver of ADR 0016 (PR 206); switch to the generated types once it is on main.

export interface VehicleCompetence { vehicle?: string | null; eratv?: string | null; series?: string | null; valid_until?: string | null }
export interface RouteKnowledge {
  kind: 'section' | 'line' | 'between';
  section?: string | null;
  line_id?: string | null;
  country?: string | null;
  from_op?: string | null;
  to_op?: string | null;
  valid_until?: string | null;
}
export interface SystemCompetence { system: string; valid_until?: string | null }
export type LanguageLevel = 'A1' | 'A2' | 'B1' | 'B2' | 'C1' | 'C2' | 'native';
export interface LanguageSkill { lang: string; level: LanguageLevel }
export interface Driver {
  id: string;
  code: string;
  name?: string | null;
  category?: 'A' | 'B';
  pool?: string | null;
  vehicles?: VehicleCompetence[];
  routes?: RouteKnowledge[];
  systems?: SystemCompetence[];
  languages?: LanguageSkill[];
}
/** Labels the browser keeps beside a driver for IRIs it shows (sections, places, systems); never sent. */
export interface SavedDriver extends Driver { labels?: Record<string, string> }

const KEY = 'rr.drivers';
export const LEVELS: LanguageLevel[] = ['A1', 'A2', 'B1', 'B2', 'C1', 'C2', 'native'];

export function savedDrivers(): SavedDriver[] {
  try {
    const raw = localStorage.getItem(KEY);
    const list = raw ? (JSON.parse(raw) as unknown) : [];
    return Array.isArray(list) ? list.map(cleanDriver).filter((d): d is SavedDriver => !!d) : [];
  } catch {
    return [];
  }
}

/** False when the browser refused to store them (full or blocked). */
export function saveDrivers(list: SavedDriver[]): boolean {
  try {
    localStorage.setItem(KEY, JSON.stringify(list));
    return true;
  } catch {
    return false;
  }
}

export const newDriverId = () => `d-${Date.now().toString(36)}${Math.random().toString(36).slice(2, 6)}`;

const str = (x: unknown, max = 300) => (typeof x === 'string' && x.trim() ? x.trim().slice(0, max) : null);
const day = (x: unknown) => (typeof x === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(x) ? x : null);
const opt = <T extends object>(o: T) => Object.fromEntries(Object.entries(o).filter(([, v]) => v !== null && v !== undefined)) as T;
const arr = (x: unknown) => (Array.isArray(x) ? x.slice(0, 500) : []);

/** A driver read from storage or a file, with only the fields of the shape; null when it has no code. */
export function cleanDriver(x: unknown): SavedDriver | null {
  if (!x || typeof x !== 'object') return null;
  const d = x as Record<string, unknown>;
  const code = str(d.code, 100);
  if (!code) return null;
  const vehicles = arr(d.vehicles).map((v: Record<string, unknown>) => opt({ vehicle: str(v?.vehicle), eratv: str(v?.eratv, 40), series: str(v?.series, 100), valid_until: day(v?.valid_until) }))
    .filter((v) => v.vehicle || v.eratv || v.series);
  const routes = arr(d.routes).map((r: Record<string, unknown>): RouteKnowledge | null => {
    const until = day(r?.valid_until);
    if (r?.kind === 'section' && str(r.section)) return opt<RouteKnowledge>({ kind: 'section', section: str(r.section), valid_until: until });
    if (r?.kind === 'line' && str(r.line_id, 40)) return opt<RouteKnowledge>({ kind: 'line', line_id: str(r.line_id, 40), country: str(r.country, 2)?.toUpperCase() ?? null, valid_until: until });
    if (r?.kind === 'between' && str(r.from_op) && str(r.to_op)) return opt<RouteKnowledge>({ kind: 'between', from_op: str(r.from_op), to_op: str(r.to_op), valid_until: until });
    return null;
  }).filter((r): r is RouteKnowledge => !!r);
  const systems = arr(d.systems).map((s: Record<string, unknown>): SystemCompetence | null => (str(s?.system) ? opt<SystemCompetence>({ system: str(s.system)!, valid_until: day(s.valid_until) }) : null)).filter((s): s is SystemCompetence => !!s);
  const languages = arr(d.languages).map((l: Record<string, unknown>) => {
    const lang = str(l?.lang, 3)?.toLowerCase();
    const level = LEVELS.includes(l?.level as LanguageLevel) ? (l.level as LanguageLevel) : null;
    return lang && /^[a-z]{2}$/.test(lang) && level ? { lang, level } : null;
  }).filter((l): l is LanguageSkill => !!l);
  const labels = d.labels && typeof d.labels === 'object' ? Object.fromEntries(Object.entries(d.labels as Record<string, unknown>).filter(([, v]) => typeof v === 'string').slice(0, 2000)) as Record<string, string> : undefined;
  return opt({
    id: str(d.id, 100) ?? newDriverId(), code, name: str(d.name, 200), category: d.category === 'A' ? 'A' as const : 'B' as const, pool: str(d.pool, 100),
    vehicles, routes, systems, languages, labels: labels && Object.keys(labels).length ? labels : undefined,
  });
}

/** The driver as the planner reads it (ADR 0016): no labels; the name only when asked. */
export function forPlanner(d: SavedDriver, { withName = false } = {}): Driver {
  const { labels: _labels, name, ...rest } = d;
  void _labels;
  return withName && name ? { ...rest, name } : rest;
}

/** JSON export: a list of drivers in the ADR 0016 shape, with names, without the browser's labels. */
export const driversJson = (list: SavedDriver[]) => `${JSON.stringify(list.map((d) => forPlanner(d, { withName: true })), null, 2)}\n`;

/** Drivers from a JSON file: a list, or `{drivers: [...]}`. Throws when it holds none. */
export function parseDrivers(text: string): SavedDriver[] {
  const data = JSON.parse(text) as unknown;
  const list = Array.isArray(data) ? data : (data as { drivers?: unknown })?.drivers;
  const out = (Array.isArray(list) ? list : []).map(cleanDriver).filter((d): d is SavedDriver => !!d);
  if (!out.length) throw new Error('the file holds no drivers (each needs a code)');
  return out;
}
