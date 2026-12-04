// Typed planner client. Types come from src/api/types.ts, generated from the planner's
// OpenAPI (`npm run gen:api`); never hand-write a type that the planner already defines.
import type { JourneyRequest, JourneyResponse, Meta } from './types';

export type * from './types';

async function call<T>(method: 'GET' | 'POST', path: string, body?: unknown): Promise<T> {
  const r = await fetch(`/api${path}`, {
    method,
    headers: body ? { 'Content-Type': 'application/json' } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  });
  if (!r.ok) throw new Error(`${method} /api${path}: ${r.status}`);
  return (await r.json()) as T;
}

export const api = {
  meta: () => call<Meta>('GET', '/meta'),
  journeys: (req: JourneyRequest) => call<JourneyResponse>('POST', '/journeys', req),
};
