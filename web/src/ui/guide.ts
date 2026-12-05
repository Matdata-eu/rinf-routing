// The first-run guide (#257): three short steps (places, train, reading a plan), shown once on the
// first visit and reopened from Help. Closing it, at any step, counts as seen.
import type { LinkStore } from '../state/url';
import { h } from './dom';
import { levelLegend } from './levels';

const SEEN = 'rr.guideSeen';

export const guideSeen = () => { try { return localStorage.getItem(SEEN) === '1'; } catch { return true; } };
const markSeen = () => { try { localStorage.setItem(SEEN, '1'); } catch { /* private mode: it shows again next time */ } };

const STEPS: { title: string; body: () => (Node | string)[] }[] = [
  {
    title: 'Where from, where to',
    body: () => [
      h('p', {}, 'Type a station name or its code in From and To, or click the map. Via and avoid places are optional.'),
      h('p', {}, 'The data comes from RINF, the EU register of railway infrastructure. PROD is the published data, UAT ERA\'s test data; the switch is at the top.'),
    ],
  },
  {
    title: 'With which train',
    body: () => [
      h('p', {}, 'Pick one of your trains, or an example. Build your own on the Trains screen: look vehicles up in ERATV or type their values, then put them together.'),
      h('p', {}, 'Your trains stay in this browser. The planner checks them, and does not keep them.'),
    ],
  },
  {
    title: 'Reading a plan',
    body: () => [
      h('p', {}, 'Each plan gets a level from A to E: how well the train fits every track on the way. The map colours each section the same way.'),
      levelLegend(),
      h('p', {}, 'Open "Why?" on a plan to see each finding, where it is, and what would help. Help, at the top, explains more.'),
    ],
  },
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
    const back = h('button', { type: 'button', class: 'btn' }, 'Back') as HTMLButtonElement;
    back.disabled = step === 0;
    back.addEventListener('click', () => { step -= 1; draw(); });
    const last = step === STEPS.length - 1;
    const next = h('button', { type: 'button', class: 'btn pri' }, last ? 'Start planning' : 'Next');
    next.addEventListener('click', () => { if (last) { close(); store.set({ screen: 'plan' }); } else { step += 1; draw(); } });
    const x = h('button', { type: 'button', class: 'btn small guide-close', 'aria-label': 'Close the guide' }, '✕');
    x.addEventListener('click', close);
    d.replaceChildren(
      h('div', { class: 'guide-head' }, h('p', { class: 'muted small' }, `Step ${step + 1} of ${STEPS.length}`), x),
      h('h2', { id: 'guide-title', tabindex: '-1' }, s.title),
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
