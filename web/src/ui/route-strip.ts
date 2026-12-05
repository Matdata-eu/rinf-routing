// The strip along the route (UI mockups, Plan detail; #133): the chosen plan's segments from
// start to end, scaled by distance and coloured by outcome level with the route line's outline
// (#68), places as ticks and countries above. Pointing at or focusing a segment marks it on the
// map and shows its findings; Enter or a click zooms there. One tab stop, arrow keys move.
import type { Level, Plan, Segment } from '../api/types';
import { h } from './dom';
import { LEVEL_TEXT, LEVELS } from './levels';
import { km } from './plan-text';

export interface StripOptions {
  /** A segment shown (pointer or focus): mark it; `zoom` when the user picked it. Null: none. */
  onShow(s: Segment | null, zoom: boolean): void;
  /** What to say about a segment, given the one before it. */
  info(s: Segment, prev: Segment | null): HTMLElement;
}

const pct = (x: number, total: number) => `${((x / total) * 100).toFixed(3)}%`;
const placeOf = (s: Segment) => (s.from_place && s.to_place ? `${s.from_place} – ${s.to_place}` : `Segment ${s.index + 1}`);

export function routeStrip(plan: Plan, opts: StripOptions): HTMLElement {
  const segs = plan.legs.flatMap((l) => l.segments).slice().sort((a, b) => a.from_km - b.from_km);
  const start = segs[0]?.from_km ?? 0;
  const total = Math.max((segs.at(-1)?.to_km ?? plan.length_km) - start, 0.001);
  let current = Math.max(0, segs.findIndex((s) => s.level === plan.level && s.level !== 'A'));
  const info = h('div', { class: 'strip-info', 'aria-live': 'polite' });

  // Countries above the bar, merged where consecutive segments share one.
  const countries: { c: string; from: number; to: number }[] = [];
  for (const s of segs) {
    const last = countries.at(-1);
    if (last && last.c === (s.country ?? '')) last.to = s.to_km;
    else countries.push({ c: s.country ?? '', from: s.from_km, to: s.to_km });
  }

  const buttons = segs.map((s, i) => {
    const lv = LEVELS[s.level];
    const n = s.findings?.length ?? 0;
    const b = h('button', {
      type: 'button', class: `strip-seg lv-${s.level}`, 'data-index': String(i), tabindex: i === current ? '0' : '-1',
      style: `left:${pct(s.from_km - start, total)};width:${pct(s.to_km - s.from_km, total)};--seg:${lv.colour};--seg-edge:${lv.edge}`,
      'aria-label': `${placeOf(s)}, km ${km(s.from_km)} to ${km(s.to_km)}: ${s.level}, ${LEVEL_TEXT[s.level as Level].short}${n ? `, ${n} finding${n === 1 ? '' : 's'}` : ''}`,
      'aria-current': i === current ? 'true' : 'false',
    });
    b.addEventListener('mouseenter', () => show(i, false));
    b.addEventListener('focus', () => show(i, false));
    b.addEventListener('click', () => show(i, true));
    b.addEventListener('keydown', (ev) => {
      const step = { ArrowRight: 1, ArrowLeft: -1, Home: -segs.length, End: segs.length }[ev.key];
      if (step === undefined) return;
      ev.preventDefault();
      const j = Math.min(segs.length - 1, Math.max(0, i + step));
      buttons[j].focus();
    });
    return b;
  });

  function show(i: number, zoom: boolean) {
    current = i;
    buttons.forEach((b, j) => { b.tabIndex = j === i ? 0 : -1; b.setAttribute('aria-current', String(j === i)); });
    info.replaceChildren(opts.info(segs[i], segs[i - 1] ?? null));
    opts.onShow(segs[i], zoom);
  }

  // Places as ticks; a label only where it does not run into the previous one.
  const places: { at: number; name: string }[] = [];
  for (const s of segs) {
    if (s.from_place && !places.some((p) => p.at === s.from_km)) places.push({ at: s.from_km, name: s.from_place });
  }
  const last = segs.at(-1);
  if (last?.to_place) places.push({ at: last.to_km, name: last.to_place });
  // Labels from the start; the end always has one, so a label too close before it gives way.
  const xs = places.map((p) => (p.at - start) / total);
  const labelled = new Set<number>();
  let lastLabel = -Infinity;
  xs.forEach((x, i) => { if (x - lastLabel > 0.09) { labelled.add(i); lastLabel = x; } });
  const end = xs.length - 1;
  if (end > 0 && !labelled.has(end)) {
    const prev = [...labelled].filter((i) => xs[end] - xs[i] <= 0.09);
    prev.filter((i) => i !== 0).forEach((i) => labelled.delete(i));
    labelled.add(end);
  }
  const ticks = places.map((p, i) => {
    const x = xs[i];
    return h('span', { class: `tick${x === 1 ? ' end' : x === 0 ? ' start' : ''}`, style: `left:${pct(p.at - start, total)}` }, labelled.has(i) ? h('span', { class: 'tick-label' }, p.name) : null);
  });

  const root = h('section', { class: 'route-strip', 'aria-labelledby': 'strip-title' },
    h('div', { class: 'strip-head' },
      h('h3', { id: 'strip-title' }, 'Along the route'),
      h('span', { class: 'muted small' }, `km ${km(start)} to ${km(start + total)} · arrow keys move, Enter zooms`)),
    h('div', { class: 'strip-countries', 'aria-hidden': 'true' }, ...countries.map((c) => h('span', { style: `left:${pct(c.from - start, total)};width:${pct(c.to - c.from, total)}` }, c.c))),
    h('div', { class: 'strip-bar', role: 'group', 'aria-label': `${segs.length} segments, start to end` }, ...buttons),
    h('div', { class: 'strip-ticks', 'aria-hidden': 'true' }, ...ticks),
    info,
  );
  root.addEventListener('mouseleave', () => { if (!root.contains(document.activeElement)) opts.onShow(null, false); });
  if (segs.length) info.replaceChildren(opts.info(segs[current], segs[current - 1] ?? null));
  return root;
}
