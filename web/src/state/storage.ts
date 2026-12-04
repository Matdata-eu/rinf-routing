// What the user keeps in this browser: saved trains and the last journeys (ADR 0007: never sent
// anywhere but in a journey request). The Trains screen writes trains; the Plan screen reads them.
import EXAMPLE_TRAINS from '../api/fixtures/example-trains.json';
import type { JourneyRequest, Place, Train } from '../api/types';

const TRAINS = 'rr.trains';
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
  return read<Train[]>(TRAINS, []);
}

/** A journey as the user asked it, with the place names, so the list reads without a lookup. */
export interface RecentJourney {
  label: string;
  request: JourneyRequest;
  places: { origin: Place | null; destination: Place | null; via: (Place | null)[] };
  at: string;
}

export function recentJourneys(): RecentJourney[] {
  return read<RecentJourney[]>(RECENT, []);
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
