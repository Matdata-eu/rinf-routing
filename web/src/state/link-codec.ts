// How values are written in a link (docs/urls.md, "Encoding"), as RINF Atlas does
// (rinf-atlas web/src/url.ts @ 46923b5): lists with `,`, entries with `;`, IRIs shortened to
// `prefix:local`, typed values. A prefix is never changed or removed, because old links use it.
import type { PlaceRef } from '../api/types';

/** Longest namespace first, so the most specific prefix wins. */
export const PREFIXES: [string, string][] = ([
  ['op', 'http://data.europa.eu/949/functionalInfrastructure/operationalPoints/'],
  ['erac', 'http://data.europa.eu/949/concepts/'],
  ['era', 'http://data.europa.eu/949/'],
  ['cty', 'http://publications.europa.eu/resource/authority/country/'],
  ['eu', 'http://publications.europa.eu/resource/authority/'],
  ['rr', 'http://w3id.org/rinf-routing/'],
] as [string, string][]).sort((a, b) => b[1].length - a[1].length);

export function shortIri(iri: string): string {
  for (const [p, ns] of PREFIXES) if (iri.startsWith(ns) && iri.length > ns.length) return `${p}:${iri.slice(ns.length)}`;
  return iri;
}

export function longIri(s: string): string {
  const k = s.indexOf(':');
  if (k > 0) {
    const ns = PREFIXES.find(([p]) => p === s.slice(0, k))?.[1];
    if (ns) return ns + s.slice(k + 1);
  }
  return s;
}

/** Inside an item, `%`, `,` and `;` are escaped so they do not split lists. */
const escItem = (s: string) => s.replace(/%/g, '%25').replace(/,/g, '%2C').replace(/;/g, '%3B');
const unescItem = (s: string) => s.replace(/%2C/gi, ',').replace(/%3B/gi, ';').replace(/%25/g, '%');

export const joinItems = (items: string[]) => items.map(escItem).join(',');
export const splitItems = (s: string) => (s ? s.split(',').map(unescItem) : []);

/** A place: an IRI (shortened), or a map position as `lon/lat` with 5 decimals. */
export function placeItem(r: PlaceRef): string {
  if (r.iri) return shortIri(r.iri);
  const n = (x: number) => String(Math.round(x * 1e5) / 1e5);
  return `${n(r.lon ?? 0)}/${n(r.lat ?? 0)}`;
}

export function parsePlace(s: string): PlaceRef | null {
  const m = s.match(/^(-?\d+(?:\.\d+)?)\/(-?\d+(?:\.\d+)?)$/);
  if (m) {
    const lon = Number(m[1]);
    const lat = Number(m[2]);
    return Math.abs(lon) <= 180 && Math.abs(lat) <= 90 ? { lon, lat } : null;
  }
  const iri = longIri(s);
  return /^(https?:|urn:)/.test(iri) ? { iri } : null;
}

export type Scalar = string | number | boolean;
export type Value = Scalar | Scalar[];

/** `!t` and `!f` are booleans, a bare number is a number, an IRI is shortened. */
function scalarText(v: Scalar): string {
  if (typeof v === 'boolean') return v ? '!t' : '!f';
  if (typeof v === 'number') return String(v);
  if (/^(https?:|urn:)/.test(v)) return shortIri(v);
  // A string that would read back as a number or boolean gets a leading `'`.
  return /^(!t|!f|'|-?(\d+\.?\d*|\.\d+)(e[+-]?\d+)?)$/i.test(v) ? `'${v}` : v;
}

function parseScalar(s: string): Scalar {
  if (s === '!t') return true;
  if (s === '!f') return false;
  if (s.startsWith("'")) return s.slice(1);
  if (/^-?(\d+\.?\d*|\.\d+)(e[+-]?\d+)?$/i.test(s)) return Number(s);
  return longIri(s);
}

/** Values per key as `key:v,v;key:n`. A list of one is kept a list by a trailing `,`. */
export function valuesText(values: Record<string, Value>): string {
  return Object.entries(values)
    .filter(([, v]) => v !== null && v !== undefined && !(Array.isArray(v) && !v.length))
    .map(([k, v]) => {
      const key = k.replace(/%/g, '%25').replace(/:/g, '%3A').replace(/;/g, '%3B');
      const list = Array.isArray(v) ? v : null;
      const items = (list ?? [v as Scalar]).map(scalarText).map(escItem);
      return `${key}:${items.join(',')}${list && list.length === 1 ? ',' : ''}`;
    })
    .join(';');
}

export function parseValues(s: string): Record<string, Value> {
  const out: Record<string, Value> = {};
  for (const entry of s ? s.split(';') : []) {
    const k = entry.indexOf(':');
    if (k <= 0) continue;
    const key = entry.slice(0, k).replace(/%3A/gi, ':').replace(/%3B/gi, ';').replace(/%25/g, '%');
    const raw = entry.slice(k + 1);
    const items = raw.split(',');
    const list = items.length > 1;
    const vals = items.filter((x, i) => x !== '' || i < items.length - 1).map(unescItem).map(parseScalar);
    out[key] = list ? (vals as Scalar[]) : vals[0];
  }
  return out;
}
