// What differs from today on a plan for another date (#297, from #294): elements along the plan
// that are new or changed since today, and elements of today's shortest route that are gone on
// that date. The planner sends both lists empty for today, so nothing shows then.
import type { Change, Plan, Segment } from '../api/types';
import { h } from './dom';
import { dayEl, rich, t } from '../i18n';
import type { MessageKey } from '../i18n';

export interface ChangesOptions {
  /** The plan's date, YYYY-MM-DD. */
  date: string | null | undefined;
  /** A link to an element's describe page. */
  element(iri: string): HTMLElement;
  /** The rule's name for a key. */
  rule(key: string): string;
  /** Shows a segment of the plan on the map. */
  show(s: Segment): void;
}

/** The segment a change is on, by leg index and Segment.index. */
export function changeSegment(p: Plan, c: Change): Segment | null {
  if (c.leg == null || c.segment == null) return null;
  return p.legs[c.leg]?.segments.find((s) => s.index === c.segment) ?? null;
}

const RESULTS = ['pass', 'fail', 'unknown', 'not_checked', 'not_applicable'];
const resultText = (r: string | null | undefined) => (!r ? '–' : RESULTS.includes(r) ? t(`result.${r}` as MessageKey) : r);

export function changesPanel(p: Plan, closed: Change[], o: ChangesOptions): HTMLElement | null {
  const changes = p.changes ?? [];
  if (!changes.length && !closed.length) return null;
  const date = o.date ? dayEl(o.date) : t('detail.today');
  const item = (c: Change) => {
    const s = changeSegment(p, c);
    const show = s ? h('button', { type: 'button', class: 'link' }, t('detail.show')) : null;
    show?.addEventListener('click', () => o.show(s!));
    const el = o.element(c.element);
    let what: (Node | string)[];
    if (c.kind === 'new') what = rich('changes.new', { element: el, day: c.valid_from ? dayEl(c.valid_from) : '–' });
    else what = rich('changes.changed', {
      rule: h('b', { translate: 'no' }, c.key ? o.rule(c.key) : '–'), element: el,
      today: h('span', { translate: 'no' }, c.today_value ?? '–'), todayResult: resultText(c.today_result),
      value: h('span', { translate: 'no' }, c.value ?? '–'), result: resultText(c.result),
    });
    return h('li', { class: `change change-${c.kind}` }, ...what, show ? ' ' : null, show);
  };
  return h('section', { class: 'changes', 'aria-labelledby': 'changes-title' },
    h('h3', { id: 'changes-title' }, ...rich('changes.title', { day: date })),
    changes.length
      ? h('ul', { class: 'plain', 'aria-label': t('changes.alongPlan') }, ...changes.map(item))
      : h('p', { class: 'small' }, t('changes.noneAlong')),
    closed.length ? h('div', {},
      h('p', { class: 'small' }, t('changes.closedIntro', { n: closed.length })),
      h('ul', { class: 'plain', 'aria-label': t('changes.closedList') }, ...closed.map((c) => h('li', { class: 'change change-closed' },
        ...rich('changes.closed', { element: o.element(c.element), day: c.valid_until ? dayEl(c.valid_until) : '–' }))))) : null,
  );
}
