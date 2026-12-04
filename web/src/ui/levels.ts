// How the five outcome levels look (ADR 0004, plan "The five levels on screen"). Colour is
// never the only carrier: every level has an icon and a line style too.
import type { Level } from '../api/types';

export const LEVELS: Record<Level, { label: string; colour: string; icon: string; dash?: number[] }> = {
  A: { label: 'Compatible', colour: '#1a9850', icon: 'check' },
  B: { label: 'No incompatibility found, data missing', colour: '#6b8aa8', icon: 'question', dash: [2, 2] },
  C: { label: 'Operational rules not respected', colour: '#e6b800', icon: 'clock' },
  D: { label: 'Exceptional transport may be possible', colour: '#f46d43', icon: 'warning' },
  E: { label: 'Not compatible', colour: '#d73027', icon: 'stop' },
};
