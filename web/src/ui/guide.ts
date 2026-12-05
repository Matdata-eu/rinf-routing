// The first-run guide (#257): three short steps (places, train, reading a plan), shown once on the
// first visit and reopened from Help. Closing it, at any step, counts as seen.
import type { LinkStore } from '../state/url';
import { h } from './dom';
import { levelLegend } from './levels';
import { t, type MessageKey } from '../i18n';

const SEEN = 'rr.guideSeen';

export const guideSeen = () => { try { return localStorage.getItem(SEEN) === '1'; } catch { return true; } };
const markSeen = () => { try { localStorage.setItem(SEEN, '1'); } catch { /* private mode: it shows again next time */ } };

const P = (k: MessageKey) => h('p', {}, t(k));
const STEPS: { title: MessageKey; body: () => (Node | string)[] }[] = [
  { title: 'guide.places.title', body: () => [P('guide.places.1'), P('guide.places.2')] },
  { title: 'guide.train.title', body: () => [P('guide.train.1'), P('guide.train.2')] },
  { title: 'guide.plan.title', body: () => [P('guide.plan.1'), levelLegend(), P('guide.plan.2')] },
];

let dlg: HTMLDialogElement | null = null;

export function openGuide(store: LinkStore, start = 0) {
  dlg?.remove();
  const d = dlg = h('dialog', { class: 'guide', 'aria-labelledby': 'guide-title' }) as HTMLDialogElement;
  let step = start;
  const close = () => { markSeen(); d.close(); d.remove(); if (dlg === d) dlg = null; };
  d.addEventListener('cancel', (ev) => { ev.preventDefault(); close(); });
  const draw = () => {
    const s = STEPS[step];
    const back = h('button', { type: 'button', class: 'btn' }, t('guide.back')) as HTMLButtonElement;
    back.disabled = step === 0;
    back.addEventListener('click', () => { step -= 1; draw(); });
    const last = step === STEPS.length - 1;
    const next = h('button', { type: 'button', class: 'btn pri' }, last ? t('guide.start') : t('guide.next'));
    next.addEventListener('click', () => { if (last) { close(); store.set({ screen: 'plan' }); } else { step += 1; draw(); } });
    const x = h('button', { type: 'button', class: 'btn small guide-close', 'aria-label': t('guide.close') }, '✕');
    x.addEventListener('click', close);
    d.replaceChildren(
      h('div', { class: 'guide-head' }, h('p', { class: 'muted small' }, t('guide.step', { n: step + 1, total: STEPS.length })), x),
      h('h2', { id: 'guide-title', tabindex: '-1' }, t(s.title)),
      ...s.body(),
      h('div', { class: 'row guide-nav' }, back, next));
    (d.querySelector('#guide-title') as HTMLElement).focus();
  };
  document.body.append(d);
  d.showModal();
  draw();
}

/** On the first visit, once the app has drawn: the guide, unless it was seen before. Someone who
 * opens a shared link to a plan or a train sees what was shared first; the guide waits for the
 * planning screen. */
export function guideOnFirstVisit(store: LinkStore) {
  if (!guideSeen() && store.get().screen === 'plan') openGuide(store);
}
