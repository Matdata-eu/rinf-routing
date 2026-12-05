// Compare trains on one journey (#181): up to five trains, each one's best plan and level, and
// the rules whose result differs between them (POST /api/journeys/compare). Trains are columns,
// rules rows; a cell opens that train's plan detail. The compared trains go into the link (`cmp`).
import { api, lastMeta, type CompareRequest, type CompareResponse, type Level, type RuleResult, type Train } from '../api/client';
import { journeyToLink } from '../state/journey-link';
import { decodeTrains, encodeTrain, encodeTrains } from '../state/train-link';
import { h } from '../ui/dom';
import { busyBox, cancelledBox, problemBox, problemOf } from '../ui/problem';
import { LEVEL_TEXT, levelBadge } from '../ui/levels';
import { km } from '../ui/plan-text';
import type { ScreenDef } from './index';
import { allTrains, currentRequest, currentTitle } from './plan';

export const MAX_COMPARED = 5;

function download(name: string, text: string, type: string): void {
  const url = URL.createObjectURL(new Blob([text], { type }));
  const a = h('a', { href: url, download: name });
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

const RESULT_TEXT: Record<RuleResult, string> = { pass: 'Passes', fail: 'Fails', unknown: 'No value in RINF', not_checked: 'Train has no value', not_applicable: 'Does not apply' };

/** The level a rule's result sets for a train, as a finding would (ADR 0004); null: does not apply. */
function cellLevel(key: string, r: RuleResult): Level | null {
  if (r === 'pass') return 'A';
  if (r === 'not_applicable') return null;
  if (r !== 'fail') return 'B';
  const rule = lastMeta()?.rules.find((x) => x.key === key);
  return rule?.category === 'operational' ? 'C' : rule?.derogable ? 'D' : 'E';
}
const ruleLabel = (key: string) => lastMeta()?.rules.find((x) => x.key === key)?.label ?? key;
const ORDER: (Level | null)[] = ['E', 'D', 'C', 'B', 'A', null];

/** One CSV of the matrix: a row per rule, a column per train, plus the best plan's level. */
export function compareCsv(res: CompareResponse, trains: Train[]): string {
  const cell = (v: string) => (/[",\r\n]/.test(v) ? `"${v.replaceAll('"', '""')}"` : /^[=+\-@\t\r]/.test(v) ? `'${v}` : v);
  const label = (id: string) => trains.find((t) => t.id === id)?.label ?? id;
  const rows = [
    ['rule_key', 'rule', ...res.trains.map((t) => label(t.train))],
    ['', 'Best plan level', ...res.trains.map((t) => t.level ?? 'no route')],
    ['', 'Best plan length km', ...res.trains.map((t) => (t.plan ? String(Math.round(t.plan.length_km * 10) / 10) : ''))],
    ...res.rules.map((r) => [r.key, ruleLabel(r.key), ...res.trains.map((t) => r.results[t.train] ?? '')]),
  ];
  return `﻿${rows.map((r) => r.map(cell).join(',')).join('\r\n')}\r\n`;
}

export const compareScreen: ScreenDef = {
  id: 'compare',
  label: 'Compare trains',
  navAs: 'plans',
  render(panel, { store }) {
    const back = h('a', { href: '#screen=plans', class: 'back' }, '← Plans');
    back.addEventListener('click', (ev) => { ev.preventDefault(); store.set({ screen: 'plans', cmp: store.get().cmp }); });
    const heading = h('h2', { id: 'screen-title', tabindex: '-1' }, 'Compare trains');
    const body = h('div', { class: 'compare', 'aria-live': 'polite' });
    panel.replaceChildren(back, heading, body);
    let alive = true;

    const req = currentRequest(store.get());
    if (!req) {
      const toPlan = h('a', { href: '#screen=plan' }, 'Plan screen');
      toPlan.addEventListener('click', (ev) => { ev.preventDefault(); store.set({ screen: 'plan' }); });
      body.replaceChildren(h('p', {}, 'No journey asked yet. Say where from, where to and with which train on the ', toPlan, '.'));
      return;
    }
    const main = req.trains[0];

    // The trains to choose from: the journey's, the link's, then saved and example trains.
    const fromLink = store.get().cmp;
    (fromLink ? decodeTrains(fromLink) : Promise.resolve([])).then((linked) => {
      if (!alive) return;
      const pool: Train[] = [];
      const add = (t: Train) => { if (!pool.some((x) => x.label === t.label)) pool.push(t); };
      add(main);
      linked.forEach(add);
      allTrains().forEach(add);
      const picked = new Set(linked.length ? linked.map((t) => t.label) : [main.label]);
      if (!picked.size) picked.add(main.label);
      picker(pool, picked, linked.length > 1);
    });

    function picker(pool: Train[], picked: Set<string>, run: boolean) {
      const err = h('div', { class: 'err', id: 'cmp-err' });
      const boxes = pool.map((t, i) => {
        const box = h('input', { type: 'checkbox', id: `cmp-${i}`, 'aria-describedby': 'cmp-help cmp-err' }) as HTMLInputElement;
        box.checked = picked.has(t.label);
        box.addEventListener('change', () => { if (box.checked) picked.add(t.label); else picked.delete(t.label); limit(); });
        return h('div', { class: 'opt' }, box, h('label', { for: `cmp-${i}` }, t.label, t.label === main.label ? h('span', { class: 'muted small' }, ' (this journey’s train)') : null));
      });
      const limit = () => {
        const full = picked.size >= MAX_COMPARED;
        boxes.forEach((b, i) => { const box = b.querySelector('input')!; box.disabled = full && !picked.has(pool[i].label); });
        count.textContent = `${picked.size} of at most ${MAX_COMPARED} chosen.`;
      };
      const count = h('span', { class: 'muted small' });
      const go = h('button', { type: 'submit', class: 'btn pri' }, 'Compare');
      const form = h('form', { class: 'cmp-pick', novalidate: true },
        h('fieldset', {}, h('legend', { class: 'lbl' }, 'Trains to compare'),
          h('p', { id: 'cmp-help', class: 'help' }, `Up to ${MAX_COMPARED} trains on ${currentTitle().replace(/, [^,]+$/, '') || 'this journey'}.`),
          ...boxes, count),
        err, go);
      const result = h('div', { class: 'cmp-result' });
      form.addEventListener('submit', async (ev) => {
        ev.preventDefault();
        const trains = pool.filter((t) => picked.has(t.label));
        if (trains.length < 2) { err.textContent = 'Choose at least two trains.'; (boxes[0].querySelector('input') as HTMLInputElement).focus(); return; }
        err.textContent = '';
        const cmp = await encodeTrains(trains);
        store.set({ cmp }, { replace: true });
        compare(trains, result);
      });
      body.replaceChildren(form, result);
      limit();
      if (run) compare(pool.filter((t) => picked.has(t.label)), result);
    }

    let ctl: AbortController | null = null;
    function compare(trains: Train[], out: HTMLElement) {
      // Distinct ids for the planner; labels stay the user's.
      const sent = trains.map((t, i) => ({ ...t, id: `t${i + 1}` }));
      const q: CompareRequest = { ...req!, trains: sent };
      ctl?.abort();
      const mine = ctl = new AbortController();
      const busy = busyBox(`Comparing ${trains.length} trains`, () => mine.abort(), { slowText: 'Each train is checked along the whole journey.' });
      out.replaceChildren(busy.el);
      const again = () => compare(trains, out);
      api.compare(q, mine.signal).then((res) => { if (alive && mine === ctl) out.replaceChildren(matrix(res, sent)); }, (e: unknown) => {
        if (!alive || mine !== ctl) return;
        const p = problemOf(e, { doing: 'compare the trains', notYet: 'The planner cannot compare trains yet.', status: { 404: 'The planner cannot compare trains yet.', 422: 'The planner did not accept these trains on this journey.' } });
        out.replaceChildren(p ? problemBox(p, again) : cancelledBox('Comparison', again));
      }).finally(() => busy.stop());
    }

    /** Opens a train's best plan on Plan detail: that train becomes the journey's train. */
    async function open(t: Train, planId: string) {
      const packed = await encodeTrain(t).catch(() => '');
      const link = journeyToLink({ ...req!, trains: [t] }, packed);
      store.set({ screen: 'detail', plan: planId, ...link });
    }

    function matrix(res: CompareResponse, trains: Train[]): HTMLElement {
      const byId = new Map(trains.map((t) => [t.id, t]));
      const cols = res.trains;
      const worst = (r: CompareResponse['rules'][number]) => Math.min(...cols.map((c) => ORDER.indexOf(cellLevel(r.key, r.results[c.train] ?? 'pass'))));
      const rules = res.rules.slice().sort((a, b) => worst(a) - worst(b));
      const cellButton = (c: CompareResponse['trains'][number], content: (Node | string)[], label: string) => {
        if (!c.plan) return h('span', {}, ...content);
        // The name starts with what the cell shows, so speech input can say it (WCAG 2.5.3).
        const shown = content.map((n) => (typeof n === 'string' ? n : n.textContent ?? '')).join('').replace(/\s+/g, ' ').trim();
        const b = h('button', { type: 'button', class: 'cmp-cell', 'aria-label': `${shown}. ${label}` }, ...content);
        b.addEventListener('click', () => open(byId.get(c.train)!, c.plan!.id));
        return b;
      };
      const csv = h('button', { type: 'button', class: 'btn small' }, 'Download CSV');
      csv.addEventListener('click', () => download('train-comparison.csv', compareCsv(res, trains), 'text/csv;charset=utf-8'));
      return h('div', {},
        h('div', { class: 'cmp-scroll', tabindex: '0', role: 'region', 'aria-label': 'Comparison, scrolls sideways' },
          h('table', { class: 'cmp-table' },
            h('caption', {}, rules.length ? `${rules.length} rule${rules.length === 1 ? '' : 's'} differ between the trains` : 'Every rule gives the same result for these trains'),
            h('thead', {}, h('tr', {}, h('th', { scope: 'col' }, 'Rule'), ...cols.map((c) => h('th', { scope: 'col' }, byId.get(c.train)?.label ?? c.train)))),
            h('tbody', {},
              h('tr', { class: 'cmp-best' }, h('th', { scope: 'row' }, 'Best plan'), ...cols.map((c) => {
                const name = byId.get(c.train)?.label ?? c.train;
                return h('td', {}, c.level && c.plan
                  ? cellButton(c, [levelBadge(c.level, { short: true }), h('span', { class: 'muted small' }, ` ${km(c.plan.length_km)} km`)], `${name}: best plan ${c.level}, ${LEVEL_TEXT[c.level].short}, ${km(c.plan.length_km)} km. Open its plan detail`)
                  : h('span', { class: 'muted' }, 'No route'));
              })),
              ...rules.map((r) => h('tr', {}, h('th', { scope: 'row' }, ruleLabel(r.key)), ...cols.map((c) => {
                const result = r.results[c.train] ?? 'pass';
                const lv = cellLevel(r.key, result);
                const name = byId.get(c.train)?.label ?? c.train;
                const content = [lv ? levelBadge(lv, { short: true }) : h('span', { class: 'cmp-na' }, '–'), h('span', { class: 'cmp-text' }, RESULT_TEXT[result])];
                return h('td', { class: lv ? `cmp-lv-${lv}` : 'cmp-na-cell' }, cellButton(c, content, `${ruleLabel(r.key)} for ${name}: ${RESULT_TEXT[result]}${lv ? `, ${lv}` : ''}. Open its plan detail`));
              }))),
            ))),
        h('p', { class: 'muted small' }, 'Each column is the train’s best plan on this journey. Click a cell to see that plan’s findings.'),
        h('div', { class: 'row' }, csv),
      );
    }

    return () => { alive = false; ctl?.abort(); };
  },
};
