// The journey's date (#94): today by default, any past or future date allowed, and the dates on
// which RINF data changes (elements start or end) as one-click choices. The change dates come from
// GET /api/datasets/{env}/change-dates; while the planner has no such endpoint the choices are left
// out and the field still works.
import { api } from '../api/client';
import { h } from './dom';

export interface ChangeDate { date: string; starts?: number; ends?: number }

const ISO = /^\d{4}-\d{2}-\d{2}$/;
const today = () => new Date().toISOString().slice(0, 10);
/** "1 Mar 2027" for an ISO date, read in UTC so the day never shifts. */
export const dayText = (iso: string) => new Date(`${iso}T00:00:00Z`).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric', timeZone: 'UTC' });

/** Accepts `{dates: [{date, starts, ends}]}`, a bare list of those, or a list of ISO strings. */
export function readChangeDates(body: unknown): ChangeDate[] {
  const list = Array.isArray(body) ? body : body && typeof body === 'object' && Array.isArray((body as { dates?: unknown }).dates) ? (body as { dates: unknown[] }).dates : [];
  const out = list.map((x): ChangeDate | null => {
    if (typeof x === 'string') return ISO.test(x) ? { date: x } : null;
    if (x && typeof x === 'object' && typeof (x as ChangeDate).date === 'string' && ISO.test((x as ChangeDate).date)) {
      const c = x as ChangeDate;
      return { date: c.date, ...(typeof c.starts === 'number' ? { starts: c.starts } : {}), ...(typeof c.ends === 'number' ? { ends: c.ends } : {}) };
    }
    return null;
  }).filter((x): x is ChangeDate => !!x && x.date >= today());
  return [...new Map(out.map((c) => [c.date, c])).values()].sort((a, b) => a.date.localeCompare(b.date));
}

const cache = new Map<string, Promise<ChangeDate[]>>();
function changeDates(env: string): Promise<ChangeDate[]> {
  if (!cache.has(env)) cache.set(env, api.changeDates(env).then(readChangeDates, () => { cache.delete(env); return []; }));
  return cache.get(env)!;
}

const SHOWN = 6;

export function dateField(opts: { value: string; env: string; onChange(v: string): void }) {
  const input = h('input', { id: 'journey-date', class: 'fld', type: 'date', 'aria-describedby': 'journey-date-help journey-date-err' }) as HTMLInputElement;
  input.value = opts.value;
  const err = h('div', { id: 'journey-date-err', class: 'err' });
  const todayBtn = h('button', { type: 'button', class: 'link' }, 'Today');
  const help = h('div', { id: 'journey-date-help', class: 'help' });
  const changes = h('div', { class: 'change-dates' });
  let all = false;
  let dates: ChangeDate[] = [];

  const sayHelp = () => { help.textContent = input.value ? `Plans use the network as RINF says it is on ${dayText(input.value)}.` : 'Plans use the network as it is today. Pick a past or future date to plan on another day.'; };
  const set = (v: string, from?: HTMLElement) => {
    input.value = v;
    err.textContent = '';
    input.removeAttribute('aria-invalid');
    opts.onChange(v);
    sayHelp();
    draw();
    (from && document.contains(from) ? from : input).focus();
  };
  input.addEventListener('change', () => {
    if (input.value && !ISO.test(input.value)) { err.textContent = 'Write the date as year-month-day, for example 2027-03-01.'; input.setAttribute('aria-invalid', 'true'); return; }
    set(input.value, input);
  });
  todayBtn.addEventListener('click', () => set('', todayBtn));

  function draw() {
    if (!dates.length) { changes.replaceChildren(); return; }
    const shown = all ? dates : dates.slice(0, SHOWN);
    const more = dates.length > SHOWN ? h('button', { type: 'button', class: 'link' }, all ? 'Show fewer' : `Show all ${dates.length}`) : null;
    more?.addEventListener('click', () => { all = !all; draw(); (changes.querySelector('button.link:last-child') as HTMLElement | null)?.focus(); });
    changes.replaceChildren(
      h('div', { class: 'lbl', id: 'change-dates-title' }, 'The data changes on'),
      h('ul', { class: 'chips', 'aria-labelledby': 'change-dates-title' }, ...shown.map((c) => {
        const what = [c.starts ? `${c.starts} element${c.starts === 1 ? '' : 's'} start` : '', c.ends ? `${c.ends} end` : ''].filter(Boolean).join(', ');
        const b = h('button', { type: 'button', class: `chip date-chip${c.date === input.value ? ' on' : ''}`, 'aria-pressed': String(c.date === input.value), title: what || 'RINF data changes on this day' }, dayText(c.date));
        b.addEventListener('click', () => set(c.date, b));
        return h('li', {}, b);
      })),
      ...(more ? [more] : []),
    );
  }

  sayHelp();
  changeDates(opts.env).then((d) => { dates = d; draw(); });

  const el = h('div', { class: 'date' },
    h('div', { class: 'row' }, h('label', { class: 'lbl', for: 'journey-date' }, 'On'), h('span', { class: 'spacer' }), todayBtn),
    input, help, err, changes);
  return { el, input, set: (v: string) => { input.value = v; sayHelp(); draw(); } };
}
