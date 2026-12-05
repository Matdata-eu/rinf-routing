// What a screen says when the planner is slow, down, busy or refuses (#258), worded once for every
// screen so the user always learns what happened and what they can do. Never the raw error: no
// stack, no URL, no request body (it can hold drivers, ADR 0016).
import { isAborted, PlannerError } from '../api/client';
import { h } from './dom';
import { t } from '../i18n';

export interface ProblemContext {
  /** What was being done, as a verb phrase: "compute the journey", "compare the trains". */
  doing: string;
  /** Said when the planner answers 501 (or 404 for an endpoint it does not have yet). */
  notYet?: string;
  /** Messages for statuses that mean something on this screen (404: a place is unknown, 422: ...). */
  status?: Record<number, string>;
}

export interface Problem {
  text: string;
  /** Worth trying again as is (a network failure, 429, 5xx), not when the request must change. */
  retry: boolean;
  /** Seconds to wait before trying again, when the planner said so. */
  wait?: number;
  kind: 'offline' | 'unreachable' | 'busy' | 'rate-limited' | 'not-yet' | 'refused' | 'failed' | 'timeout' | 'not-built' | 'data-down';
}

const offline = () => typeof navigator !== 'undefined' && navigator.onLine === false;
const later = (s?: number) => (s == null ? t('problem.inAMinute') : s <= 1 ? t('problem.now') : s < 90 ? t('problem.inSeconds', { s }) : t('problem.inMinutes', { n: Math.round(s / 60) }));

/** The message and the action for an error. Null for a request the user cancelled. */
export function problemOf(e: unknown, ctx: ProblemContext): Problem | null {
  if (isAborted(e)) return null;
  const st = e instanceof PlannerError ? e.status : 0;
  const special = ctx.status?.[st];
  const doing = ctx.doing;
  if (special) return { text: special, retry: false, kind: 'refused' };
  if (st === 0) {
    return offline()
      ? { text: t('problem.offline', { doing }), retry: true, kind: 'offline' }
      : { text: t('problem.unreachable', { doing }), retry: true, kind: 'unreachable' };
  }
  const wait = e instanceof PlannerError ? e.retryAfter : undefined;
  const reason = e instanceof PlannerError ? e.reason : undefined;
  // The planner says why (#411): each case in its own words, with what to do.
  if (reason === 'not_built') return { text: t('problem.notBuilt', { doing, when: later(wait) }), retry: true, wait, kind: 'not-built' };
  if (reason === 'tripletrail') return { text: t('problem.tripletrail', { doing }), retry: true, wait, kind: 'data-down' };
  if (st === 429) return { text: t('problem.rateLimited', { when: later(wait) }), retry: true, wait, kind: 'rate-limited' };
  if (st === 503) return { text: t('problem.busy', { doing, when: later(wait) }), retry: true, wait, kind: 'busy' };
  if (st === 501) return { text: ctx.notYet ?? t('problem.notYet', { doing }), retry: false, kind: 'not-yet' };
  if (st === 504) return { text: t('problem.timeout', { doing }), retry: true, kind: 'timeout' };
  if (st >= 500) return { text: t('problem.failed', { doing, status: st }), retry: true, kind: 'failed' };
  return { text: t('problem.refused', { doing, status: st }), retry: false, kind: 'refused' };
}

/** An alert with the message, and "Try again" when it makes sense; after a Retry-After the button
 *  waits until then, counting down. `extra` goes after the message (a link to change the request). */
export function problemBox(p: Problem, onRetry?: () => void, extra: (Node | string)[] = []): HTMLElement {
  const box = h('div', { class: 'note err-box', role: 'alert', 'data-problem': p.kind }, h('span', {}, p.text), ...extra);
  if (p.retry && onRetry) {
    const btn = h('button', { type: 'button', class: 'btn small' }, t('common.tryAgain')) as HTMLButtonElement;
    btn.addEventListener('click', onRetry);
    let left = p.wait ?? 0;
    if (left > 1) {
      btn.disabled = true;
      const tick = () => {
        if (!btn.isConnected && left < (p.wait ?? 0)) return; // the box is gone
        if (left <= 0) { btn.disabled = false; btn.textContent = t('common.tryAgain'); return; }
        btn.textContent = t('common.tryAgainIn', { s: left });
        left -= 1;
        setTimeout(tick, 1000);
      };
      tick();
    }
    box.append(h('div', {}, btn));
  }
  return box;
}

/** A long request in progress: what it is doing, for how long, and a Cancel button. Only the
 *  words are in the live region; the seconds are not read out, so a screen reader announces the
 *  request once and the slow note once, not every second (#261 review). */
export function busyBox(text: string, onCancel: () => void, { slowAfter = 3, slowText = '' } = {}): { el: HTMLElement; stop(): void } {
  const started = Date.now();
  const secs = h('span', { 'aria-hidden': 'true' });
  const slow = h('span', {});
  const cancel = h('button', { type: 'button', class: 'btn small' }, t('common.cancel'));
  cancel.addEventListener('click', onCancel);
  const el = h('div', { class: 'loading busy' },
    h('span', { class: 'spinner', 'aria-hidden': 'true' }),
    h('span', { role: 'status' }, h('span', {}, `${text}…`), secs, slow),
    cancel);
  const timer = setInterval(() => {
    const s = Math.round((Date.now() - started) / 1000);
    if (s < slowAfter) return;
    secs.textContent = ` ${t('problem.seconds', { s })}`;
    if (slowText && !slow.textContent) slow.textContent = ` ${slowText}`;
  }, 1000);
  return { el, stop: () => clearInterval(timer) };
}

/** After Cancel: says so and offers to ask again. */
export function cancelledBox(what: string, onRetry: () => void): HTMLElement {
  const again = h('button', { type: 'button', class: 'btn small' }, t('common.askAgain'));
  again.addEventListener('click', onRetry);
  return h('div', { class: 'note', role: 'status', 'data-problem': 'cancelled' }, h('span', {}, `${t('common.cancelled', { what })} `), again);
}
