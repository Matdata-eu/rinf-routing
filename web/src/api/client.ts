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
  ) {
    super(message);
  }
}

async function call<T>(method: 'GET' | 'POST', path: string, body?: Record<string, unknown>, { withEnv = true, raw }: { withEnv?: boolean; raw?: Blob } = {}): Promise<T> {
  // GET carries the environment as `?env=`; POST in the body, as the planner's models define.
  const url = method === 'GET' && currentEnv && withEnv ? `/api${path}${path.includes('?') ? '&' : '?'}env=${encodeURIComponent(currentEnv)}` : `/api${path}`;
  const payload = body && withEnv && currentEnv && body.env === undefined ? { ...body, env: currentEnv } : body;
  let r: Response;
  try {
    r = await fetch(url, raw
      ? { method, headers: { 'Content-Type': 'application/xml' }, body: raw }
      : { method, headers: payload ? { 'Content-Type': 'application/json' } : undefined, body: payload ? JSON.stringify(payload) : undefined });
  } catch {
    throw new PlannerError('The planner cannot be reached.', 0);
  }
  if (!r.ok) throw new PlannerError(`${method} /api${path}: ${r.status}`, r.status);
  return (await r.json()) as T;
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
  journeys: (req: JourneyRequest) => call<JourneyResponse>('POST', '/journeys', req as unknown as Record<string, unknown>),
  /** Where and why the network is cut, when no plan reaches the accepted level (docs/api.md). */
  diagnose: (req: JourneyRequest) => call<Diagnosis>('POST', '/journeys/diagnose', req as unknown as Record<string, unknown>),
  /** Up to five trains on one journey, the rules whose result differs (#160). */
  compare: (req: CompareRequest) => call<CompareResponse>('POST', '/journeys/compare', req as unknown as Record<string, unknown>),
  /** The level a train reaches on every edge in a box (#158). */
  networkLevels: (req: NetworkLevelsRequest) => call<NetworkLevels>('POST', '/network/levels', req as unknown as Record<string, unknown>),
  /** One edge's findings for a train (#222). */
  networkEdge: (req: NetworkEdgeRequest) => call<NetworkEdge>('POST', '/network/edge', req as unknown as Record<string, unknown>),
};
