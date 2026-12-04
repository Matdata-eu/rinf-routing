// The app shell: header with the screen navigation and the PROD / UAT switch, the side panel
// that shows the current screen, and the map. /api/meta drives the environment list.
import { api, setEnv, type Environment, type Meta } from './api/client';
import type { RRMap } from './map';
import { SCREEN_DEFS } from './screens';
import type { LinkStore } from './state/url';
import { h } from './ui/dom';

export function envLabel(e: Environment): string {
  return e.data_version ? `${e.label} · data ${e.data_version}` : `${e.label} · data version unknown`;
}

function brand() {
  const a = h('a', { class: 'brand', href: '#' });
  a.innerHTML =
    '<svg viewBox="0 0 24 24" width="24" height="24" aria-hidden="true"><path d="M3 18h18M3 18l7-7h11" fill="none" stroke="#f5b700" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/><circle cx="10" cy="11" r="2.6" fill="#10273f" stroke="#fff" stroke-width="1.8"/></svg><span><b>RINF</b> Routing</span>';
  return a;
}

export function mountShell(root: HTMLElement, store: LinkStore, loadMeta: () => Promise<Meta> = api.meta) {
  const nav = h('nav', { class: 'screens', 'aria-label': 'Screens' });
  const links = SCREEN_DEFS.map((s) => {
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
  const envVersion = h('span', { class: 'env-version', id: 'env-version' }, 'Loading…');
  const envBox = h('div', { class: 'env' }, envGroup, envVersion);
  const uatNotice = h('div', { class: 'uat-notice', role: 'status', hidden: true });

  const banner = h('div', { id: 'banner', role: 'alert', hidden: true });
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
    h('header', { class: 'top' }, brand(), nav, h('div', { class: 'spacer' }), envBox),
    uatNotice,
    banner,
    h('div', { class: 'body' }, panel, mapEl),
  );

  let cleanup: void | (() => void);
  function showScreen() {
    const { screen } = store.get();
    for (const a of links) {
      if (a.dataset.screen === screen) a.setAttribute('aria-current', 'page');
      else a.removeAttribute('aria-current');
    }
    if (typeof cleanup === 'function') cleanup();
    cleanup = SCREEN_DEFS.find((s) => s.id === screen)!.render(panel, { store, map: map! });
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

  function showError() {
    setStatus('Planner not reachable');
    const retry = h('button', { type: 'button', class: 'btn' }, 'Try again');
    retry.addEventListener('click', () => {
      banner.hidden = true;
      init();
    });
    banner.replaceChildren(h('span', {}, 'The planner cannot be reached, so no RINF data is available. Check that it is running, then try again.'), retry);
    banner.hidden = false;
  }

  async function init() {
    setStatus('Loading…');
    let meta: Meta;
    try {
      meta = await loadMeta();
    } catch {
      showError();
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
  }

  store.subscribe((s, prev) => {
    if (s.screen !== prev.screen) showScreen();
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
