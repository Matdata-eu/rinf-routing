// A vehicle's values from its ERATV type, per configuration, as RINF Atlas fills them
// (rinf-atlas web/src/vehicles.ts eratvProfiles @ 46923b5, MIT). Each value the rules read
// (RuleInfo.vehicle[].path) is looked up on the era:VehicleType, then on the parameter sets of
// the chosen configuration (era:configDependentParameter).
import { fromEra, parseTurtle, type ParamPath } from './transfer';
import { t } from '../i18n';

const ERA = 'http://data.europa.eu/949/';
const RDF_TYPE = 'http://www.w3.org/1999/02/22-rdf-syntax-ns#type';
const RDFS_LABEL = 'http://www.w3.org/2000/01/rdf-schema#label';

type Triples = ReturnType<typeof parseTurtle>;
type Term = Triples[number][number];
type Values = Record<string, string | number | boolean | string[] | number[]>;

const key = (t: Term) => `${t.t}:${t.v}`;

/** Values per configuration label ('' when the type has none), and which keys were found. */
export function eratvValues(ttl: string, params: ParamPath[], configuration: string | null): Values {
  const triples: Triples = parseTurtle(ttl);
  const index = new Map<string, Triples>();
  for (const tr of triples) index.set(key(tr[0]), [...(index.get(key(tr[0])) ?? []), tr]);
  const objs = (s: Term, p: string) => (index.get(key(s)) ?? []).filter((tr) => tr[1].v === p).map((tr) => tr[2]);
  const vt = triples.find((tr) => tr[1].v === RDF_TYPE && tr[2].v === `${ERA}VehicleType`)?.[0];
  if (!vt) throw new Error(t('file.eratvNoType'));

  // Parameter sets and the configuration each one is for. ERATV gives some for part of a
  // configuration ("AC 15kV-16.7Hz"); a full one ("1435mm / AC 15kV-16.7Hz / PZB 90") takes
  // the sets of its parts too.
  const sets = objs(vt, `${ERA}configDependentParameter`).map((cps) => {
    const cfg = objs(cps, `${ERA}hasVehicleTypeConfiguration`)[0];
    const label = cfg ? objs(cfg, RDFS_LABEL).find((o) => o.t === 'lit')?.v ?? '' : '';
    return { cps, cfg, label, parts: new Set(label.split(' / ').map((x) => x.trim()).filter(Boolean)) };
  });
  const within = (a: Set<string>, b: Set<string>) => [...a].every((x) => b.has(x));
  const one = configuration ? sets.find((s) => s.label === configuration) : undefined;
  const mine = one ? sets.filter((s) => !s.parts.size || within(s.parts, one.parts)) : sets;

  // A configuration names its own gauge, power supply and class B system.
  const override = new Map<string, Term[]>();
  if (one) {
    for (const [from, to] of [['forWheelSetGauge', 'wheelSetGauge'], ['forEnergySupplySystem', 'energySupplySystem'], ['forOnBoardClassB', 'protectionLegacySystem']]) {
      const v = mine.filter((s) => s.cfg && s.parts.size).flatMap((s) => objs(s.cfg!, `${ERA}${from}`));
      if (v.length) override.set(`${ERA}${to}`, [...new Map(v.map((x) => [x.v, x])).values()]);
    }
  }

  const values: Values = {};
  for (const p of params) {
    let found = override.get(p.path) ?? objs(vt, p.path);
    if (!found.length) found = mine.flatMap((s) => objs(s.cps, p.path));
    // A value one node further (the meta gives a path's last step): the declared stopping
    // distance sits on the type's braking profiles, one per load condition (#348). Which of them
    // counts follows the param's combine_by: min the smallest; intersection what every node
    // states; all true only if every node says so; max, and the ways vehicles add up (sum,
    // ratio, spacing, which say nothing about one vehicle's own values), the largest.
    let nested: Term[][] | null = null;
    if (!found.length) {
      // (not into the parameter sets of other configurations)
      const via = (s: Term) => (index.get(key(s)) ?? []).flatMap((tr) =>
        tr[2].t === 'lit' || tr[1].v === `${ERA}configDependentParameter` ? [] : [objs(tr[2], p.path)]).filter((x) => x.length);
      nested = [vt, ...mine.map((s) => s.cps)].flatMap(via);
      found = nested.flat();
    }
    if (!found.length) continue;
    const one = (o: Term): string | number | boolean | null => {
      if (p.datatype === 'boolean') return o.v === 'true' || o.v === '1';
      if (p.datatype === 'decimal' || p.datatype === 'integer') { const n = Number(o.v); return Number.isFinite(n) ? fromEra(n, p) : null; }
      return o.v;
    };
    const valuesOf = (ts: Term[]) => [...new Set(ts.map(one).filter((x) => x !== null))];
    let list = valuesOf(found);
    if (nested?.length && p.combine_by === 'intersection') {
      const per = nested.map((ts) => new Set(valuesOf(ts)));
      list = list.filter((x) => per.every((set) => set.has(x)));
    }
    if (!list.length) continue;
    if (nested?.length && !p.multiple) {
      if (list.every((x) => typeof x === 'number')) {
        values[p.key] = p.combine_by === 'min' ? Math.min(...(list as number[])) : Math.max(...(list as number[]));
        continue;
      }
      if (list.every((x) => typeof x === 'boolean') && p.combine_by === 'all') { values[p.key] = list.every(Boolean); continue; }
    }
    values[p.key] = (p.multiple ? list : list[0]) as Values[string];
  }
  return values;
}
