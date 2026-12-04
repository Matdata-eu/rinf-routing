// Typed planner client. Types come from src/api/types.ts, generated from the planner's
// OpenAPI (`npm run gen:api`); never hand-write a type that the planner already defines.
import type { DatasetList, JourneyRequest, JourneyResponse, Meta } from './types';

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

async function call<T>(method: 'GET' | 'POST', path: string, body?: Record<string, unknown>, { withEnv = true } = {}): Promise<T> {
  // GET carries the environment as `?env=`; POST in the body, as the planner's models define.
  const url = method === 'GET' && currentEnv && withEnv ? `/api${path}${path.includes('?') ? '&' : '?'}env=${encodeURIComponent(currentEnv)}` : `/api${path}`;
  const payload = body && currentEnv && body.env === undefined ? { ...body, env: currentEnv } : body;
  let r: Response;
  try {
    r = await fetch(url, {
      method,
      headers: payload ? { 'Content-Type': 'application/json' } : undefined,
      body: payload ? JSON.stringify(payload) : undefined,
    });
  } catch {
    throw new PlannerError('The planner cannot be reached.', 0);
  }
  if (!r.ok) throw new PlannerError(`${method} /api${path}: ${r.status}`, r.status);
  return (await r.json()) as T;
}

let meta: Meta | null = null;
/** The last /api/meta answer: environments and rule metadata. Null until the shell has loaded it. */
export const lastMeta = () => meta;

export const api = {
  // /api/meta lists the environments, so it is the one call made without one.
  meta: () => call<Meta>('GET', '/meta', undefined, { withEnv: false }).then((m) => (meta = m)),
  /** The environment's datasets with the routing column (docs/api.md). */
  datasets: () => call<DatasetList>('GET', '/datasets'),
  journeys: (req: JourneyRequest) => call<JourneyResponse>('POST', '/journeys', req as unknown as Record<string, unknown>),
};
