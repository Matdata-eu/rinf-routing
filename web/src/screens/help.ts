// Help (#257): what the app does, the five outcome levels, how routes are found, staged journeys,
// drivers, where the data comes from, and what stays in this browser. Plain English, one section
// per topic, so every screen can link to the part that explains it (`#screen=help&topic=…`).
import { h } from '../ui/dom';
import { levelLegend } from '../ui/levels';
import { openGuide } from '../ui/guide';
import type { ScreenDef } from './index';

export interface HelpTopic { id: string; title: string; body: () => (Node | string)[] }

const p = (...c: (Node | string)[]) => h('p', {}, ...c);
const ul = (...items: (Node | string)[][]) => h('ul', {}, ...items.map((c) => h('li', {}, ...c)));
const b = (t: string) => h('b', {}, t);

export const TOPICS: HelpTopic[] = [
  {
    id: 'levels',
    title: 'What the five levels mean',
    body: () => [
      p('Every plan, leg and section gets one of five outcome levels. The planner checks each rule of the RINF compatibility checks on each track the route uses, for your train, and the worst result sets the level.'),
      levelLegend(),
      p('A rule result is one of:'),
      ul([b('Passes'), ': the track and the train fit.'],
        [b('Fails'), ': they do not fit. Whether that makes the section C, D or E depends on the rule.'],
        [b('No value in RINF'), ': the track has no value for the rule, so it cannot be checked (B).'],
        [b('Train has no value'), ': your train lacks the value the rule needs (B). Complete it on the Trains screen.'],
        [b('Does not apply'), ': the rule does not concern this train, for example contact wire rules for a diesel train. It never lowers the level.']),
      p('Rules are ', b('technical'), ' (the train physically fits the track) or ', b('operational'), ' (it fits, but needs another length, speed or stop: level C). A failed technical rule is ', b('D'), ' when an infrastructure manager can allow an exception (an exceptional transport) and ', b('E'), ' when it cannot.'),
      p('A route takes the worst level of its sections; a journey with several legs the worst of its legs. Where RINF only has sections of line and no single track, the section takes the best of its tracks, and its findings say "at least one track of this section". A plan always lists all its findings, not only the ones that set its level.'),
    ],
  },
  {
    id: 'search',
    title: 'How routes are found',
    body: () => [
      p('The planner looks for routes five times at once, each time leaving out more of the network:'),
      h('ol', {},
        h('li', {}, 'only tracks where every rule passes (A);'),
        h('li', {}, 'also tracks where data is missing (B);'),
        h('li', {}, 'checking technical rules only (C);'),
        h('li', {}, 'checking only the technical rules without exceptions (D);'),
        h('li', {}, 'the whole network, whatever the train (the shortest route, often E).')),
      p('It keeps up to five different routes, best level first, then fewer handovers, then shorter. The shortest route is always among them, marked ', b('Shortest'), ', so you can see what the compatible routes cost. The levels you accept on the Plan screen decide which plans are shown.'),
      p('When no plan reaches the levels you accept, the Plans screen says why: the places are on networks that do not touch, or a rule cuts the network somewhere. It names the rule and the places, and what would help.'),
      p('Via and avoid places shape the route. A plan says what they cost it: the best route without them, and its level.'),
    ],
  },
  {
    id: 'staged',
    title: 'Changing trains on the way',
    body: () => [
      p('A journey can use more than one train: under ', b('Change trains on the way'), ' on the Plan screen you add your other trains and say which handovers are allowed.'),
      ul([b('Traction change'), ': another locomotive takes the same load. Allowed at known facilities, and, unless you turn it off, at any station or border point, because locomotive changes at borders are routine.'],
        [b('Transloading'), ': the cargo moves to another train, only at a transloading facility, for example where broad and standard gauge meet.'],
        [b('Change of trains'), ': passengers change trains, at any station.']),
      p('The planner only uses the trains you give it. The train builder on the Trains screen can derive them: the same load with each of your other locomotives.'),
      p('A plan that changes trains shows its legs in order, each with its train, and each handover with its place. On the map each leg has its own colour.'),
      p(b('Handover places'), ' on the map are a curated list of facilities that RINF does not publish (yet), such as the broad gauge terminals at the Polish border and the Adriatic ports, plus your own places. Your own places stay in this browser and are only sent with a journey that may hand over.'),
    ],
  },
  {
    id: 'drivers',
    title: 'Drivers',
    body: () => [
      p('The Drivers screen keeps a table of your drivers: the vehicles they may drive, the routes they know, the train protection systems they are trained on and their languages. A code is enough; a name is optional.'),
      p('On a plan, the ', b('Drivers'), ' tab asks the planner who can drive which part of it, and proposes a cover with as few driver changes as it can. Gaps say what is missing: a vehicle, a route, a system or a language.'),
      p('Each infrastructure manager sets an operating language; the planner expects level B1 or better in one of them unless the manager says otherwise.'),
      p('Drivers never go into a link, and leave this browser only in a check you ask for or a file you export.'),
    ],
  },
  {
    id: 'data',
    title: 'Where the data comes from',
    body: () => [
      p('The network and its values come from ', b('RINF'), ', the EU register of railway infrastructure, as published by ERA. Each country\'s infrastructure manager publishes its part; the data button at the top lists every dataset and when it was published.'),
      ul([b('PROD'), ' is the published register: use it to plan.'],
        [b('UAT'), ' is ERA\'s acceptance data: use it to test. The switch is part of the link.']),
      p('Plans use the network as it is today. Pick another date on the Plan screen to plan for a day in the past or the future; the days on which RINF data changes are offered as choices.'),
      p('Where RINF publishes single tracks, the route follows them; elsewhere it follows sections of line between operational points. A plan says how much of it is which.'),
      p('Some data is not in RINF: the handover facilities (from public sources, marked as curated), and the infrastructure managers\' operating languages. They are listed in the app\'s repository with their sources.'),
      p('Vehicle values can come from ', b('ERATV'), ', ERA\'s register of authorised vehicle types, or be typed in.'),
    ],
  },
  {
    id: 'privacy',
    title: 'What stays in this browser',
    body: () => [
      p('There are no accounts. Your vehicles, trains, drivers, handover places and recent journeys are kept in this browser only (its local storage). Clearing the browser\'s site data removes them, so export what you want to keep.'),
      ul(['A journey, with its train and options, goes to the planner when you ask for plans. The planner does not keep it or write it to its logs.'],
        ['To route quickly, the planner keeps the combined technical values of a train, without its name, vehicle names or ids, until they have been unused for 30 days.'],
        ['Drivers go to the planner only when you check who can drive a plan, and are never stored there.'],
        ['A link carries the journey and the train\'s values, never drivers or your other trains. Whoever opens it sees that journey.']),
    ],
  },
];

export const helpTitle = (topic: string) => TOPICS.find((t) => t.id === topic)?.title ?? 'Help';

/** A small "?" link to a help section, for next to the thing it explains. */
export function helpLink(topic: string, store: { set(p: { screen: 'help'; topic: string }): void }, text = '?'): HTMLElement {
  // A "?" needs a name; link text in words is its own name (WCAG 2.5.3: no label that differs).
  const name: Record<string, string> = text === '?' ? { 'aria-label': `Help: ${helpTitle(topic)}` } : {};
  const a = h('a', { href: `#screen=help&topic=${topic}`, class: text === '?' ? 'help-link' : '', title: `Help: ${helpTitle(topic)}`, ...name }, text);
  a.addEventListener('click', (ev) => { ev.preventDefault(); store.set({ screen: 'help', topic }); });
  return a;
}

export const helpScreen: ScreenDef = {
  id: 'help',
  label: 'Help',
  render(panel, { store }) {
    const heading = h('h2', { id: 'screen-title', tabindex: '-1' }, 'Help');
    const guide = h('button', { type: 'button', class: 'btn small' }, 'Show the first-run guide');
    guide.addEventListener('click', () => openGuide(store));
    const toc = h('nav', { 'aria-label': 'Help topics', class: 'help-toc' }, h('ul', {}, ...TOPICS.map((t) => {
      const a = h('a', { href: `#screen=help&topic=${t.id}` }, t.title);
      a.addEventListener('click', (ev) => { ev.preventDefault(); store.set({ screen: 'help', topic: t.id }, { replace: true }); if (store.get().topic === t.id) show(t.id); });
      return h('li', {}, a);
    })));
    const sections = TOPICS.map((t) => h('section', { id: `help-${t.id}`, class: 'help-section', 'aria-labelledby': `help-${t.id}-title` },
      h('h3', { id: `help-${t.id}-title`, tabindex: '-1' }, t.title), ...t.body()));
    panel.replaceChildren(heading,
      p('RINF Routing finds routes for a train across European railways and says, for each, whether the train fits the tracks, using the EU register of railway infrastructure (RINF).'),
      h('div', { class: 'row' }, guide), toc, ...sections);
    function show(id: string) {
      const t = document.getElementById(`help-${id}-title`);
      if (!t) return;
      t.scrollIntoView({ block: 'start' });
      t.focus({ preventScroll: true });
    }
    const topic = store.get().topic;
    if (topic) requestAnimationFrame(() => show(topic));
    // A "?" or a link to another topic while help is open moves to that section.
    return store.subscribe((s, prev) => { if (s.screen === 'help' && s.topic && s.topic !== prev.topic) show(s.topic); });
  },
};
