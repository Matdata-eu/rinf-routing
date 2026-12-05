// Values a stored or shared train can hold that the rules have since renamed or dropped. Applied wherever a
// train or vehicle comes in: this browser's storage, links and files. Add a rename here when
// rules.ttl changes an option IRI; old trains keep working.
import type { Train, Vehicle } from '../api/types';

const ERA_FIRE = 'http://data.europa.eu/949/concepts/rolling-stock-fire/eratv/';
const ERA_SCL = 'http://data.europa.eu/949/concepts/safe-consist-length/';
const RR = 'http://w3id.org/rinf-routing/ns#';
/** Old IRI → new IRI. Fire categories became ERA's concepts (rinf-atlas#176, PR 193), and so did
 *  safe consist length (#308). */
export const RENAMED: Record<string, string> = {
  [`${RR}FireCategoryA`]: `${ERA_FIRE}10`,
  [`${RR}FireCategoryB`]: `${ERA_FIRE}20`,
  // ERA's own spelling.
  [`${RR}FireCategoryNone`]: `${ERA_FIRE}no-category-acceptable-in-unnels-shorter-then-1km`,
  // Safe consist length became ERA's safe-consist-length codes, as ERATV 4.13.1.10 states them (#308).
  [`${RR}SafeConsistLengthNone`]: `${ERA_SCL}00`,
  [`${RR}SafeConsistLengthSil2`]: `${ERA_SCL}02`,
  [`${RR}SafeConsistLengthSil4`]: `${ERA_SCL}04`,
};

/** Keys of inputs the rules have dropped: their values are left out. The braking inputs of #353
 *  gave way to the stopping distance entered for the train (#349, PR 362). */
export const REMOVED = new Set(['brakedMass', 'brakedMassPercentage', 'brakePosition']);

type Values = NonNullable<Vehicle['values']> | NonNullable<Train['values']>;
const renamed = (x: unknown) => (typeof x === 'string' && RENAMED[x]) || x;

function values<T extends Values | undefined>(v: T): T {
  if (!v) return v;
  let changed = false;
  const out: Record<string, unknown> = {};
  for (const [k, x] of Object.entries(v)) {
    if (REMOVED.has(k)) { changed = true; continue; }
    const y = Array.isArray(x) ? x.map(renamed) : renamed(x);
    if (Array.isArray(x) ? (y as unknown[]).some((e, i) => e !== x[i]) : y !== x) changed = true;
    out[k] = y;
  }
  return (changed ? out : v) as T;
}

/** The vehicle with renamed values; the same object when nothing changed. */
export function migrateVehicle<V extends Vehicle>(v: V): V {
  const x = values(v?.values);
  return x === v?.values ? v : { ...v, values: x };
}

/** The train with renamed values on it and its vehicles; the same object when nothing changed. */
export function migrateTrain<T extends Train>(t: T): T {
  if (!t || !Array.isArray(t.vehicles)) return t;
  const vehicles = t.vehicles.map(migrateVehicle);
  const x = values(t.values);
  return x === t.values && vehicles.every((v, i) => v === t.vehicles[i]) ? t : { ...t, vehicles, ...(x ? { values: x } : {}) };
}
