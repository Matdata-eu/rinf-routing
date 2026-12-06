// Compare trains on one journey (#181): up to five trains, each one's best plan and level, and
// the rules whose result differs between them (POST /api/journeys/compare). Trains are columns,
// rules rows; a cell opens that train's plan detail. The compared trains go into the link (`cmp`).
import { api, lastMeta, type CompareRequest, type CompareResponse, type Level, type RuleResult, type Train } from '../api/client';
import { journeyToLink } from '../state/journey-link';
import { decodeTrains, encodeTrain, encodeTrains } from '../state/train-link';
import { compareOn, exportsOn, maxCompared, noteCompare, noteExports, MAX_COMPARED as FULL_COMPARED } from '../state/limits';
import { h } from '../ui/dom';
import { busyBox, cancelledBox, problemBox, problemOf } from '../ui/problem';
import { LEVEL_TEXT, levelBadge } from '../ui/levels';
import { km } from '../ui/plan-text';
import type { ScreenDef } from './index';
import { allTrains, currentRequest, currentTitle } from './plan';
import { rich, t } from '../i18n';

export const MAX_COMPARED = FULL_COMPARED;

function download(name: string, text: string, type: string): void {
  const url = URL.createObjectURL(new Blob([text], { type }));
  const a = h('a', { href: url, download: name });
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

const resultText = (r: RuleResult) => t(`result.${r}`);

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
  const label = (id: string) => trains.find((tr) => tr.id === id)?.label ?? id;
  const rows = [
    ['rule_key', 'rule', ...res.trains.map((c) => label(c.train))], // i18n-ok: column keys
    // Data for other tools: stable codes whatever the screen's language (#278); no route = empty.
    ['', 'best_plan_level', ...res.trains.map((c) => c.level ?? '')], // i18n-ok: a stable key
    ['', 'best_plan_length_km', ...res.trains.map((c) => (c.plan ? String(Math.round(c.plan.length_km * 10) / 10) : ''))],
    ...res.rules.map((r) => [r.key, ruleLabel(r.key), ...res.trains.map((c) => r.results[c.train] ?? '')]),
  ];
  return `﻿${rows.map((r) => r.map(cell).join(',')).join('\r\n')}\r\n`;
}

/** The journey's places, as data; "this journey" without them. */
function journeyName(): Node | string {
  const title = currentTitle().replace(/, [^,]+$/, '');
  return title ? h('span', { translate: 'no' }, title) : t('cmp.thisJourney');
}

export const compareScreen: ScreenDef = {
  id: 'compare',
  navAs: 'plans',
  render(panel, { store }) {
    const back = h('a', { href: '#screen=plans', class: 'back' }, t('cmp.back'));
    back.addEventListener('click', (ev) => { ev.preventDefault(); store.set({ screen: 'plans', cmp: store.get().cmp }); });
    const heading = h('h2', { id: 'screen-title', tabindex: '-1' }, t('cmp.title'));
    const body = h('div', { class: 'compare', 'aria-live': 'polite' });
    panel.replaceChildren(back, heading, body);
    let alive = true;

    const req = currentRequest(store.get());
    if (!req) {
      const toPlan = h('a', { href: '#screen=plan' }, t('cmp.planScreen'));
      toPlan.addEventListener('click', (ev) => { ev.preventDefault(); store.set({ screen: 'plan' }); });
      body.replaceChildren(h('p', {}, ...rich('cmp.noJourney', { link: toPlan })));
      return;
    }
    if (!compareOn()) { body.replaceChildren(noteCompare()); return; }
    const main = req.trains[0];

    // The trains to choose from: the journey's, the link's, then saved and example trains.
    const fromLink = store.get().cmp;
    (fromLink ? decodeTrains(fromLink) : Promise.resolve([])).then((linked) => {
      if (!alive) return;
      const pool: Train[] = [];
      const add = (tr: Train) => { if (!pool.some((x) => x.label === tr.label)) pool.push(tr); };
      add(main);
      linked.forEach(add);
      allTrains().forEach(add);
      const picked = new Set(linked.length ? linked.slice(0, maxCompared()).map((tr) => tr.label) : [main.label]);
      if (!picked.size) picked.add(main.label);
      picker(pool, picked, linked.length > 1);
    });

    function picker(pool: Train[], picked: Set<string>, run: boolean) {
      const err = h('div', { class: 'err', id: 'cmp-err' });
      const boxes = pool.map((tr, i) => {
        const box = h('input', { type: 'checkbox', id: `cmp-${i}`, 'aria-describedby': 'cmp-help cmp-err' }) as HTMLInputElement;
        box.checked = picked.has(tr.label);
        box.addEventListener('change', () => { if (box.checked) picked.add(tr.label); else picked.delete(tr.label); limit(); });
        return h('div', { class: 'opt' }, box, h('label', { for: `cmp-${i}` }, h('span', { translate: 'no' }, tr.label), tr.label === main.label ? h('span', { class: 'muted small' }, t('cmp.journeyTrain')) : null));
      });
      const limit = () => {
        const full = picked.size >= maxCompared();
        boxes.forEach((b, i) => { const box = b.querySelector('input')!; box.disabled = full && !picked.has(pool[i].label); });
        count.textContent = t('cmp.count', { n: picked.size, max: maxCompared() });
      };
      const count = h('span', { class: 'muted small' });
      const go = h('button', { type: 'submit', class: 'btn pri' }, t('cmp.go'));
      const form = h('form', { class: 'cmp-pick', novalidate: true },
        h('fieldset', {}, h('legend', { class: 'lbl' }, t('cmp.legend')),
          h('p', { id: 'cmp-help', class: 'help' }, ...rich('cmp.help', { max: maxCompared(), journey: journeyName() })),
          ...boxes, count, maxCompared() < MAX_COMPARED ? noteCompare() : null),
        err, go);
      const result = h('div', { class: 'cmp-result' });
      form.addEventListener('submit', async (ev) => {
        ev.preventDefault();
        const trains = pool.filter((tr) => picked.has(tr.label));
        if (trains.length < 2) { err.textContent = t('cmp.atLeastTwo'); (boxes[0].querySelector('input') as HTMLInputElement).focus(); return; }
        err.textContent = '';
        const cmp = await encodeTrains(trains);
        store.set({ cmp }, { replace: true });
        compare(trains, result);
      });
      body.replaceChildren(form, result);
      limit();
      if (run) compare(pool.filter((tr) => picked.has(tr.label)), result);
    }

    let ctl: AbortController | null = null;
    function compare(trains: Train[], out: HTMLElement) {
      // Distinct ids for the planner; labels stay the user's.
      const sent = trains.map((tr, i) => ({ ...tr, id: `t${i + 1}` }));
      const q: CompareRequest = { ...req!, trains: sent };
      ctl?.abort();
      const mine = ctl = new AbortController();
      const busy = busyBox(t('cmp.comparing', { n: trains.length }), () => mine.abort(), { slowText: t('cmp.slow') });
      out.replaceChildren(busy.el);
      const again = () => compare(trains, out);
      api.compare(q, mine.signal).then((res) => { if (alive && mine === ctl) out.replaceChildren(matrix(res, sent)); }, (e: unknown) => {
        if (!alive || mine !== ctl) return;
        const p = problemOf(e, { doing: t('cmp.doing'), notYet: t('cmp.notYet'), status: { 404: t('cmp.notYet'), 422: t('cmp.refused') } });
        out.replaceChildren(p ? problemBox(p, again) : cancelledBox(t('cmp.comparison'), again));
      }).finally(() => busy.stop());
    }

    /** Opens a train's best plan on Plan detail: that train becomes the journey's train. */
    async function open(tr: Train, planId: string) {
      const packed = await encodeTrain(tr).catch(() => '');
      const link = journeyToLink({ ...req!, trains: [tr] }, packed);
      store.set({ screen: 'detail', plan: planId, ...link });
    }

    function matrix(res: CompareResponse, trains: Train[]): HTMLElement {
      const byId = new Map(trains.map((tr) => [tr.id, tr]));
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
      const csv = h('button', { type: 'button', class: 'btn small' }, t('cmp.csv'));
      csv.addEventListener('click', () => download('train-comparison.csv', compareCsv(res, trains), 'text/csv;charset=utf-8'));
      return h('div', {},
        h('div', { class: 'cmp-scroll', tabindex: '0', role: 'region', 'aria-label': t('cmp.scroll') },
          h('table', { class: 'cmp-table' },
            h('caption', {}, rules.length ? t('cmp.differ', { n: rules.length }) : t('cmp.same')),
            h('thead', {}, h('tr', {}, h('th', { scope: 'col' }, t('cmp.rule')), ...cols.map((c) => h('th', { scope: 'col', translate: 'no' }, byId.get(c.train)?.label ?? c.train)))),
            h('tbody', {},
              h('tr', { class: 'cmp-best' }, h('th', { scope: 'row' }, t('cmp.best')), ...cols.map((c) => {
                const name = byId.get(c.train)?.label ?? c.train;
                return h('td', {}, c.level && c.plan
                  ? cellButton(c, [levelBadge(c.level, { short: true }), h('span', { class: 'muted small' }, ` ${t('unit.km', { km: km(c.plan.length_km) })}`)], t('cmp.bestLabel', { train: name, level: c.level, label: LEVEL_TEXT[c.level].short, km: km(c.plan.length_km) }))
                  : h('span', { class: 'muted' }, t('cmp.noRoute')));
              })),
              ...rules.map((r) => h('tr', {}, h('th', { scope: 'row', translate: 'no' }, ruleLabel(r.key)), ...cols.map((c) => {
                const result = r.results[c.train] ?? 'pass';
                const lv = cellLevel(r.key, result);
                const name = byId.get(c.train)?.label ?? c.train;
                const content = [lv ? levelBadge(lv, { short: true }) : h('span', { class: 'cmp-na' }, '–'), h('span', { class: 'cmp-text' }, resultText(result))];
                const label = { rule: ruleLabel(r.key), train: name, result: resultText(result) };
                return h('td', { class: lv ? `cmp-lv-${lv}` : 'cmp-na-cell' }, cellButton(c, content, lv ? t('cmp.cellLabelLevel', { ...label, level: lv }) : t('cmp.cellLabel', label)));
              }))),
            ))),
        h('p', { class: 'muted small' }, t('cmp.note')),
        exportsOn() ? h('div', { class: 'row' }, csv) : noteExports(),
      );
    }

    return () => { alive = false; ctl?.abort(); };
  },
};
