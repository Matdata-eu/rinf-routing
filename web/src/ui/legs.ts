// Staged plans (#215, ADR 0015): a plan whose legs are run by different trains, with handovers
// between them. Each leg has its own colour on the map and in the timeline; the timeline also
// names each leg and handover in words, so colour is never the only carrier.
import type { Handover, HandoverKind, Plan, Train } from '../api/types';
import { displayName } from '../state/journey';
import { h } from './dom';
import { levelBadge } from './levels';
import { hm, km } from './plan-text';
import { t } from '../i18n';

/** Leg colours, kept apart from the five level colours. */
export const LEG_COLOURS = ['#2b5fd9', '#8e44ad', '#00838f', '#6d4c41', '#c2185b'];
export const legColour = (i: number) => LEG_COLOURS[i % LEG_COLOURS.length];

const LETTER: Record<HandoverKind, string> = { traction_change: 'T', transloading: 'L', change_of_trains: 'P' };
/** Each handover kind: its name and help in the language in use, and its mark on the map. */
export const HANDOVER_TEXT = Object.fromEntries((Object.keys(LETTER) as HandoverKind[]).map((k) => [k, {
  letter: LETTER[k],
  get label() { return t(`handover.${k}`); },
  get help() { return t(`handover.${k}.help`); },
}])) as Record<HandoverKind, { label: string; letter: string; help: string }>;

export const isStagedPlan = (p: Plan) => p.legs.length > 1 || !!p.handovers?.length;

const placeLabel = (ho: Handover) => ho.place.label || displayName(ho.place.iri);
const facilityLabel = (f: string) => displayName(f);

/** "Traction change at Bettembourg (Bettembourg marshalling yard)". */
export const handoverText = (ho: Handover) => (ho.facility
  ? t('handover.atFacility', { kind: HANDOVER_TEXT[ho.kind].label, place: placeLabel(ho), facility: facilityLabel(ho.facility) })
  : t('handover.at', { kind: HANDOVER_TEXT[ho.kind].label, place: placeLabel(ho) }));

/** Where a handover is on the map: its place, else the end of the leg before it. */
export function handoverPoint(ho: Handover, end: (legIndex: number) => [number, number] | null): [number, number] | null {
  if (ho.place.lon != null && ho.place.lat != null) return [ho.place.lon, ho.place.lat];
  return end(ho.after_leg);
}

/** The legs of a staged plan in order, with a bar to scale and the handovers between them. */
export function legTimeline(p: Plan, trains: Train[], { label = t('legs.label', { n: p.rank }) } = {}): HTMLElement {
  const trainName = (id: string) => trains.find((x) => x.id === id)?.label ?? id;
  const total = p.legs.reduce((a, l) => a + l.length_km, 0) || 1;
  const bar = h('div', { class: 'leg-bar', 'aria-hidden': 'true' },
    ...p.legs.map((l, i) => h('span', { class: 'leg-bar-part', style: `flex-grow:${l.length_km / total};background:${legColour(i)}` }, String(i + 1))));
  const items: HTMLElement[] = [];
  p.legs.forEach((l, i) => {
    items.push(h('li', { class: 'leg-item' },
      h('span', { class: 'leg-no', style: `background:${legColour(i)}`, 'aria-hidden': 'true' }, String(i + 1)),
      h('span', { class: 'leg-what' },
        h('b', {}, `${t('legs.leg', { n: i + 1 })} `), h('span', { translate: 'no' }, trainName(l.train)),
        h('span', { class: 'muted' }, ` · ${t('legs.length', { km: km(l.length_km) })}${l.est_minutes ? ` · ${t('legs.about', { time: hm(l.est_minutes) })}` : ''}`)),
      levelBadge(l.level, { short: true })));
    for (const ho of (p.handovers ?? []).filter((x) => x.after_leg === i)) {
      items.push(h('li', { class: 'leg-handover' },
        h('span', { class: `ho-mark ho-${ho.kind}`, 'aria-hidden': 'true' }, HANDOVER_TEXT[ho.kind].letter),
        h('span', {}, handoverText(ho), ho.to_train && ho.from_train && ho.to_train !== ho.from_train ? h('span', { class: 'muted' }, `: ${t('legs.takesOver', { train: trainName(ho.to_train) })}`) : null)));
    }
  });
  return h('div', { class: 'legs' }, bar, h('ol', { class: 'leg-list', 'aria-label': label }, ...items));
}
