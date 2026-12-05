// Operational points by name or code: GET /api/places (docs/api.md), for the environment in use.
// api/fixtures/places.json only names the example journeys' places (Plan screen).
import { api } from './client';
import FIXTURE from './fixtures/places.json';
import type { Place } from './types';

const PLACES = FIXTURE as Place[];

/** The planner's matches for a name or code, best first. Rejects when the planner cannot answer. */
export async function searchPlaces(q: string, limit = 8): Promise<Place[]> {
  const t = q.trim().slice(0, 100);
  if (!t) return [];
  const found = await api.places(t, limit);
  for (const p of found) if (p.iri) names.set(p.iri, p.label);
  return found;
}

const names = new Map<string, string>();
/** The label of a place this browser has found by search, or an example place, by IRI. */
export const knownPlaceName = (iri: string): string | undefined => names.get(iri) ?? PLACES.find((p) => p.iri === iri)?.label;

export function placeByCode(uopid: string): Place | undefined {
  return PLACES.find((p) => p.uopid === uopid);
}

/** The place an IRI names, when the list has it. */
export function placeByIri(iri: string): Place | undefined {
  return PLACES.find((p) => p.iri === iri);
}

export function placeName(p: Place): string {
  return [p.label, p.country, p.uopid].filter(Boolean).join(' · ');
}
