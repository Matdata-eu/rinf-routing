// The journey the Plan screen asked for, fetched once and shared by the Plans and Plan detail
// screens, so moving between them does not ask the planner again. While the planner cannot
// compute journeys (it answers 501), example plans from api/fixtures stand in.
import EXAMPLE from '../api/fixtures/journey-antwerpen-milano.json';
import { api, getEnv, PlannerError, type Diagnosis, type JourneyRequest, type JourneyResponse } from '../api/client';
import { knownPlaceName } from '../api/places';

const IRI = /^(https?:|urn:)/i;
const lastPart = (iri: string) => decodeURIComponent(iri.replace(/[#/]+$/, '').split(/[#/:]/).pop() || iri);
/** A name for a place or an infrastructure manager the planner sent as an IRI: the label from a
 *  place search when there was one, else the IRI's last part. Names pass through. */
export const displayName = (x: string) => (IRI.test(x) ? knownPlaceName(x) ?? lastPart(x) : x);

/** The planner names places and infrastructure managers by IRI (docs/api.md); the screens show
 *  names. Done once per answer, so every screen and export agrees. */
function named(res: JourneyResponse): JourneyResponse {
  for (const p of res.plans) for (const l of p.legs) for (const s of l.segments) {
    if (s.from_place) s.from_place = displayName(s.from_place);
    if (s.to_place) s.to_place = displayName(s.to_place);
    if (s.infrastructure_manager) s.infrastructure_manager = displayName(s.infrastructure_manager);
  }
  return res;
}

export interface Loaded {
  res: JourneyResponse;
  /** True when these are the example plans, not the user's journey. */
  example: boolean;
}

let cache: { key: string; p: Promise<Loaded> } | null = null;

export function loadJourney(req: JourneyRequest): Promise<Loaded> {
  const key = `${getEnv()} ${JSON.stringify(req)}`;
  if (cache?.key === key) return cache.p;
  const p = api.journeys(req).then(
    (res) => ({ res: named(res), example: false }),
    (e: unknown) => {
      if (e instanceof PlannerError && e.status === 501) return { res: EXAMPLE as JourneyResponse, example: true };
      throw e;
    },
  );
  cache = { key, p };
  // A failure is not kept: "Try again" asks again.
  p.catch(() => { if (cache?.p === p) cache = null; });
  return p;
}

let diagCache: { key: string; p: Promise<Diagnosis> } | null = null;

/** Why no plan reaches the accepted level, once per journey (POST /api/journeys/diagnose). */
export function loadDiagnosis(req: JourneyRequest): Promise<Diagnosis> {
  const key = `${getEnv()} ${JSON.stringify(req)}`;
  if (diagCache?.key === key) return diagCache.p;
  const p = api.diagnose(req);
  diagCache = { key, p };
  p.catch(() => { if (diagCache?.p === p) diagCache = null; });
  return p;
}
