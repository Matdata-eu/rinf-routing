// Help (#257): what the app does, the five outcome levels, how routes are found, staged journeys,
// drivers, where the data comes from, and what stays in this browser. Plain English, one section
// per topic, so every screen can link to the part that explains it (`#screen=help&topic=…`).
import { h } from '../ui/dom';
import { levelLegend } from '../ui/levels';
import { openGuide } from '../ui/guide';
import { languageName, languages, language, rich, setLanguage, t, type MessageKey } from '../i18n';
import type { ScreenDef } from './index';

export interface HelpTopic { id: string; title: string; body: () => (Node | string)[] }

const p = (k: MessageKey) => h('p', {}, ...rich(k));
const ul = (...keys: MessageKey[]) => h('ul', {}, ...keys.map((k) => h('li', {}, ...rich(k))));

const BODIES: Record<string, () => (Node | string)[]> = {
  levels: () => [
    p('help.levels.1'), levelLegend(), p('help.levels.2'),
    ul('help.levels.pass', 'help.levels.fail', 'help.levels.noValue', 'help.levels.trainNoValue', 'help.levels.check', 'help.levels.notApplicable'),
    p('help.levels.3'), p('help.levels.4'),
  ],
  search: () => [
    p('help.search.1'),
    h('ol', {}, ...(['help.search.tier1', 'help.search.tier2', 'help.search.tier3', 'help.search.tier4', 'help.search.tier5'] as const).map((k) => h('li', {}, t(k)))),
    p('help.search.2'), p('help.search.3'), p('help.search.4'),
  ],
  staged: () => [
    p('help.staged.1'), ul('help.staged.traction', 'help.staged.transload', 'help.staged.change'),
    p('help.staged.2'), p('help.staged.3'), p('help.staged.4'),
  ],
  drivers: () => [p('help.drivers.1'), p('help.drivers.2'), p('help.drivers.3'), p('help.drivers.4')],
  data: () => [p('help.data.1'), ul('help.data.prod', 'help.data.uat'), p('help.data.2'), p('help.data.3'), p('help.data.4'), p('help.data.5')],
  privacy: () => [p('help.privacy.1'), ul('help.privacy.journey', 'help.privacy.profile', 'help.privacy.drivers', 'help.privacy.link')],
  // The accessibility statement (docs/accessibility.md), in the app since the repository is private (#421).
  accessibility: () => [
    p('help.accessibility.1'),
    ul('help.accessibility.keyboard', 'help.accessibility.contrast', 'help.accessibility.reflow', 'help.accessibility.touch', 'help.accessibility.language'),
    p('help.accessibility.limits'),
    ul('help.accessibility.map', 'help.accessibility.translations'),
    h('p', {}, ...rich('help.accessibility.report', { matdata: h('a', { href: 'https://matdata.eu', target: '_blank', rel: 'noopener' }, 'Matdata') })), // i18n-ok: the company's name
  ],
};

/** The help sections, in order; titles in the language in use. */
export const TOPICS: HelpTopic[] = Object.entries(BODIES).map(([id, body]) => ({
  id,
  get title() { return t(`help.${id}.title` as MessageKey); },
  body,
}));

export const helpTitle = (topic: string) => TOPICS.find((x) => x.id === topic)?.title ?? t('app.help');

/** A small "?" link to a help section, for next to the thing it explains. */
export function helpLink(topic: string, store: { set(p: { screen: 'help'; topic: string }): void }, text = '?'): HTMLElement {
  // A "?" needs a name; link text in words is its own name (WCAG 2.5.3: no label that differs).
  const name: Record<string, string> = text === '?' ? { 'aria-label': t('app.helpAbout', { topic: helpTitle(topic) }) } : {};
  const a = h('a', { href: `#screen=help&topic=${topic}`, class: text === '?' ? 'help-link' : '', title: t('app.helpAbout', { topic: helpTitle(topic) }), ...name }, text);
  a.addEventListener('click', (ev) => { ev.preventDefault(); store.set({ screen: 'help', topic }); });
  return a;
}

/** The language picker: every language offered, each named in itself; picking one draws the app
 *  again in it. Shown here always, and at the top when there is more than one language. */
export function languagePicker(): HTMLElement {
  const id = `lang-${Math.random().toString(36).slice(2, 7)}`;
  const sel = h('select', { id, class: 'lang-select', translate: 'no' }, ...languages().map((c) => h('option', { value: c, lang: c, selected: c === language() }, languageName(c)))) as HTMLSelectElement;
  sel.addEventListener('change', () => setLanguage(sel.value));
  return h('div', { class: 'lang-pick', title: t('help.languageHint') }, h('label', { for: id }, t('app.language')), sel);
}

export const helpScreen: ScreenDef = {
  id: 'help',
  render(panel, { store }) {
    const heading = h('h2', { id: 'screen-title', tabindex: '-1' }, t('help.title'));
    const guide = h('button', { type: 'button', class: 'btn small' }, t('help.showGuide'));
    guide.addEventListener('click', () => {
      // Help is a dialog of its own (shell.ts): the guide takes its place.
      document.querySelector<HTMLDialogElement>('dialog.screen-dialog[open]')?.close();
      openGuide(store);
    });
    const toc = h('nav', { 'aria-label': t('help.topics'), class: 'help-toc' }, h('ul', {}, ...TOPICS.map((x) => {
      const a = h('a', { href: `#screen=help&topic=${x.id}` }, x.title);
      a.addEventListener('click', (ev) => { ev.preventDefault(); store.set({ screen: 'help', topic: x.id }, { replace: true }); if (store.get().topic === x.id) show(x.id); });
      return h('li', {}, a);
    })));
    const sections = TOPICS.map((x) => h('section', { id: `help-${x.id}`, class: 'help-section', 'aria-labelledby': `help-${x.id}-title` },
      h('h3', { id: `help-${x.id}-title`, tabindex: '-1' }, x.title), ...x.body()));
    panel.replaceChildren(heading,
      p('help.intro'),
      h('div', { class: 'row' }, guide, languagePicker()), toc, ...sections);
    function show(id: string) {
      const el = document.getElementById(`help-${id}-title`);
      if (!el) return;
      el.scrollIntoView({ block: 'start' });
      el.focus({ preventScroll: true });
    }
    const topic = store.get().topic;
    if (topic) requestAnimationFrame(() => show(topic));
    // A "?" or a link to another topic while help is open moves to that section.
    return store.subscribe((s, prev) => { if (s.screen === 'help' && s.topic && s.topic !== prev.topic) show(s.topic); });
  },
};
