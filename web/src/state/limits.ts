// What this instance offers (#361): /api/meta `limits`. A public demo offers less than the full
// service; without `limits` (or before meta has loaded) everything is on. The planner refuses
// requests past a limit with 403, so the app keeps its requests within them and says why.
import { lastMeta } from '../api/client';
import { h } from '../ui/dom';
import { t } from '../i18n';

/** The most handovers the planner lets a journey ask for; the picker offers 0 to 4. */
export const HANDOVER_CHOICES = 4;
/** The most trains the compare screen takes when the instance sets no lower limit. */
export const MAX_COMPARED = 5;

const limits = () => lastMeta()?.limits ?? null;
export const maxHandovers = () => Math.min(HANDOVER_CHOICES, Math.max(0, limits()?.max_handovers ?? HANDOVER_CHOICES));
export const maxCompared = () => Math.min(MAX_COMPARED, Math.max(0, limits()?.compare_trains ?? MAX_COMPARED));
/** Comparing needs at least two trains. */
export const compareOn = () => maxCompared() >= 2;
export const driversOn = () => limits()?.drivers !== false;
export const exportsOn = () => limits()?.exports !== false;

/** The one-line note that says what the full version has. */
export const limitNote = (text: string, id?: string) => h('p', { class: 'help limit-note', ...(id ? { id } : {}) }, text);
export const noteHandovers = () => limitNote(t('limit.handovers', { n: maxHandovers() }), 'limit-handovers');
export const noteCompare = () => limitNote(compareOn() ? t('limit.compare', { n: maxCompared() }) : t('limit.compareOff'), 'limit-compare');
export const noteDrivers = () => limitNote(t('limit.drivers'), 'limit-drivers');
export const noteExports = () => limitNote(t('limit.exports'), 'limit-exports');
