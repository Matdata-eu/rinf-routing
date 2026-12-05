// The user's own handover places (ADR 0015): kept in this browser, sent with a journey request
// that allows a handover, never stored by the planner.
import type { Facility, FacilityKind } from '../api/types';
import { t } from '../i18n';

const KEY = 'rr.facilities';
/** Fired on window when the list changes, so the map layer can follow. */
export const CHANGED = 'rr-facilities';
export const FACILITY_KINDS: { kind: FacilityKind; label: string }[] = (['traction_change', 'transloading', 'gauge_change'] as const)
  .map((kind) => ({ kind, get label() { return t(`facility.${kind}`); } }));

export function savedFacilities(): Facility[] {
  try {
    const list = JSON.parse(localStorage.getItem(KEY) ?? '[]') as unknown;
    return Array.isArray(list) ? list.filter((f): f is Facility => !!f && typeof f.label === 'string' && Array.isArray(f.kinds) && f.kinds.length > 0) : [];
  } catch {
    return [];
  }
}

/** False when the browser refused to store them. */
export function saveFacilities(list: Facility[]): boolean {
  try {
    localStorage.setItem(KEY, JSON.stringify(list));
    dispatchEvent(new Event(CHANGED));
    return true;
  } catch {
    return false;
  }
}
