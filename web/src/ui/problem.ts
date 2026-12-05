// What a screen says when the planner is slow, down, busy or refuses (#258), worded once for every
// screen so the user always learns what happened and what they can do. Never the raw error: no
// stack, no URL, no request body (it can hold drivers, ADR 0016).
import { isAborted, PlannerError } from '../api/client';
import { h } from './dom';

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
  kind: 'offline' | 'unreachable' | 'busy' | 'rate-limited' | 'not-yet' | 'refused' | 'failed' | 'timeout';
}

const offline = () => typeof navigator !== 'undefined' && navigator.onLine === false;
const later = (s?: number) => (s == null ? 'in a minute' : s <= 1 ? 'now' : s < 90 ? `in ${s} seconds` : `in ${Math.round(s / 60)} minutes`);

/** The message and the action for an error. Null for a request the user cancelled. */
export function problemOf(e: unknown, ctx: ProblemContext): Problem | null {
  if (isAborted(e)) return null;
  const st = e instanceof PlannerError ? e.status : 0;
  const special = ctx.status?.[st];
  if (special) return { text: special, retry: false, kind: 'refused' };
  if (st === 0) {
    return offline()
      ? { text: `You are offline, so the planner cannot ${ctx.doing}. Try again when your connection is back.`, retry: true, kind: 'offline' }
      : { text: `The planner cannot be reached, so it cannot ${ctx.doing}. Check your connection, then try again.`, retry: true, kind: 'unreachable' };
  }
  const wait = e instanceof PlannerError ? e.retryAfter : undefined;
  if (st === 429) return { text: `The planner is getting more requests than it can take. Try again ${later(wait)}.`, retry: true, wait, kind: 'rate-limited' };
  if (st === 503) return { text: `The planner is busy or being updated, so it cannot ${ctx.doing} right now. Try again ${later(wait)}.`, retry: true, wait, kind: 'busy' };
  if (st === 501) return { text: ctx.notYet ?? `The planner cannot ${ctx.doing} yet.`, retry: false, kind: 'not-yet' };
  if (st === 504) return { text: `The planner took too long to ${ctx.doing}. Try again, or ask for less at once.`, retry: true, kind: 'timeout' };
  if (st >= 500) return { text: `The planner failed to ${ctx.doing} (error ${st}). Try again; if it keeps failing, the problem is on the planner's side.`, retry: true, kind: 'failed' };
  return { text: `The planner did not accept this request (error ${st}), so it cannot ${ctx.doing}.`, retry: false, kind: 'refused' };
}

/** An alert with the message, and "Try again" when it makes sense; after a Retry-After the button
 *  waits until then, counting down. `extra` goes after the message (a link to change the request). */
export function problemBox(p: Problem, onRetry?: () => void, extra: (Node | string)[] = []): HTMLElement {
  const box = h('div', { class: 'note err-box', role: 'alert', 'data-problem': p.kind }, h('span', {}, p.text), ...extra);
  if (p.retry && onRetry) {
    const btn = h('button', { type: 'button', class: 'btn small' }, 'Try again') as HTMLButtonElement;
    btn.addEventListener('click', onRetry);
    let left = p.wait ?? 0;
    if (left > 1) {
      btn.disabled = true;
      const tick = () => {
        if (!btn.isConnected && left < (p.wait ?? 0)) return; // the box is gone
        if (left <= 0) { btn.disabled = false; btn.textContent = 'Try again'; return; }
        btn.textContent = `Try again in ${left} s`;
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
  const cancel = h('button', { type: 'button', class: 'btn small' }, 'Cancel');
  cancel.addEventListener('click', onCancel);
  const el = h('div', { class: 'loading busy' },
    h('span', { class: 'spinner', 'aria-hidden': 'true' }),
    h('span', { role: 'status' }, h('span', {}, `${text}…`), secs, slow),
    cancel);
  const timer = setInterval(() => {
    const s = Math.round((Date.now() - started) / 1000);
    if (s < slowAfter) return;
    secs.textContent = ` ${s} s.`;
    if (slowText && !slow.textContent) slow.textContent = ` ${slowText}`;
  }, 1000);
  return { el, stop: () => clearInterval(timer) };
}

/** After Cancel: says so and offers to ask again. */
export function cancelledBox(what: string, onRetry: () => void): HTMLElement {
  const again = h('button', { type: 'button', class: 'btn small' }, 'Ask again');
  again.addEventListener('click', onRetry);
  return h('div', { class: 'note', role: 'status', 'data-problem': 'cancelled' }, h('span', {}, `${what} cancelled. `), again);
}
