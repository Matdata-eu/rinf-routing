// Vehicles and trains as files (docs/files.md): JSON for both, Turtle (era:VehicleType) for
// vehicles, as RINF Atlas exports them (rinf-atlas web/src/vehicles.ts @ 46923b5, MIT). Turtle
// follows the ERA vehicle property each rule reads (RuleInfo.vehicle in /api/meta).
import { migrateTrain, migrateVehicle } from './migrate';
import type { Train, Vehicle, VehicleGroup } from '../api/types';
import { savedTrains, saveTrains, savedVehicles, saveVehicles, type SavedVehicle } from './storage';
import { t } from '../i18n';

export const JSON_FORMAT = 'rinf-routing-trains';
const ATLAS_FORMAT = 'rinf-atlas-vehicle-profiles';
export const MAX_FILE_BYTES = 5_000_000;
const ERA = 'http://data.europa.eu/949/';
const RDF_TYPE = 'http://www.w3.org/1999/02/22-rdf-syntax-ns#type';
const RDFS = 'http://www.w3.org/2000/01/rdf-schema#';
const XSD = 'http://www.w3.org/2001/XMLSchema#';
const URN = 'urn:rinf-routing:vehicle:'; // i18n-ok: an IRI

/** What Turtle needs of a vehicle parameter (RuleInfo.vehicle[], #90). */
export interface ParamPath {
  key: string;
  path: string;
  datatype: 'concept' | 'decimal' | 'integer' | 'boolean' | 'string';
  multiple: boolean;
  /** Multiply the ERA property's value by this for the value in the rule's unit (axle load: kg to
   *  t, 0.001); none when the units are the same (VehicleParam.era_factor, #143). */
  era_factor?: number | null;
  /** How vehicles combine (VehicleParam.combine_by): also which of a value's nested ERATV values counts. */
  combine_by?: string;
}

const tidy = (n: number, p: ParamPath) => (p.datatype === 'integer' ? Math.round(n) : Math.round(n * 1e9) / 1e9);
/** A number from an ERA property (ERATV, Turtle) in the rule's unit. */
export const fromEra = (n: number, p: ParamPath) => tidy(p.era_factor ? n * p.era_factor : n, p);
/** A number in the rule's unit as the ERA property writes it. */
export const toEra = (n: number, p: ParamPath) => tidy(p.era_factor ? n / p.era_factor : n, p);

type Values = NonNullable<Vehicle['values']>;
const newId = (p: string) => `${p}-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 7)}`;

// ---------- JSON ----------

export function toJson(vehicles: SavedVehicle[], trains: Train[]): string {
  return JSON.stringify({ format: JSON_FORMAT, version: 1, exported: new Date().toISOString(), vehicles, trains }, null, 2);
}

const isObj = (x: unknown): x is Record<string, unknown> => !!x && typeof x === 'object' && !Array.isArray(x);
const str = (x: unknown, max = 200) => (typeof x === 'string' && x.trim() ? x.slice(0, max) : null);

function cleanValues(x: unknown): Values {
  const out: Values = {};
  if (!isObj(x)) return out;
  for (const [k, v] of Object.entries(x)) {
    if (typeof v === 'string' || typeof v === 'boolean' || (typeof v === 'number' && Number.isFinite(v))) out[k] = v;
    else if (Array.isArray(v) && v.length && v.every((e) => typeof e === 'string')) out[k] = v as string[];
    else if (Array.isArray(v) && v.length && v.every((e) => typeof e === 'number' && Number.isFinite(e))) out[k] = v as number[];
  }
  return out;
}

function cleanVehicle(x: unknown): SavedVehicle | null {
  if (!isObj(x)) return null;
  const label = str(x.label) ?? str(x.name); // RINF Atlas calls it name
  if (!label) return null;
  const note = str(x.note, 2000);
  const eratv = str(x.eratv, 40);
  const values = cleanValues(x.values);
  const fromEratv = Array.isArray(x.fromEratv) ? x.fromEratv.filter((k): k is string => typeof k === 'string' && k in values) : [];
  return { id: str(x.id, 100) ?? newId('v'), label, ...(eratv ? { eratv } : {}), ...(note ? { note } : {}), values, ...(fromEratv.length ? { fromEratv } : {}) };
}

export function cleanTrain(x: unknown): Train | null {
  if (!isObj(x) || !Array.isArray(x.vehicles) || !Array.isArray(x.groups)) return null;
  const label = str(x.label);
  if (!label) return null;
  const vehicles = x.vehicles.map(cleanVehicle).filter((v): v is SavedVehicle => !!v).map(({ note: _, fromEratv: __, ...v }) => v as Vehicle);
  const ids = new Set(vehicles.map((v) => v.id));
  const groups: VehicleGroup[] = x.groups.filter(isObj).filter((g) => typeof g.vehicle === 'string' && ids.has(g.vehicle)).map((g) => ({
    vehicle: g.vehicle as string,
    count: Number.isInteger(g.count) && (g.count as number) > 0 ? Math.min(g.count as number, 999) : 1,
    ...(g.kind === 'traction' || g.kind === 'load' ? { kind: g.kind } : {}),
    ...(Array.isArray(g.roles) ? { roles: g.roles.filter((r) => r === 'leading_cab' || r === 'pantograph_raised') } : {}),
  }));
  if (!groups.length) return null;
  return { id: str(x.id, 100) ?? newId('t'), label, vehicles, groups, ...(isObj(x.values) ? { values: cleanValues(x.values) as Train['values'] } : {}) };
}

export interface Imported { vehicles: SavedVehicle[]; trains: Train[]; skipped: string[] }

function fromJson(text: string): Imported {
  const d = JSON.parse(text) as unknown;
  const skipped: string[] = [];
  if (Array.isArray(d)) {
    // A list of trains, or of vehicles.
    const trains = d.map(cleanTrain).filter((t): t is Train => !!t);
    return trains.length ? { vehicles: [], trains, skipped } : { vehicles: d.map(cleanVehicle).filter((v): v is SavedVehicle => !!v), trains: [], skipped };
  }
  if (!isObj(d)) throw new Error(t('file.empty'));
  if (d.format === ATLAS_FORMAT) {
    // RINF Atlas: its vehicle profiles; its trains use another composition and are left out.
    const n = Array.isArray(d.trains) ? d.trains.length : 0;
    if (n) skipped.push(t('file.atlasTrains', { n }));
    return { vehicles: (Array.isArray(d.profiles) ? d.profiles : []).map(cleanVehicle).filter((v): v is SavedVehicle => !!v), trains: [], skipped };
  }
  if (Array.isArray(d.groups)) return { vehicles: [], trains: [cleanTrain(d)].filter((t): t is Train => !!t), skipped };
  return {
    vehicles: (Array.isArray(d.vehicles) ? d.vehicles : []).map(cleanVehicle).filter((v): v is SavedVehicle => !!v),
    trains: (Array.isArray(d.trains) ? d.trains : []).map(cleanTrain).filter((t): t is Train => !!t),
    skipped,
  };
}

// ---------- Turtle (era:VehicleType) ----------

const PREFIXES: [string, string][] = [['era', ERA], ['rdfs', RDFS], ['xsd', XSD]];
const ttlString = (s: string) => `"${s.replace(/\\/g, '\\\\').replace(/"/g, '\\"').replace(/\n/g, '\\n').replace(/\r/g, '\\r')}"`;
const ttlIri = (iri: string) => {
  for (const [p, ns] of PREFIXES) {
    const local = iri.slice(ns.length);
    if (iri.startsWith(ns) && /^[A-Za-z_][A-Za-z0-9_-]*$/.test(local)) return `${p}:${local}`;
  }
  return `<${iri.replace(/[<>"{}|^`\\\s]/g, encodeURIComponent)}>`;
};

function ttlValue(v: string | number | boolean, p: ParamPath): string {
  if (typeof v === 'boolean') return String(v);
  if (typeof v === 'number') return p.datatype === 'integer' ? `${ttlString(String(toEra(v, p)))}^^xsd:integer` : `${ttlString(String(toEra(v, p)))}^^xsd:decimal`;
  return /^(https?:|urn:)/.test(v) ? ttlIri(v) : ttlString(v);
}

/** Vehicles as era:VehicleType. Values without a known ERA property are listed, not written. */
export function toTurtle(vehicles: SavedVehicle[], params: ParamPath[]): { text: string; skipped: string[] } {
  const byKey = new Map(params.map((p) => [p.key, p]));
  const skipped = new Set<string>();
  const out = [
    '# Vehicles exported from RINF Routing. Profiles for a route check: not authorised',
    '# vehicle types (see ERATV for those).',
    `# Exported ${new Date().toISOString()}`,
    ...PREFIXES.map(([p, ns]) => `PREFIX ${p}: <${ns}>`), '', // i18n-ok: Turtle
  ];
  for (const v of vehicles) {
    const lines = ['a era:VehicleType', `rdfs:label ${ttlString(v.label)}`]; // i18n-ok: Turtle
    if (v.note) lines.push(`rdfs:comment ${ttlString(v.note)}`); // i18n-ok: Turtle
    for (const [key, val] of Object.entries(v.values ?? {})) {
      const p = byKey.get(key);
      if (!p) { skipped.add(key); continue; }
      const list = (Array.isArray(val) ? val : [val]) as (string | number | boolean)[];
      if (list.length) lines.push(`${ttlIri(p.path)} ${list.map((x) => ttlValue(x, p)).join(', ')}`);
    }
    out.push(`<${URN}${encodeURIComponent(v.id)}>\n    ${lines.join(' ;\n    ')} .`, '');
  }
  if (skipped.size) out.splice(3, 0, `# Not written (no ERA property known): ${[...skipped].join(', ')}`);
  return { text: out.join('\n'), skipped: [...skipped] };
}

type Term = { t: 'iri' | 'bnode'; v: string } | { t: 'lit'; v: string; dt?: string; lang?: string };
type Triple = [Term, Term, Term];

/** A small Turtle parser (RINF Atlas's): prefixes, IRIs, prefixed names, literals, numbers,
 * booleans, blank node property lists, `;` and `,`. Collections are not supported. */
export function parseTurtle(text: string): Triple[] {
  const tokRe = /\s+|#[^\n]*|<([^<>"{}|^`\\\s]*)>|("""[\s\S]*?"""|'''[\s\S]*?'''|"(?:[^"\\\n]|\\.)*"|'(?:[^'\\\n]|\\.)*')|@prefix\b|@base\b|@([a-zA-Z]+(?:-[a-zA-Z0-9]+)*)|\^\^|_:([A-Za-z0-9_.-]*[A-Za-z0-9_-])|([+-]?(?:\d+(?:\.\d+)?(?:[eE][+-]?\d+)?|\.\d+(?:[eE][+-]?\d+)?))|((?:[A-Za-z][\w.-]*)?:(?:(?:[\w%-]|\\[_~.!$&'()*+,;=/?#@%-])(?:(?:[\w.%-]|\\[_~.!$&'()*+,;=/?#@%-])*(?:[\w%-]|\\[_~.!$&'()*+,;=/?#@%-]))?)?)|([A-Za-z]+)|([.;,[\]()])/gy;
  const toks: { k: string; v: string }[] = [];
  let pos = 0;
  while (pos < text.length) {
    tokRe.lastIndex = pos;
    const m = tokRe.exec(text);
    if (!m) throw new Error(t('file.ttlSyntax', { near: text.slice(pos, pos + 30) }));
    pos = tokRe.lastIndex;
    if (m[1] !== undefined) toks.push({ k: 'iri', v: m[1] });
    else if (m[2] !== undefined) toks.push({ k: 'str', v: m[2] });
    else if (m[0] === '@prefix' || m[0] === '@base') toks.push({ k: 'kw', v: m[0].slice(1).toUpperCase() });
    else if (m[3] !== undefined) toks.push({ k: 'lang', v: m[3] });
    else if (m[0] === '^^') toks.push({ k: '^^', v: '' });
    else if (m[4] !== undefined) toks.push({ k: 'bnode', v: m[4] });
    else if (m[5] !== undefined) toks.push({ k: 'num', v: m[5] });
    else if (m[6] !== undefined) toks.push({ k: 'pname', v: m[6] });
    else if (m[7] !== undefined) toks.push({ k: 'word', v: m[7] });
    else if (m[8] !== undefined) toks.push({ k: m[8], v: m[8] });
  }
  const prefixes: Record<string, string> = {};
  const triples: Triple[] = [];
  let i = 0;
  let bn = 0;
  const peek = () => toks[i];
  const next = () => { const tok = toks[i++]; if (!tok) throw new Error(t('file.ttlEnd')); return tok; };
  const expect = (k: string) => { const tok = next(); if (tok.k !== k) throw new Error(t('file.ttlExpected', { want: k, got: tok.v })); };
  const unescape = (s: string) => s.replace(/\\(u[0-9a-fA-F]{4}|U[0-9a-fA-F]{8}|.)/g, (_, e: string) =>
    e.length > 1 ? String.fromCodePoint(parseInt(e.slice(1), 16)) : ({ n: '\n', r: '\r', t: '\t', b: '\b', f: '\f' } as Record<string, string>)[e] ?? e);
  const pname = (v: string): string => {
    const k = v.indexOf(':');
    const ns = prefixes[v.slice(0, k)];
    if (ns === undefined) throw new Error(t('file.ttlPrefix', { prefix: v.slice(0, k) }));
    return ns + v.slice(k + 1).replace(/\\(.)/g, '$1');
  };
  const iriOf = (tok: { k: string; v: string }): string => {
    if (tok.k === 'iri') return tok.v;
    if (tok.k === 'pname') return pname(tok.v);
    throw new Error(t('file.ttlIri', { got: tok.v }));
  };
  const object = (): Term => {
    const tok = next();
    if (tok.k === 'iri' || tok.k === 'pname') return { t: 'iri', v: iriOf(tok) };
    if (tok.k === 'bnode') return { t: 'bnode', v: tok.v };
    if (tok.k === '[') return blankList();
    if (tok.k === 'num') return { t: 'lit', v: tok.v, dt: `${XSD}${/[eE]/.test(tok.v) ? 'double' : tok.v.includes('.') ? 'decimal' : 'integer'}` };
    if (tok.k === 'word' && (tok.v === 'true' || tok.v === 'false')) return { t: 'lit', v: tok.v, dt: `${XSD}boolean` };
    if (tok.k === 'str') {
      const q = tok.v.startsWith('"""') || tok.v.startsWith("'''") ? 3 : 1;
      const v = unescape(tok.v.slice(q, -q));
      if (peek()?.k === 'lang') return { t: 'lit', v, lang: next().v };
      if (peek()?.k === '^^') { next(); return { t: 'lit', v, dt: iriOf(next()) }; }
      return { t: 'lit', v };
    }
    if (tok.k === '(') throw new Error(t('file.ttlCollections'));
    throw new Error(t('file.ttlUnexpected', { got: tok.v }));
  };
  const predicateObjects = (subj: Term) => {
    for (;;) {
      const p = next();
      const pred: Term = p.k === 'word' && p.v === 'a' ? { t: 'iri', v: RDF_TYPE } : { t: 'iri', v: iriOf(p) };
      for (;;) {
        triples.push([subj, pred, object()]);
        if (peek()?.k !== ',') break;
        next();
      }
      while (peek()?.k === ';') next();
      const n = peek();
      if (!n || n.k === '.' || n.k === ']') return;
    }
  };
  function blankList(): Term {
    const b: Term = { t: 'bnode', v: `_b${++bn}` };
    if (peek()?.k === ']') { next(); return b; }
    predicateObjects(b);
    expect(']');
    return b;
  }
  while (i < toks.length) {
    const tok = next();
    if (tok.k === 'kw' || (tok.k === 'word' && /^(prefix|base)$/i.test(tok.v))) {
      const kind = tok.v.toUpperCase();
      if (kind === 'PREFIX') {
        const p = next();
        if (p.k !== 'pname' || !p.v.endsWith(':')) throw new Error(t('file.ttlBadPrefix'));
        prefixes[p.v.slice(0, -1)] = iriOf(next());
      } else next();
      if (tok.k === 'kw') expect('.');
      continue;
    }
    let subj: Term;
    if (tok.k === '[') {
      subj = blankList();
      if (peek()?.k === '.') { next(); continue; }
    } else if (tok.k === 'bnode') subj = { t: 'bnode', v: tok.v };
    else subj = { t: 'iri', v: iriOf(tok) };
    predicateObjects(subj);
    expect('.');
  }
  return triples;
}

function fromTurtle(text: string, params: ParamPath[]): Imported {
  const triples = parseTurtle(text);
  const key = (t: Term) => `${t.t}:${t.v}`;
  const bySubject = new Map<string, Triple[]>();
  for (const tr of triples) bySubject.set(key(tr[0]), [...(bySubject.get(key(tr[0])) ?? []), tr]);
  const objs = (s: Term, p: string) => (bySubject.get(key(s)) ?? []).filter((tr) => tr[1].v === p).map((tr) => tr[2]);
  const subjects = triples.filter((tr) => tr[1].v === RDF_TYPE && tr[2].v === `${ERA}VehicleType`).map((tr) => tr[0]);
  if (!subjects.length) throw new Error(t('file.noType'));
  const vehicles = subjects.map((s): SavedVehicle => {
    // A property on the type, or one blank node down (era:configDependentParameter [ ... ]).
    const nodes = [s, ...(bySubject.get(key(s)) ?? []).map((tr) => tr[2]).filter((o) => o.t === 'bnode')];
    const values: Values = {};
    for (const p of params) {
      const found = nodes.flatMap((n) => objs(n, p.path));
      if (!found.length) continue;
      const one = (o: Term): string | number | boolean | null => {
        if (p.datatype === 'boolean') return o.v === 'true' || o.v === '1';
        if (p.datatype === 'decimal' || p.datatype === 'integer') { const n = Number(o.v); return Number.isFinite(n) ? fromEra(n, p) : null; }
        return o.v;
      };
      const list = [...new Set(found.map(one).filter((x) => x !== null))];
      if (list.length) values[p.key] = (p.multiple ? list : list[0]) as Values[string];
    }
    const lit = (p: string) => objs(s, p).find((o) => o.t === 'lit')?.v;
    const id = s.t === 'iri' && s.v.startsWith(URN) ? decodeURIComponent(s.v.slice(URN.length)) : newId('v');
    const note = lit(`${RDFS}comment`);
    return { id, label: (lit(`${RDFS}label`) ?? (s.t === 'iri' ? s.v : t('file.importedType'))).slice(0, 200), ...(note ? { note } : {}), values };
  });
  return { vehicles, trains: [], skipped: [] };
}

/** Reads a file: JSON from this app (or RINF Atlas's vehicles), or Turtle with era:VehicleType. */
export function parseFile(text: string, params: ParamPath[]): Imported {
  const body = text.trim();
  const out = body.startsWith('{') || body.startsWith('[') ? fromJson(body) : fromTurtle(body, params);
  if (!out.vehicles.length && !out.trains.length) throw new Error(t('file.empty'));
  return { ...out, vehicles: out.vehicles.map(migrateVehicle), trains: out.trains.map(migrateTrain) };
}

const sameJson = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b);

/** Adds what a file holds to this browser. Identical entries are not doubled; an entry whose id
 * is taken by a different one gets a new id. */
export function keep(imp: Imported): { vehicles: number; trains: number; same: number; ok: boolean } {
  let same = 0;
  const merge = <T extends { id: string }>(have: T[], add: T[], prefix: string) => {
    const out = [...have];
    let n = 0;
    for (const x of add) {
      const hit = out.find((y) => y.id === x.id);
      if (hit && sameJson(hit, x)) { same++; continue; }
      out.push(hit ? { ...x, id: newId(prefix) } : x);
      n++;
    }
    return [out, n] as const;
  };
  const [vs, nv] = merge(savedVehicles(), imp.vehicles, 'v');
  const [ts, nt] = merge(savedTrains(), imp.trains, 't');
  const ok = saveVehicles(vs) && saveTrains(ts);
  return { vehicles: nv, trains: nt, same, ok };
}
