// The train in a link (docs/urls.md, "The train"): the whole Train as the planner takes it
// (vehicles, groups with count, kind and roles, train-level values), so the planner combines it
// as it would the original. Compact JSON, deflated, base64url, after a version byte. It sits in
// the fragment, so it never reaches a server or its logs. Ids are left out: vehicles are named by
// their position. Architect's decision on #32, 2026-12-04.
import { migrateTrain } from './migrate';
import type { Train } from '../api/types';
import { cleanTrain } from './transfer';
import { t } from '../i18n';

export const TRAIN_LINK_VERSION = 1;
/** Longer than this, eratv ids are dropped; still longer, the link names the train only. */
export const MAX_TRAIN_CHARS = 6000;

type Packed = {
  v: { l: string; e?: string; x?: Record<string, unknown> }[];
  g: { v: number; n?: number; k?: string; r?: string[] }[];
  x?: Record<string, unknown>;
};

function pack(t: Train, eratv: boolean): Packed {
  const index = new Map(t.vehicles.map((v, i) => [v.id, i]));
  return {
    v: t.vehicles.map((v) => ({ l: v.label, ...(eratv && v.eratv ? { e: v.eratv } : {}), ...(v.values && Object.keys(v.values).length ? { x: v.values } : {}) })),
    g: t.groups.filter((g) => index.has(g.vehicle)).map((g) => ({ v: index.get(g.vehicle)!, ...(g.count && g.count !== 1 ? { n: g.count } : {}), ...(g.kind ? { k: g.kind } : {}), ...(g.roles?.length ? { r: g.roles } : {}) })),
    ...(t.values && Object.keys(t.values).length ? { x: t.values } : {}),
  };
}

const b64url = (bytes: Uint8Array) => btoa(String.fromCharCode(...bytes)).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
const unb64url = (s: string) => Uint8Array.from(atob(s.replace(/-/g, '+').replace(/_/g, '/')), (c) => c.charCodeAt(0));

async function through(bytes: Uint8Array, stream: CompressionStream | DecompressionStream): Promise<Uint8Array> {
  return new Uint8Array(await new Response(new Blob([bytes as Uint8Array<ArrayBuffer>]).stream().pipeThrough(stream)).arrayBuffer());
}

async function encodePacked(p: Packed): Promise<string> {
  const z = await through(new TextEncoder().encode(JSON.stringify(p)), new CompressionStream('deflate-raw'));
  const out = new Uint8Array(z.length + 1);
  out[0] = TRAIN_LINK_VERSION;
  out.set(z, 1);
  return b64url(out);
}

/** The link value for a train; empty when even without eratv ids it is too long. */
export async function encodeTrain(t: Train): Promise<string> {
  for (const eratv of [true, false]) {
    const s = await encodePacked(pack(t, eratv));
    if (s.length <= MAX_TRAIN_CHARS) return s;
  }
  return '';
}

/** The train a link value holds, labelled `label`; null when it cannot be read. */
export async function decodeTrain(value: string, label: string, id: string): Promise<Train | null> {
  if (value.length > MAX_TRAIN_CHARS) return null; // never longer when written here: refuse before decoding
  try {
    const bytes = unb64url(value);
    if (bytes[0] !== TRAIN_LINK_VERSION || bytes.length > 200_000) return null;
    const json = new TextDecoder().decode(await through(bytes.slice(1), new DecompressionStream('deflate-raw')));
    if (json.length > 1_000_000) return null;
    const p = JSON.parse(json) as Packed;
    if (!p || !Array.isArray(p.v) || !Array.isArray(p.g)) return null;
    const vid = (i: number) => `v${i + 1}`;
    const train = cleanTrain({
      id, label: label || t('link.sharedTrain'),
      vehicles: p.v.map((v, i) => ({ id: vid(i), label: v?.l, eratv: v?.e, values: v?.x })),
      groups: p.g.map((g) => ({ vehicle: typeof g?.v === 'number' ? vid(g.v) : '', count: g?.n ?? 1, kind: g?.k, roles: g?.r })),
      ...(p.x ? { values: p.x } : {}),
    });
    return train && migrateTrain(train);
  } catch {
    return null;
  }
}

// Decoded trains by link value: the screens read them synchronously once the shell has waited.
const cache = new Map<string, Train | null>();
const keyOf = (value: string, label: string) => `${label}\n${value}`;
/** undefined: not read yet; null: unreadable. */
export const linkTrainCached = (value: string, label: string) => cache.get(keyOf(value, label));
export async function readLinkTrain(value: string, label: string, id: string): Promise<void> {
  const k = keyOf(value, label);
  if (!value || cache.has(k)) return;
  cache.set(k, await decodeTrain(value, label, id));
}

// Several trains in one value (the comparison, #181): one deflated JSON list, version byte 2.
export const TRAINS_LINK_VERSION = 2;
export const MAX_TRAINS_CHARS = 12000;

/** The link value for up to five trains, labels kept; empty when even without eratv ids it is too long. */
export async function encodeTrains(ts: Train[]): Promise<string> {
  for (const eratv of [true, false]) {
    const json = JSON.stringify(ts.map((t) => ({ l: t.label, ...pack(t, eratv) })));
    const z = await through(new TextEncoder().encode(json), new CompressionStream('deflate-raw'));
    const out = new Uint8Array(z.length + 1);
    out[0] = TRAINS_LINK_VERSION;
    out.set(z, 1);
    const s = b64url(out);
    if (s.length <= MAX_TRAINS_CHARS) return s;
  }
  return '';
}

/** The trains a comparison link holds, with ids c1, c2, …; empty when it cannot be read. */
export async function decodeTrains(value: string): Promise<Train[]> {
  if (value.length > MAX_TRAINS_CHARS) return [];
  try {
    const bytes = unb64url(value);
    if (bytes[0] !== TRAINS_LINK_VERSION || bytes.length > 400_000) return [];
    const json = new TextDecoder().decode(await through(bytes.slice(1), new DecompressionStream('deflate-raw')));
    if (json.length > 2_000_000) return [];
    const list = JSON.parse(json) as (Packed & { l?: string })[];
    if (!Array.isArray(list)) return [];
    return list.slice(0, 5).map((p, n) => {
      if (!p || !Array.isArray(p.v) || !Array.isArray(p.g)) return null;
      const vid = (i: number) => `v${i + 1}`;
      return cleanTrain({
        id: `c${n + 1}`, label: typeof p.l === 'string' && p.l ? p.l : t('link.train', { n: n + 1 }),
        vehicles: p.v.map((v, i) => ({ id: vid(i), label: v?.l, eratv: v?.e, values: v?.x })),
        groups: p.g.map((g) => ({ vehicle: typeof g?.v === 'number' ? vid(g.v) : '', count: g?.n ?? 1, kind: g?.k, roles: g?.r })),
        ...(p.x ? { values: p.x } : {}),
      });
    }).filter((t): t is Train => !!t);
  } catch {
    return [];
  }
}
