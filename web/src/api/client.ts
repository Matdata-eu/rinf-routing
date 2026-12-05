// Typed planner client. Types come from src/api/types.ts, generated from the planner's
// OpenAPI (`npm run gen:api`); never hand-write a type that the planner already defines.
import type { CombinedTrain, CompareRequest, CompareResponse, CoverRequest, CoverResponse, DatasetList, Diagnosis, EratvInfo, EratvRequest, EratvType, EratvTypeItem, Facility, JourneyRequest, JourneyResponse, Meta, NetworkEdge, NetworkEdgeRequest, NetworkLevels, NetworkLevelsRequest, Place, Train } from './types';

export type * from './types';

/** The RINF environment every planner request is sent for (ADR 0011). Set by the shell. */
let currentEnv = '';
export function setEnv(env: string): void {
  currentEnv = env;
}
export function getEnv(): string {
  return currentEnv;
}

export class PlannerError extends Error {
  constructor(
    message: string,
    readonly status: number,
    /** Seconds the planner asks to wait before trying again (Retry-After on 429 and 503). */
    readonly retryAfter?: number,
    /** The planner's machine-readable reason next to `detail` (#411): busy, tripletrail, not_built, rate_limited. */
    readonly reason?: string,
  ) {
    super(message);
  }
}

/** True for a request the user cancelled (an AbortSignal fired): not an error to show. */
export const isAborted = (e: unknown) => e instanceof DOMException && e.name === 'AbortError';

/** Retry-After as seconds: a number, or an HTTP date. */
function retryAfterOf(r: Response): number | undefined {
  const v = r.headers.get('retry-after');
  if (!v) return undefined;
  const n = Number(v);
  if (Number.isFinite(n)) return Math.max(0, Math.round(n));
  const t = Date.parse(v);
  return Number.isFinite(t) ? Math.max(0, Math.round((t - Date.now()) / 1000)) : undefined;
}

async function call<T>(method: 'GET' | 'POST', path: string, body?: Record<string, unknown>, { withEnv = true, raw, signal }: { withEnv?: boolean; raw?: Blob; signal?: AbortSignal } = {}): Promise<T> {
  // GET carries the environment as `?env=`; POST in the body, as the planner's models define.
  const url = method === 'GET' && currentEnv && withEnv ? `/api${path}${path.includes('?') ? '&' : '?'}env=${encodeURIComponent(currentEnv)}` : `/api${path}`;
  const payload = body && withEnv && currentEnv && body.env === undefined ? { ...body, env: currentEnv } : body;
  let r: Response;
  try {
    r = await fetch(url, raw
      ? { method, headers: { 'Content-Type': 'application/xml' }, body: raw, signal }
      : { method, headers: payload ? { 'Content-Type': 'application/json' } : undefined, body: payload ? JSON.stringify(payload) : undefined, signal });
  } catch (e) {
    if (signal?.aborted) throw new DOMException('Cancelled', 'AbortError');
    throw new PlannerError('The planner cannot be reached.', 0); // i18n-ok: never shown, screens word it (ui/problem.ts)
  }
  if (!r.ok) {
    const reason = await r.json().then((b: { reason?: unknown }) => (typeof b?.reason === 'string' ? b.reason : undefined), () => undefined);
    throw new PlannerError(`${method} /api${path}: ${r.status}`, r.status, retryAfterOf(r), reason);
  }
  try {
    return (await r.json()) as T;
  } catch {
    if (signal?.aborted) throw new DOMException('Cancelled', 'AbortError');
    throw new PlannerError(`${method} /api${path}: unreadable answer`, 502);
  }
}

let meta: Meta | null = null;
/** The last /api/meta answer: environments and rule metadata. Null until the shell has loaded it. */
export const lastMeta = () => meta;
const metaWaiters: ((m: Meta) => void)[] = [];
/** Resolves once /api/meta has answered (at once when it has). */
export const whenMeta = (): Promise<Meta> => (meta ? Promise.resolve(meta) : new Promise((ok) => metaWaiters.push(ok)));

export const api = {
  // /api/meta lists the environments, so it is the one call made without one.
  meta: () => call<Meta>('GET', '/meta', undefined, { withEnv: false }).then((m) => { meta = m; metaWaiters.splice(0).forEach((ok) => ok(m)); return m; }),
  /** Operational points by name or code (GET /api/places), in the current environment. */
  places: (q: string, limit = 8) => call<Place[]>('GET', `/places?q=${encodeURIComponent(q)}&limit=${limit}`),
  /** The operational point on the routing network nearest a map position (GET /api/places/nearest). */
  nearest: (lon: number, lat: number) => call<Place>('GET', `/places/nearest?lon=${lon.toFixed(6)}&lat=${lat.toFixed(6)}`),
  /** Curated handover facilities of the environment (GET /api/facilities, ADR 0015). */
  facilities: (env: string) => call<Facility[]>('GET', `/facilities?env=${encodeURIComponent(env)}`, undefined, { withEnv: false }),
  /** The dates on which RINF elements start or end in an environment (#94; shape in ui/date-field.ts). */
  changeDates: (env: string) => call<unknown>('GET', `/datasets/${encodeURIComponent(env)}/change-dates`, undefined, { withEnv: false }),
  /** The environment's datasets with the routing column (docs/api.md). */
  datasets: () => call<DatasetList>('GET', '/datasets'),
  // ERATV, ported from RINF Atlas (docs/api.md, ERATV): not per environment.
  eratv: {
    info: () => call<EratvInfo>('GET', '/eratv', undefined, { withEnv: false }),
    types: (q = '') => call<EratvTypeItem[]>('GET', `/eratv/types?q=${encodeURIComponent(q)}&limit=20`, undefined, { withEnv: false }),
    type: (typeId: string) => call<EratvType>('GET', `/eratv/types/${encodeURIComponent(typeId)}`, undefined, { withEnv: false }),
    fetch: (typeId: string, refresh = false) => call<EratvRequest>('POST', `/eratv/types/${encodeURIComponent(typeId)}/fetch${refresh ? '?refresh=true' : ''}`, undefined, { withEnv: false }),
    upload: (file: File) => call<EratvRequest>('POST', `/eratv/upload?filename=${encodeURIComponent(file.name)}`, undefined, { withEnv: false, raw: file }),
    request: (id: string) => call<EratvRequest>('GET', `/eratv/requests/${encodeURIComponent(id)}`, undefined, { withEnv: false }),
  },
  /** One value per rule for the whole train, with the vehicles that set it (docs/api.md). */
  combine: (train: Train) => call<CombinedTrain>('POST', '/trains/combine', train as unknown as Record<string, unknown>, { withEnv: false }), // a Train has no env
  /** Which drivers can take which stretch of a plan, and the smallest cover (ADR 0016). The body
   *  holds personal data: sent only when the user asks, never stored. */
  cover: (req: CoverRequest) => call<CoverResponse>('POST', '/drivers/cover', req as unknown as Record<string, unknown>),
  journeys: (req: JourneyRequest, signal?: AbortSignal) => call<JourneyResponse>('POST', '/journeys', req as unknown as Record<string, unknown>, { signal }),
  /** Where and why the network is cut, when no plan reaches the accepted level (docs/api.md). */
  diagnose: (req: JourneyRequest) => call<Diagnosis>('POST', '/journeys/diagnose', req as unknown as Record<string, unknown>),
  /** Up to five trains on one journey, the rules whose result differs (#160). */
  compare: (req: CompareRequest, signal?: AbortSignal) => call<CompareResponse>('POST', '/journeys/compare', req as unknown as Record<string, unknown>, { signal }),
  /** The level a train reaches on every edge in a box (#158). */
  networkLevels: (req: NetworkLevelsRequest, signal?: AbortSignal) => call<NetworkLevels>('POST', '/network/levels', req as unknown as Record<string, unknown>, { signal }),
  /** One edge's findings for a train (#222). */
  networkEdge: (req: NetworkEdgeRequest) => call<NetworkEdge>('POST', '/network/edge', req as unknown as Record<string, unknown>),
};
