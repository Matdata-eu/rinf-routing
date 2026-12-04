// How the five outcome levels look (ADR 0004, plan "The five levels on screen"). Colour is
// never the only carrier: every level has an icon and a line style too.
import type { Level } from '../api/types';
import { h } from './dom';

export const LEVELS: Record<Level, { label: string; colour: string; icon: string; dash?: number[] }> = {
  A: { label: 'Compatible', colour: '#1a9850', icon: 'check' },
  B: { label: 'No incompatibility found, data missing', colour: '#6b8aa8', icon: 'question', dash: [2, 2] },
  C: { label: 'Operational rules not respected', colour: '#e6b800', icon: 'clock' },
  D: { label: 'Exceptional transport may be possible', colour: '#f46d43', icon: 'warning' },
  E: { label: 'Not compatible', colour: '#d73027', icon: 'stop' },
};

export const LEVEL_ORDER: Level[] = ['A', 'B', 'C', 'D', 'E'];

/** Short labels for chips, and the help text that explains each level (UI mockups, common.py). */
export const LEVEL_TEXT: Record<Level, { short: string; help: string; bg: string; ink: string }> = {
  A: { short: 'Compatible', bg: '#e3f4ea', ink: '#0e5c30', help: 'Every rule passes: the train fits the track and its operational rules.' },
  B: { short: 'Data missing', bg: '#e8eef4', ink: '#34506b', help: 'Nothing fails, but RINF or the train lacks a value for at least one rule. Check those values before you rely on the plan.' },
  C: { short: 'Operational', bg: '#fbf3cc', ink: '#5c4700', help: 'The train fits the track, but breaks an operational rule such as train length or speed. Planning it differently may solve it.' },
  D: { short: 'Exceptional transport', bg: '#fde6dc', ink: '#8f3412', help: 'A technical rule fails that the infrastructure manager may waive, for example a gauging profile. Ask for an exceptional transport.' },
  E: { short: 'Not compatible', bg: '#fbe0de', ink: '#8c1a14', help: 'A technical rule fails that cannot be waived, such as track gauge or train protection. Another route or another train is needed.' },
};

/** 16 × 16 icon paths, stroked. */
export const LEVEL_ICON: Record<Level, string> = {
  A: 'M3.5 8.5l3 3 6-7',
  B: 'M6 6a2 2 0 1 1 2.8 1.8c-.5.2-.8.6-.8 1.2V10M8 12.6v.2',
  C: 'M8 2.8a5.2 5.2 0 1 0 0 10.4A5.2 5.2 0 0 0 8 2.8zM8 5v3.2l2.2 1.4',
  D: 'M8 2.5l6 10.5H2zM8 7v2.8M8 11.4v.2',
  E: 'M5.6 2h4.8L14 5.6v4.8L10.4 14H5.6L2 10.4V5.6zM6 6l4 4M10 6l-4 4',
};

const SVG = 'http://www.w3.org/2000/svg';
export function levelIcon(l: Level, size = 15): SVGSVGElement {
  const svg = document.createElementNS(SVG, 'svg');
  svg.setAttribute('viewBox', '0 0 16 16');
  svg.setAttribute('width', String(size));
  svg.setAttribute('height', String(size));
  svg.setAttribute('aria-hidden', 'true');
  const p = document.createElementNS(SVG, 'path');
  for (const [k, v] of Object.entries({ d: LEVEL_ICON[l], fill: 'none', stroke: 'currentColor', 'stroke-width': '1.8', 'stroke-linecap': 'round', 'stroke-linejoin': 'round' })) p.setAttribute(k, v);
  svg.append(p);
  return svg;
}

/** The level chip: icon, letter and words, never colour alone. */
export function levelBadge(l: Level, { short = false } = {}): HTMLElement {
  const t = LEVEL_TEXT[l];
  const el = h('span', { class: 'lv-badge', style: `background:${t.bg};color:${t.ink}`, title: LEVELS[l].label }, `${l} · ${short ? t.short : LEVELS[l].label}`);
  el.prepend(levelIcon(l));
  return el;
}

/** Line sample, letter and label for each level, with the help text in a disclosure. */
export function levelLegend(): HTMLElement {
  return h('div', { class: 'lv-legend' },
    ...LEVEL_ORDER.map((l) => {
      const svg = document.createElementNS(SVG, 'svg');
      svg.setAttribute('width', '26');
      svg.setAttribute('height', '8');
      svg.setAttribute('aria-hidden', 'true');
      const line = document.createElementNS(SVG, 'line');
      for (const [k, v] of Object.entries({ x1: '1', y1: '4', x2: '25', y2: '4', stroke: LEVELS[l].colour, 'stroke-width': '5', 'stroke-linecap': 'round' })) line.setAttribute(k, v);
      if (LEVELS[l].dash) line.setAttribute('stroke-dasharray', '5 3');
      svg.append(line);
      const row = h('details', {}, h('summary', {}, svg, levelIcon(l, 13), h('b', {}, l), ` ${LEVELS[l].label}`), h('p', {}, LEVEL_TEXT[l].help));
      return row;
    }),
  );
}
