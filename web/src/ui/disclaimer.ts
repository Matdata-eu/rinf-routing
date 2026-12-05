// The disclaimer (#338): shown once on the first visit, to acknowledge, and always on the About
// page. Wording follows RINF Atlas's vehicle check disclaimer (rinf-atlas web/src/disclaimer.ts).
// Acceptance is kept per version of the wording: bump VERSION when the text changes.
import { h } from './dom';
import { rich, t, type MessageKey } from '../i18n';

const KEY = 'rr.disclaimer';
const VERSION = '2026-12-05';
let acceptedNow = false; // when storage is blocked, the acceptance lasts for this visit

const PARAS: MessageKey[] = ['disclaimer.1', 'disclaimer.2', 'disclaimer.3'];

/** The disclaimer's paragraphs, for the dialog and the About page. */
export const disclaimerText = () => PARAS.map((k) => h('p', {}, ...rich(k)));

export function disclaimerAccepted(): boolean {
  if (acceptedNow) return true;
  try { return localStorage.getItem(KEY) === VERSION; } catch { return false; }
}

function accept() {
  acceptedNow = true;
  try { localStorage.setItem(KEY, VERSION); } catch { /* accepted for this visit */ }
}

/** On the first visit: the disclaimer to acknowledge; `then` runs once it is (at once if it was). */
export function disclaimerOnFirstVisit(then: () => void) {
  if (disclaimerAccepted()) { then(); return; }
  const d = h('dialog', { class: 'disclaimer', 'aria-labelledby': 'disclaimer-title' }) as HTMLDialogElement;
  const ok = h('button', { type: 'button', class: 'btn pri' }, t('disclaimer.accept'));
  ok.addEventListener('click', () => { accept(); d.close(); d.remove(); then(); });
  // It has to be acknowledged: Escape does not close it.
  d.addEventListener('cancel', (ev) => ev.preventDefault());
  d.append(h('h2', { id: 'disclaimer-title', tabindex: '-1' }, t('disclaimer.title')), ...disclaimerText(), h('div', { class: 'row' }, ok));
  document.body.append(d);
  d.showModal();
  (d.querySelector('#disclaimer-title') as HTMLElement).focus();
}
