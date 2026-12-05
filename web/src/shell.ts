// The app shell: header with the screen navigation and the PROD / UAT switch, the side panel
// that shows the current screen, and the map. /api/meta drives the environment list.
import { api, setEnv, type Environment, type Meta } from './api/client';
import type { RRMap } from './map';
import { afterMap } from './map/pending';
import { SCREEN_DEFS } from './screens';
import { openDatasets } from './ui/datasets';
import { setTheme, themePref, type ThemePref } from './state/theme';
import { SHARED_TRAIN } from './state/journey-link';
import { linkTrainCached, readLinkTrain } from './state/train-link';
import { JOURNEY_KEYS, type LinkStore, type Screen } from './state/url';
import { h } from './ui/dom';
import { guideOnFirstVisit } from './ui/guide';
import { disclaimerOnFirstVisit } from './ui/disclaimer';
import { hasNews } from './state/whats-new';
import { problemOf } from './ui/problem';
import { helpTitle, languagePicker } from './screens/help';
import { rich, t, translated } from './i18n';

/** The help section for each screen, for the "?" at the top (#257). */
const HELP_FOR: Partial<Record<Screen, string>> = { plan: 'search', plans: 'levels', detail: 'levels', compare: 'levels', network: 'levels', trains: 'data', drivers: 'drivers' };
/** Help and About open as dialogs over the screen in the panel, from icons at the top right, as in
 *  RINF Atlas; their links (`#screen=help&topic=…`) still work. */
const MODAL: Screen[] = ['help', 'about'];
/** Screens that need the room: they take the whole width, and the map is hidden. */
const WIDE: Screen[] = ['trains', 'drivers'];

const HELP_ICON = '<svg viewBox="0 0 16 16" width="16" height="16" aria-hidden="true"><circle cx="8" cy="8" r="6.25" fill="none" stroke="currentColor" stroke-width="1.5"/><path d="M6.1 6.2a1.95 1.95 0 1 1 2.7 1.8c-.5.2-.8.6-.8 1.1v.4" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/><circle cx="8" cy="11.6" r="1" fill="currentColor"/></svg>';
const ABOUT_ICON = '<svg viewBox="0 0 16 16" width="16" height="16" aria-hidden="true"><circle cx="8" cy="8" r="6.25" fill="none" stroke="currentColor" stroke-width="1.5"/><path d="M8 7.2v4" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/><circle cx="8" cy="4.9" r="1" fill="currentColor"/></svg>';

export function envLabel(e: Environment): string {
  return e.data_version ? t('app.envLabel', { env: e.label, version: e.data_version }) : t('app.envLabelUnknown', { env: e.label });
}

function brand() {
  return h('a', { class: 'brand', href: '#' }, h('span', { class: 'logo', 'aria-hidden': 'true' }), h('span', { translate: 'no' }, h('b', {}, 'RINF'), ' Routing')); // i18n-ok: the product's name
}

// Theme switch, as RINF Atlas: auto (follow the system) -> light -> dark.
const THEME_ICONS: Record<ThemePref, string> = {
  auto: '<svg viewBox="0 0 16 16" width="16" height="16" aria-hidden="true"><circle cx="8" cy="8" r="6" fill="none" stroke="currentColor" stroke-width="1.5"/><path d="M8 2a6 6 0 0 0 0 12z" fill="currentColor"/></svg>',
  light: '<svg viewBox="0 0 16 16" width="16" height="16" aria-hidden="true"><circle cx="8" cy="8" r="3" fill="currentColor"/><path d="M8 1v2M8 13v2M1 8h2M13 8h2M3 3l1.4 1.4M11.6 11.6 13 13M3 13l1.4-1.4M11.6 4.4 13 3" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/></svg>',
  dark: '<svg viewBox="0 0 16 16" width="16" height="16" aria-hidden="true"><path d="M13.5 10A6 6 0 0 1 6 2.5a6 6 0 1 0 7.5 7.5z" fill="currentColor"/></svg>',
};
const THEME_NEXT: Record<ThemePref, ThemePref> = { auto: 'light', light: 'dark', dark: 'auto' };

function themeButton() {
  const btn = h('button', { type: 'button', class: 'theme-btn' });
  const show = () => {
    const p = themePref();
    btn.innerHTML = THEME_ICONS[p]; // fixed markup from this file, no user text
    btn.title = t(`app.theme.${p}`);
    btn.setAttribute('aria-label', btn.title);
  };
  btn.addEventListener('click', () => { setTheme(THEME_NEXT[themePref()]); show(); });
  show();
  return btn;
}

const DEMO_KEY = 'rr.demoSeen';
const demoSeen = () => { try { return localStorage.getItem(DEMO_KEY) === '1'; } catch { return false; } };

export function mountShell(root: HTMLElement, store: LinkStore, loadMeta: () => Promise<Meta> = api.meta) {
  const nav = h('nav', { class: 'screens', 'aria-label': t('app.screens') });
  const links = SCREEN_DEFS.filter((s) => !s.navAs && !MODAL.includes(s.id)).map((s) => {
    const a = h('a', { href: `#screen=${s.id}`, 'data-screen': s.id }, t(`screen.${s.id}`));
    a.addEventListener('click', (ev) => {
      ev.preventDefault();
      store.set({ screen: s.id });
      document.getElementById('screen-title')?.focus();
    });
    return a;
  });
  nav.append(...links);

  // PROD / UAT as a segmented switch (UI mockups, Main screen): one pressed button per environment.
  const envGroup = h('div', { class: 'env-switch', role: 'group', 'aria-label': t('app.envGroup') });
  // The data version opens the Datasets dialog, as the mockups' "Data" button.
  const envVersion = h('button', { type: 'button', class: 'env-version', id: 'env-version', 'aria-haspopup': 'dialog', title: t('app.envDatasets') }, t('app.loading'));
  envVersion.addEventListener('click', () => openDatasets(envs.find((e) => e.id === store.get().env)));
  const envBox = h('div', { class: 'env' }, envGroup, envVersion);
  const uatNotice = h('div', { class: 'uat-notice', role: 'status', hidden: true });
  // A link to the test environment says so from the first paint, not when /api/meta answers, so the
  // page does not jump down then (#279). Only for uat, the one test environment the planner has:
  // any other name waits for /api/meta, which says whether it exists. The data version is in the top bar.
  const linked = store.get().env;
  if (linked === 'uat') {
    uatNotice.hidden = false;
    uatNotice.replaceChildren(...rich('app.testEnv', { env: linked.toUpperCase() }));
  }

  // New RINF data is being loaded into this environment's network (#411): said under the top bar.
  const dataNotice = h('div', { class: 'data-notice', role: 'status', hidden: true });
  // A public demo (RR_DEMO, #411): said once, at the bottom, over the page so nothing moves.
  const demoNotice = h('section', { class: 'demo-notice', 'aria-labelledby': 'demo-title', hidden: true });

  const banner = h('div', { id: 'banner', role: 'alert', hidden: true });
  // Help, about the screen in view (#257), and About: icons at the top right that open dialogs.
  const helpButton = h('button', { type: 'button', class: 'theme-btn top-help', 'aria-haspopup': 'dialog' });
  helpButton.innerHTML = HELP_ICON; // fixed markup from this file, no user text
  let under: Screen | null = null; // the screen in the panel, under a dialog
  const setHelp = () => {
    const topic = HELP_FOR[under ?? store.get().screen] ?? '';
    helpButton.setAttribute('aria-label', topic ? t('app.helpAbout', { topic: helpTitle(topic) }) : t('app.help'));
    helpButton.title = helpButton.getAttribute('aria-label')!;
  };
  helpButton.addEventListener('click', () => store.set({ screen: 'help', topic: HELP_FOR[under ?? store.get().screen] ?? '' }));
  setHelp();
  const aboutButton = h('button', { type: 'button', class: 'theme-btn top-about', 'aria-haspopup': 'dialog', title: t('screen.about') });
  aboutButton.innerHTML = ABOUT_ICON; // fixed markup from this file, no user text
  aboutButton.append(h('span', { class: 'sr-only' }, t('screen.about')));
  // What's new (#338): a dot on About after an update, until About is opened.
  if (store.get().screen !== 'about' && hasNews()) {
    aboutButton.classList.add('has-news');
    aboutButton.append(h('span', { class: 'news-dot', 'aria-hidden': 'true' }), h('span', { class: 'sr-only news-sr' }, t('about.newsDot')));
  }
  aboutButton.addEventListener('click', () => store.set({ screen: 'about' }));
  // Offline (#258): said once at the top, and gone when the connection is back.
  const offlineBanner = h('div', { class: 'offline-banner', role: 'status', hidden: navigator.onLine });
  offlineBanner.textContent = t('app.offline');
  addEventListener('offline', () => { offlineBanner.hidden = false; });
  addEventListener('online', () => { offlineBanner.hidden = true; if (!envs.length) init(); });
  const panel = h('aside', { id: 'panel', 'aria-label': t('app.screen') });
  const mapEl = h('main', { id: 'map', 'aria-label': t('app.map') });
  const body = h('div', { class: 'body' }, panel, mapEl);

  // The dialog Help and About show in. Closing it (×, Escape, a click beside it) goes back to the
  // screen underneath, which stays as it was.
  const dlgBody = h('div', { class: 'screen-dialog-body' });
  const dlgClose = h('button', { type: 'button', class: 'icon-btn dlg-close', 'aria-label': t('ds.close'), title: t('ds.close') }, '×');
  const dlg = h('dialog', { class: 'datasets-dialog screen-dialog', 'aria-labelledby': 'dialog-title' }, dlgClose, dlgBody) as HTMLDialogElement;
  dlgClose.addEventListener('click', () => dlg.close());
  dlg.addEventListener('click', (ev) => { if (ev.target === dlg) dlg.close(); });
  dlg.addEventListener('close', () => { if (MODAL.includes(store.get().screen)) store.set({ screen: under ?? 'plan' }); });
  // The screens title themselves #screen-title; in the dialog that id belongs to the panel's screen.
  // Renamed right after a render, and again when a screen that loads later fills in its content.
  const retitle = () => { const x = dlgBody.querySelector('#screen-title'); if (x) x.id = 'dialog-title'; };
  new MutationObserver(retitle).observe(dlgBody, { childList: true, subtree: true });

  // The skip link moves focus without touching the address: the hash holds the link state.
  const skip = h('a', { class: 'skip', href: '#panel' }, t('app.skip'));
  skip.addEventListener('click', (ev) => {
    ev.preventDefault();
    (document.getElementById('screen-title') ?? panel).focus();
  });

  root.replaceChildren(
    skip,
    h('header', { class: 'top' }, brand(), nav, h('div', { class: 'spacer' }), envBox, translated().length > 1 ? languagePicker() : null, themeButton(), helpButton, aboutButton),
    uatNotice,
    dataNotice,
    offlineBanner,
    banner,
    body,
    demoNotice,
    dlg,
  );

  let cleanup: void | (() => void);
  let showing = 0;
  let shown = false;
  function showScreen() {
    const { screen, train, trn } = store.get();
    // A train in the link is read (decompressed) once, before a screen needs it.
    if (train && linkTrainCached(train, trn) === undefined) {
      const mine = ++showing;
      readLinkTrain(train, trn, SHARED_TRAIN).then(() => { if (mine === showing) showScreen(); });
      return;
    }
    showing++;
    if (MODAL.includes(screen)) {
      if (under === null) renderPanel('plan');
      openDialog(screen);
      return;
    }
    // Decided from what the dialog showed: when Escape closed it, it is no longer open by now.
    const back = dlgScreen !== null && screen === under;
    closeDialog();
    // Back from a dialog to the screen underneath: it is still there, as it was.
    if (!back) renderPanel(screen);
  }

  function renderPanel(screen: Screen) {
    const def = SCREEN_DEFS.find((s) => s.id === screen)!;
    for (const a of links) {
      if (a.dataset.screen === (def.navAs ?? screen)) a.setAttribute('aria-current', 'page');
      else a.removeAttribute('aria-current');
    }
    const wide = WIDE.includes(screen);
    if (body.classList.contains('wide') !== wide) {
      body.classList.toggle('wide', wide);
      // The map was hidden: it draws again at its size.
      if (!wide && map) afterMap(map, (m) => m.resize());
    }
    // A screen opened from inside the panel (Find routes, a plan, Back) replaces what had focus:
    // focus then goes to the new screen's title, as the top bar's links do (#395, WCAG 2.4.3).
    const active = document.activeElement;
    const moveFocus = shown && (!active || active === document.body || panel.contains(active));
    if (typeof cleanup === 'function') cleanup();
    cleanup = def.render(panel, { store, map: map! });
    under = screen;
    setHelp();
    shown = true;
    if (moveFocus) document.getElementById('screen-title')?.focus();
  }

  let dlgCleanup: void | (() => void);
  let dlgScreen: Screen | null = null;
  function openDialog(screen: Screen) {
    if (dlgScreen !== screen) {
      if (typeof dlgCleanup === 'function') dlgCleanup();
      dlgCleanup = SCREEN_DEFS.find((s) => s.id === screen)!.render(dlgBody, { store, map: map! });
      retitle();
      dlgScreen = screen;
      dlgBody.scrollTop = 0;
    }
    if (!dlg.open) dlg.showModal();
  }
  function closeDialog() {
    if (typeof dlgCleanup === 'function') dlgCleanup();
    dlgCleanup = undefined;
    dlgScreen = null;
    if (dlg.open) dlg.close();
  }

  let envs: Environment[] = [];
  let buttons: HTMLButtonElement[] = [];
  function applyEnv() {
    const { env } = store.get();
    setEnv(env);
    document.documentElement.dataset.env = env;
    for (const b of buttons) b.setAttribute('aria-pressed', String(b.value === env));
    const e = envs.find((x) => x.id === env);
    envVersion.textContent = e ? (e.data_version ? t('app.dataVersion', { version: e.data_version }) : t('app.dataVersionUnknown')) : '';
    dataNotice.hidden = !e?.rebuilding;
    if (e?.rebuilding) {
      dataNotice.textContent = e.data_version ? t('app.rebuilding', { env: e.label, version: e.data_version }) : t('app.rebuildingFirst', { env: e.label });
    }
    const test = e && e.id !== 'prod';
    uatNotice.hidden = !test;
    if (test) {
      uatNotice.replaceChildren(...rich('app.testEnv', { env: e.label }));
    }
  }

  function setStatus(text: string) {
    buttons = [];
    envGroup.replaceChildren();
    envVersion.textContent = text;
  }

  function showError(e: unknown) {
    setStatus(t('app.unreachable'));
    const p = problemOf(e, { doing: t('app.loadData') });
    const retry = h('button', { type: 'button', class: 'btn' }, t('common.tryAgain'));
    retry.addEventListener('click', () => {
      banner.hidden = true;
      init();
    });
    banner.replaceChildren(h('span', {}, p?.text ?? t('app.cannotReach')), retry);
    banner.hidden = false;
  }

  /** While an environment's network is rebuilt, ask again each minute, so the notice goes when it is done. */
  let rebuildTimer = 0;
  function watchRebuild() {
    clearTimeout(rebuildTimer);
    if (!envs.some((e) => e.rebuilding)) return;
    rebuildTimer = window.setTimeout(async () => {
      try { envs = (await loadMeta()).environments; applyEnv(); } catch { /* the next try, or the screens, say so */ }
      watchRebuild();
    }, 60_000);
  }

  function showDemo() {
    if (demoSeen()) return;
    const close = h('button', { type: 'button', class: 'btn small' }, t('demo.ok'));
    const about = h('a', { href: '#screen=about' }, t('demo.about'));
    about.addEventListener('click', (ev) => { ev.preventDefault(); store.set({ screen: 'about' }); });
    close.addEventListener('click', () => {
      try { localStorage.setItem(DEMO_KEY, '1'); } catch { /* shown again next visit */ }
      demoNotice.hidden = true;
      document.getElementById('screen-title')?.focus();
    });
    demoNotice.replaceChildren(
      h('h2', { id: 'demo-title' }, t('demo.title')),
      h('p', {}, t('demo.text')),
      h('p', {}, h('b', {}, t('legal.evaluation'))),
      h('div', { class: 'row' }, close, about),
    );
    demoNotice.hidden = false;
  }

  async function init() {
    setStatus(t('app.loading'));
    let meta: Meta;
    try {
      meta = await loadMeta();
    } catch (e) {
      showError(e);
      return;
    }
    envs = meta.environments;
    if (!envs.length) {
      setStatus(t('app.noData'));
      banner.replaceChildren(h('span', {}, t('app.noEnvs')));
      banner.hidden = false;
      return;
    }
    buttons = envs.map((e) => {
      const b = h('button', { type: 'button', class: 'seg', value: e.id, title: envLabel(e), 'aria-describedby': 'env-version', translate: 'no' }, e.label);
      b.addEventListener('click', () => store.set({ env: e.id }));
      return b;
    });
    envGroup.replaceChildren(...buttons);
    // A link's environment wins when the planner knows it; otherwise the first one listed.
    const wanted = store.get().env;
    store.set({ env: envs.some((e) => e.id === wanted) ? wanted : envs[0].id }, { replace: true });
    applyEnv();
    if (meta.demo) showDemo();
    watchRebuild();
    // First visit: the disclaimer to acknowledge, then the guide (#338).
    disclaimerOnFirstVisit(() => guideOnFirstVisit(store));
  }

  store.subscribe((s, prev) => {
    // A link with another journey (pasted, or Back) shows that journey.
    const journey = JOURNEY_KEYS.some((k) => s[k] !== prev[k]) && ['plan', 'plans', 'detail'].includes(s.screen);
    if (s.screen !== prev.screen || (s.screen === 'detail' && s.plan !== prev.plan) || journey) showScreen();
    if (s.env !== prev.env) applyEnv();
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
