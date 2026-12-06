// The journey the Plan screen asked for, fetched once and shared by the Plans and Plan detail
// screens, so moving between them does not ask the planner again. While the planner cannot
// compute journeys (it answers 501), example plans from api/fixtures stand in.
import EXAMPLE from '../api/fixtures/journey-antwerpen-milano.json';
import STAGED from '../api/fixtures/journey-staged.json';
import { api, getEnv, PlannerError, type Diagnosis, type JourneyRequest, type JourneyResponse } from '../api/client';
import { knownPlaceName, rememberPlaceName } from '../api/places';

const IRI = /^(https?:|urn:)/i;
const lastPart = (iri: string) => decodeURIComponent(iri.replace(/[#/]+$/, '').split(/[#/:]/).pop() || iri);
/** A name for a place or an infrastructure manager the planner sent as an IRI: the label from a
 *  place search when there was one, else the IRI's last part. Names pass through. */
export const displayName = (x: string) => (IRI.test(x) ? knownPlaceName(x) ?? lastPart(x) : x);

/** The planner names places and infrastructure managers by IRI (docs/api.md), with their RINF
 *  names next to them (`from_place_label`, `infrastructure_manager_label`); the screens show the
 *  names. Done once per answer, so every screen and export agrees. */
function named(res: JourneyResponse): JourneyResponse {
  const segs = res.plans.flatMap((p) => p.legs.flatMap((l) => l.segments));
  // First every label, so a place the answer names once is named everywhere.
  for (const s of segs) {
    rememberPlaceName(s.from_place, s.from_place_label);
    rememberPlaceName(s.to_place, s.to_place_label);
    rememberPlaceName(s.infrastructure_manager, s.infrastructure_manager_label);
  }
  for (const s of segs) {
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

/** A request that may change trains on the way (ADR 0015). */
export const isStaged = (req: JourneyRequest) => req.trains.length > 1 || !!req.options?.allow_traction_change || !!req.options?.allow_transloading;

/** The example plans: with a staged plan first when the request may hand over, its legs run by
 *  the request's own trains ("main" and "alt" in the fixture). */
function exampleFor(req: JourneyRequest): JourneyResponse {
  if (!isStaged(req)) return EXAMPLE as JourneyResponse;
  const ids: Record<string, string> = { main: req.trains[0].id, alt: (req.trains[1] ?? req.trains[0]).id };
  const res = structuredClone(STAGED) as JourneyResponse;
  for (const p of res.plans) {
    for (const l of p.legs) l.train = ids[l.train] ?? l.train;
    for (const ho of p.handovers ?? []) {
      if (ho.from_train) ho.from_train = ids[ho.from_train] ?? ho.from_train;
      if (ho.to_train) ho.to_train = ids[ho.to_train] ?? ho.to_train;
    }
  }
  return res;
}

/** One request per journey, shared by every screen that asks for it. It has its own
 *  AbortController: a caller's signal only stops that caller waiting, and the request itself is
 *  cancelled when every caller still waiting has cancelled (#261 review). */
let cache: { key: string; p: Promise<Loaded>; ctrl: AbortController; waiting: number; done: boolean } | null = null;

const aborted = () => new DOMException('The request was cancelled.', 'AbortError');

/** `signal` cancels this caller's wait; a cancelled request is not kept, so the next call asks again. */
export function loadJourney(req: JourneyRequest, signal?: AbortSignal): Promise<Loaded> {
  if (signal?.aborted) return Promise.reject(aborted());
  const key = `${getEnv()} ${JSON.stringify(req)}`;
  if (cache?.key !== key) {
    const ctrl = new AbortController();
    const p = api.journeys(req, ctrl.signal).then(
      (res) => ({ res: named(res), example: false }),
      (e: unknown) => {
        if (e instanceof PlannerError && e.status === 501) return { res: exampleFor(req), example: true };
        throw e;
      },
    );
    const entry = { key, p, ctrl, waiting: 0, done: false };
    cache = entry;
    p.then(() => { entry.done = true; }, () => {
      entry.done = true;
      // A failure is not kept: "Try again" asks again.
      if (cache === entry) cache = null;
    });
  }
  const entry = cache!;
  entry.waiting += 1; // a caller without a signal waits to the end: the request is never cancelled under it
  if (!signal) return entry.p;
  return new Promise<Loaded>((resolve, reject) => {
    const onAbort = () => {
      reject(aborted());
      entry.waiting -= 1;
      if (entry.waiting === 0 && !entry.done) {
        if (cache === entry) cache = null;
        entry.ctrl.abort();
      }
    };
    signal.addEventListener('abort', onAbort, { once: true });
    entry.p.then(resolve, reject).finally(() => signal.removeEventListener('abort', onAbort));
  });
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
