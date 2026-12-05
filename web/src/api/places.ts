// Operational points by name or code. Answers from api/fixtures/places.json until the planner's
// GET /api/places exists (docs/api.md); this module is the one place to switch over.
import FIXTURE from './fixtures/places.json';
import type { Place } from './types';

const PLACES = FIXTURE as Place[];
const fold = (s: string) => s.normalize('NFD').replace(/\p{M}/gu, '').toLowerCase();

export async function searchPlaces(q: string, limit = 8): Promise<Place[]> {
  const t = fold(q.trim());
  if (!t) return [];
  const hits = PLACES.filter((p) => fold(p.label).includes(t) || fold(p.uopid ?? '') === t || fold(p.uopid ?? '').startsWith(t));
  // Codes and name starts first.
  const rank = (p: Place) => (fold(p.uopid ?? '') === t ? 0 : fold(p.label).startsWith(t) ? 1 : 2);
  return hits.sort((a, b) => rank(a) - rank(b)).slice(0, limit);
}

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
