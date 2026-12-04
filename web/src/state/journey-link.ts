// A journey in the link (docs/urls.md, "Journey"): the request the user asked, and the train as
// its combined values, as RINF Atlas shares a train. Never drivers (ADR 0007), never the
// composition: export the train as a file to share its vehicles. The recipient plans with one
// shared vehicle that carries the combined values.
import type { CombinedValue, JourneyOptions, JourneyRequest, Train } from '../api/types';
import { joinItems, parsePlace, parseValues, placeItem, splitItems, valuesText, type Value } from './link-codec';
import { JOURNEY_KEYS, type LinkState } from './url';

export type JourneyLink = Pick<LinkState, (typeof JOURNEY_KEYS)[number]>;

const NO_COMMON = 'urn:rinf-routing:no-common-value';
export const SHARED_TRAIN = 'shared-train';
const SHARED_VEHICLE = 'shared-vehicle';
const LEVEL_OPTION: [string, keyof JourneyOptions][] = [['B', 'accept_missing_data'], ['C', 'accept_operational'], ['D', 'accept_exceptional_transport']];
const DEFAULT_ACC = 'B,C';

export const hasJourney = (s: LinkState) => !!(s.from && s.to);

/** The values that travel in the link: what the check uses, without values naming vehicles. */
function linkValues(train: Train, combined: CombinedValue[]): Record<string, Value> {
  const ids = new Set(train.vehicles.map((v) => v.id));
  const out: Record<string, Value> = {};
  for (const c of combined) {
    const v = c.value;
    if (v === null || v === undefined) continue;
    const list = Array.isArray(v) ? (v as (string | number)[]) : [v];
    if (list.some((x) => typeof x === 'string' && (ids.has(x) || x === NO_COMMON))) continue;
    out[c.key] = v as Value;
  }
  return out;
}

export function journeyToLink(req: JourneyRequest, combined: CombinedValue[] | null): JourneyLink {
  const train = req.trains[0];
  const o = req.options ?? {};
  const acc = LEVEL_OPTION.filter(([, k]) => o[k]).map(([l]) => l).join(',') || '-';
  // Without combined values the link still names the train; the recipient picks one of theirs.
  const values = train && combined ? linkValues(train, combined) : null;
  return {
    from: placeItem(req.origin),
    to: placeItem(req.destination),
    via: joinItems((req.via ?? []).map(placeItem)),
    avoid: joinItems((req.avoid ?? []).map(placeItem)),
    date: req.date ?? '',
    acc: acc === DEFAULT_ACC ? '' : acc,
    trn: train?.label ?? '',
    veh: values ? valuesText(values) : '',
  };
}

/** The train a link carries: one shared vehicle with the combined values. */
export function sharedTrain(s: Pick<LinkState, 'trn' | 'veh'>): Train | null {
  if (!s.veh) return null;
  const label = s.trn || 'Shared train';
  return {
    id: SHARED_TRAIN,
    label,
    vehicles: [{ id: SHARED_VEHICLE, label, values: parseValues(s.veh) as Record<string, string | number | boolean | string[] | number[]> }],
    groups: [{ vehicle: SHARED_VEHICLE, count: 1, kind: 'traction', roles: ['leading_cab', 'pantograph_raised'] }],
  };
}

/** The request a link describes, with `train` standing for the link's train; null when incomplete. */
export function linkToJourney(s: LinkState, train: Train | null): JourneyRequest | null {
  const origin = parsePlace(s.from);
  const destination = parsePlace(s.to);
  if (!origin || !destination || !train) return null;
  const list = (v: string) => splitItems(v).map(parsePlace).filter((p) => !!p);
  const via = list(s.via);
  const avoid = list(s.avoid);
  const acc = s.acc || DEFAULT_ACC;
  return {
    ...(s.env === 'prod' || s.env === 'uat' ? { env: s.env } : {}),
    origin, destination,
    ...(via.length ? { via } : {}),
    ...(avoid.length ? { avoid } : {}),
    ...(/^\d{4}-\d{2}-\d{2}$/.test(s.date) ? { date: s.date } : {}),
    trains: [train],
    options: Object.fromEntries(LEVEL_OPTION.map(([l, k]) => [k, acc.split(',').includes(l)])),
  };
}

export const sameJourney = (a: JourneyLink, b: LinkState) => JOURNEY_KEYS.every((k) => a[k] === b[k]);
