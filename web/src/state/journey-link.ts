// A journey in the link (docs/urls.md, "The journey"): the request the user asked, with the
// whole train compressed (state/train-link.ts). Never drivers (ADR 0007).
import type { JourneyOptions, JourneyRequest, Train } from '../api/types';
import { joinItems, parsePlace, placeItem, splitItems } from './link-codec';
import { linkTrainCached } from './train-link';
import { JOURNEY_KEYS, type LinkState } from './url';

export type JourneyLink = Pick<LinkState, (typeof JOURNEY_KEYS)[number]>;

export const SHARED_TRAIN = 'shared-train';
const LEVEL_OPTION: [string, keyof JourneyOptions][] = [['B', 'accept_missing_data'], ['C', 'accept_operational'], ['D', 'accept_exceptional_transport']];
const DEFAULT_ACC = 'B,C';

/** The handover options in the link's `hnd` form (#214); empty for the defaults. */
export function handoverItem(o: JourneyOptions): string {
  const parts = [o.allow_traction_change ? 'tc' : '', o.allow_transloading ? 'tl' : '', o.handover_at_stations === false ? 'ns' : '',
    o.max_handovers !== undefined && o.max_handovers !== 2 ? `m${o.max_handovers}` : ''].filter(Boolean);
  return parts.join(',');
}
export function parseHandover(s: string): Pick<JourneyOptions, 'allow_traction_change' | 'allow_transloading' | 'handover_at_stations' | 'max_handovers'> {
  const parts = s.split(',');
  const m = parts.map((p) => /^m([0-4])$/.exec(p)).find(Boolean);
  return { allow_traction_change: parts.includes('tc'), allow_transloading: parts.includes('tl'), handover_at_stations: !parts.includes('ns'), max_handovers: m ? Number(m[1]) : 2 };
}

export const hasJourney = (s: LinkState) => !!(s.from && s.to);

/** `train` is the encoded train (encodeTrain), or empty when it does not fit in a link. */
export function journeyToLink(req: JourneyRequest, train: string): JourneyLink {
  const o = req.options ?? {};
  const acc = LEVEL_OPTION.filter(([, k]) => o[k]).map(([l]) => l).join(',') || '-';
  return {
    from: placeItem(req.origin),
    to: placeItem(req.destination),
    via: joinItems((req.via ?? []).map(placeItem)),
    avoid: joinItems((req.avoid ?? []).map(placeItem)),
    date: req.date ?? '',
    acc: acc === DEFAULT_ACC ? '' : acc,
    trn: req.trains[0]?.label ?? '',
    train,
    alt: joinItems(req.trains.slice(1).map((t) => t.label)),
    hnd: handoverItem(o),
  };
}

/** The train the link carries, once the shell has read it; null when there is none or it is unreadable. */
export const sharedTrain = (s: Pick<LinkState, 'trn' | 'train'>): Train | null => (s.train ? linkTrainCached(s.train, s.trn) ?? null : null);

/** The request a link describes, with `train` standing for the link's train and `alternatives`
 *  for the trains its `alt` names that this browser has; null when incomplete. */
export function linkToJourney(s: LinkState, train: Train | null, alternatives: Train[] = []): JourneyRequest | null {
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
    trains: [train, ...alternatives],
    options: { ...Object.fromEntries(LEVEL_OPTION.map(([l, k]) => [k, acc.split(',').includes(l)])), ...(s.hnd ? parseHandover(s.hnd) : {}) },
  };
}

export const sameJourney = (a: JourneyLink, b: LinkState) => JOURNEY_KEYS.every((k) => a[k] === b[k]);
