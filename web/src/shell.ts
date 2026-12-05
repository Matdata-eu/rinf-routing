// The app shell: header with the screen navigation and the PROD / UAT switch, the side panel
// that shows the current screen, and the map. /api/meta drives the environment list.
import { api, setEnv, type Environment, type Meta } from './api/client';
import type { RRMap } from './map';
import { SCREEN_DEFS } from './screens';
import { openDatasets } from './ui/datasets';
import { setTheme, themePref, type ThemePref } from './state/theme';
import { SHARED_TRAIN } from './state/journey-link';
import { linkTrainCached, readLinkTrain } from './state/train-link';
import { JOURNEY_KEYS, type LinkStore, type Screen } from './state/url';
import { h } from './ui/dom';
import { guideOnFirstVisit } from './ui/guide';
import { helpTitle } from './screens/help';

/** The help section for each screen, for the "?" at the top (#257). */
const HELP_FOR: Partial<Record<Screen, string>> = { plan: 'search', plans: 'levels', detail: 'levels', compare: 'levels', network: 'levels', trains: 'data', drivers: 'drivers' };
import { problemOf } from './ui/problem';

export function envLabel(e: Environment): string {
  return e.data_version ? `${e.label} · data ${e.data_version}` : `${e.label} · data version unknown`;
}

function brand() {
  return h('a', { class: 'brand', href: '#' }, h('span', { class: 'logo', 'aria-hidden': 'true' }), h('span', {}, h('b', {}, 'RINF'), ' Routing'));
}

// Theme switch, as RINF Atlas: auto (follow the system) -> light -> dark.
const THEME_ICONS: Record<ThemePref, string> = {
  auto: '<svg viewBox="0 0 16 16" width="16" height="16" aria-hidden="true"><circle cx="8" cy="8" r="6" fill="none" stroke="currentColor" stroke-width="1.5"/><path d="M8 2a6 6 0 0 0 0 12z" fill="currentColor"/></svg>',
  light: '<svg viewBox="0 0 16 16" width="16" height="16" aria-hidden="true"><circle cx="8" cy="8" r="3" fill="currentColor"/><path d="M8 1v2M8 13v2M1 8h2M13 8h2M3 3l1.4 1.4M11.6 11.6 13 13M3 13l1.4-1.4M11.6 4.4 13 3" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/></svg>',
  dark: '<svg viewBox="0 0 16 16" width="16" height="16" aria-hidden="true"><path d="M13.5 10A6 6 0 0 1 6 2.5a6 6 0 1 0 7.5 7.5z" fill="currentColor"/></svg>',
};
const THEME_NEXT: Record<ThemePref, ThemePref> = { auto: 'light', light: 'dark', dark: 'auto' };
const THEME_TEXT: Record<ThemePref, string> = { auto: 'Theme: follows your system', light: 'Theme: light', dark: 'Theme: dark' };

function themeButton() {
  const btn = h('button', { type: 'button', class: 'theme-btn' });
  const show = () => {
    const p = themePref();
    const next = THEME_NEXT[p] === 'auto' ? 'system' : THEME_NEXT[p];
    btn.innerHTML = THEME_ICONS[p]; // fixed markup from this file, no user text
    btn.title = `${THEME_TEXT[p]} (click for ${next})`;
    btn.setAttribute('aria-label', btn.title);
  };
  btn.addEventListener('click', () => { setTheme(THEME_NEXT[themePref()]); show(); });
  show();
  return btn;
}

export function mountShell(root: HTMLElement, store: LinkStore, loadMeta: () => Promise<Meta> = api.meta) {
  const nav = h('nav', { class: 'screens', 'aria-label': 'Screens' });
  const links = SCREEN_DEFS.filter((s) => !s.navAs).map((s) => {
    const a = h('a', { href: `#screen=${s.id}`, 'data-screen': s.id }, s.label);
    a.addEventListener('click', (ev) => {
      ev.preventDefault();
      store.set({ screen: s.id });
      document.getElementById('screen-title')?.focus();
    });
    return a;
  });
  nav.append(...links);

  // PROD / UAT as a segmented switch (UI mockups, Main screen): one pressed button per environment.
  const envGroup = h('div', { class: 'env-switch', role: 'group', 'aria-label': 'RINF environment' });
  // The data version opens the Datasets dialog, as the mockups' "Data" button.
  const envVersion = h('button', { type: 'button', class: 'env-version', id: 'env-version', 'aria-haspopup': 'dialog', title: 'Datasets of this environment' }, 'Loading…');
  envVersion.addEventListener('click', () => openDatasets(envs.find((e) => e.id === store.get().env)));
  const envBox = h('div', { class: 'env' }, envGroup, envVersion);
  const uatNotice = h('div', { class: 'uat-notice', role: 'status', hidden: true });

  const banner = h('div', { id: 'banner', role: 'alert', hidden: true });
  // "?": help about the screen in view (#257).
  const helpButton = h('a', { class: 'help-link top-help', href: '#screen=help' }, '?');
  const setHelp = () => {
    const topic = HELP_FOR[store.get().screen] ?? '';
    helpButton.setAttribute('href', `#screen=help${topic ? `&topic=${topic}` : ''}`);
    helpButton.setAttribute('aria-label', topic ? `Help: ${helpTitle(topic)}` : 'Help');
    helpButton.title = helpButton.getAttribute('aria-label')!;
    helpButton.hidden = store.get().screen === 'help';
  };
  helpButton.addEventListener('click', (ev) => { ev.preventDefault(); store.set({ screen: 'help', topic: HELP_FOR[store.get().screen] ?? '' }); });
  setHelp();
  // Offline (#258): said once at the top, and gone when the connection is back.
  const offlineBanner = h('div', { class: 'offline-banner', role: 'status', hidden: navigator.onLine });
  offlineBanner.textContent = 'You are offline. Saved trains, vehicles and drivers still work; plans and checks need the planner.';
  addEventListener('offline', () => { offlineBanner.hidden = false; });
  addEventListener('online', () => { offlineBanner.hidden = true; if (!envs.length) init(); });
  const panel = h('aside', { id: 'panel', 'aria-label': 'Screen' });
  const mapEl = h('main', { id: 'map', 'aria-label': 'Map' });

  // The skip link moves focus without touching the address: the hash holds the link state.
  const skip = h('a', { class: 'skip', href: '#panel' }, 'Skip to content');
  skip.addEventListener('click', (ev) => {
    ev.preventDefault();
    (document.getElementById('screen-title') ?? panel).focus();
  });

  root.replaceChildren(
    skip,
    h('header', { class: 'top' }, brand(), nav, h('div', { class: 'spacer' }), envBox, helpButton, themeButton()),
    uatNotice,
    offlineBanner,
    banner,
    h('div', { class: 'body' }, panel, mapEl),
  );

  let cleanup: void | (() => void);
  let showing = 0;
  function showScreen() {
    const { screen, train, trn } = store.get();
    // A train in the link is read (decompressed) once, before a screen needs it.
    if (train && linkTrainCached(train, trn) === undefined) {
      const mine = ++showing;
      readLinkTrain(train, trn, SHARED_TRAIN).then(() => { if (mine === showing) showScreen(); });
      return;
    }
    showing++;
    const def = SCREEN_DEFS.find((s) => s.id === screen)!;
    for (const a of links) {
      if (a.dataset.screen === (def.navAs ?? screen)) a.setAttribute('aria-current', 'page');
      else a.removeAttribute('aria-current');
    }
    if (typeof cleanup === 'function') cleanup();
    cleanup = def.render(panel, { store, map: map! });
  }

  let envs: Environment[] = [];
  let buttons: HTMLButtonElement[] = [];
  function applyEnv() {
    const { env } = store.get();
    setEnv(env);
    document.documentElement.dataset.env = env;
    for (const b of buttons) b.setAttribute('aria-pressed', String(b.value === env));
    const e = envs.find((x) => x.id === env);
    envVersion.textContent = e ? (e.data_version ? `data ${e.data_version}` : 'data version unknown') : '';
    const test = e && e.id !== 'prod';
    uatNotice.hidden = !test;
    if (test) {
      uatNotice.replaceChildren(
        h('b', {}, `You are on RINF ${e.label}`),
        ` (${envVersion.textContent}). This is acceptance data: use it to test, not to request a path. The choice is part of the link.`,
      );
    }
  }

  function setStatus(text: string) {
    buttons = [];
    envGroup.replaceChildren();
    envVersion.textContent = text;
  }

  function showError(e: unknown) {
    setStatus('Planner not reachable');
    const p = problemOf(e, { doing: 'load the RINF data' });
    const retry = h('button', { type: 'button', class: 'btn' }, 'Try again');
    retry.addEventListener('click', () => {
      banner.hidden = true;
      init();
    });
    banner.replaceChildren(h('span', {}, p?.text ?? 'The planner cannot be reached, so no RINF data is available.'), retry);
    banner.hidden = false;
  }

  async function init() {
    setStatus('Loading…');
    let meta: Meta;
    try {
      meta = await loadMeta();
    } catch (e) {
      showError(e);
      return;
    }
    envs = meta.environments;
    if (!envs.length) {
      setStatus('No RINF data');
      banner.replaceChildren(h('span', {}, 'The planner lists no RINF environments. Load PROD or UAT data first.'));
      banner.hidden = false;
      return;
    }
    buttons = envs.map((e) => {
      const b = h('button', { type: 'button', class: 'seg', value: e.id, title: envLabel(e), 'aria-describedby': 'env-version' }, e.label);
      b.addEventListener('click', () => store.set({ env: e.id }));
      return b;
    });
    envGroup.replaceChildren(...buttons);
    // A link's environment wins when the planner knows it; otherwise the first one listed.
    const wanted = store.get().env;
    store.set({ env: envs.some((e) => e.id === wanted) ? wanted : envs[0].id }, { replace: true });
    applyEnv();
    guideOnFirstVisit(store);
  }

  store.subscribe((s, prev) => {
    // A link with another journey (pasted, or Back) shows that journey.
    const journey = JOURNEY_KEYS.some((k) => s[k] !== prev[k]) && ['plan', 'plans', 'detail'].includes(s.screen);
    if (s.screen !== prev.screen || (s.screen === 'detail' && s.plan !== prev.plan) || journey) showScreen();
    if (s.env !== prev.env) applyEnv();
    if (s.screen !== prev.screen) setHelp();
  });
  let map: RRMap | undefined;
  return {
    mapEl,
    /** Shows the first screen once the map exists, and loads the environments. */
    start(m: RRMap) {
      map = m;
      showScreen();
      return init();
    },
  };
}
