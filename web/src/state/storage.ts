// What the user keeps in this browser: saved trains and the last journeys (ADR 0007: never sent
// anywhere but in a journey request). The Trains screen writes trains; the Plan screen reads them.
import EXAMPLE_TRAINS from '../api/fixtures/example-trains.json';
import type { JourneyRequest, Place, Train, Vehicle } from '../api/types';
import { migrateTrain, migrateVehicle } from './migrate';

const TRAINS = 'rr.trains';
const VEHICLES = 'rr.vehicles';
const RECENT = 'rr.recentJourneys';
const MAX_RECENT = 5;

function read<T>(key: string, fallback: T): T {
  try {
    const raw = localStorage.getItem(key);
    return raw ? (JSON.parse(raw) as T) : fallback;
  } catch {
    return fallback;
  }
}

export const exampleTrains = EXAMPLE_TRAINS as Train[];

export function savedTrains(): Train[] {
  return read<Train[]>(TRAINS, []).map(migrateTrain);
}

/** False when the browser refused to store them (full or blocked). */
export function saveTrains(list: Train[]): boolean {
  try {
    localStorage.setItem(TRAINS, JSON.stringify(list));
    return true;
  } catch {
    return false;
  }
}

/** A vehicle the user keeps, with where it came from. */
export interface SavedVehicle extends Vehicle {
  note?: string;
  /** Keys whose value came from the ERATV type and was not changed since. */
  fromEratv?: string[];
}

/** The part of a saved vehicle the planner takes (its Vehicle model forbids other fields). */
export const asVehicle = ({ id, label, eratv, values }: Vehicle): Vehicle => ({ id, label, ...(eratv ? { eratv } : {}), values: values ?? {} });

export function savedVehicles(): SavedVehicle[] {
  return read<SavedVehicle[]>(VEHICLES, []).map(migrateVehicle);
}

/** False when the browser refused to store them (full or blocked). */
export function saveVehicles(list: SavedVehicle[]): boolean {
  try {
    localStorage.setItem(VEHICLES, JSON.stringify(list));
    return true;
  } catch {
    return false;
  }
}

/** A journey as the user asked it, with the place names, so the list reads without a lookup. */
export interface RecentJourney {
  label: string;
  request: JourneyRequest;
  places: { origin: Place | null; destination: Place | null; via: (Place | null)[]; avoid?: (Place | null)[] };
  at: string;
}

export function recentJourneys(): RecentJourney[] {
  return read<RecentJourney[]>(RECENT, []).map((j) => (j?.request?.trains ? { ...j, request: { ...j.request, trains: j.request.trains.map(migrateTrain) } } : j));
}

export function addRecentJourney(j: RecentJourney): void {
  const same = (a: RecentJourney) => a.label === j.label && a.request.trains[0]?.id === j.request.trains[0]?.id;
  const list = [j, ...recentJourneys().filter((a) => !same(a))].slice(0, MAX_RECENT);
  try {
    localStorage.setItem(RECENT, JSON.stringify(list));
  } catch {
    // Storage full or blocked: the journey still runs, it is only not remembered.
  }
}
