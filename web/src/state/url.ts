// Link state: everything that shapes the view lives in the address after `#` (docs/urls.md).
// Keys are added, never renamed, so old links keep working.

export const SCREENS = ['plan', 'plans', 'detail', 'network', 'trains', 'drivers'] as const;
export type Screen = (typeof SCREENS)[number];

export interface LinkState {
  screen: Screen;
  /** RINF environment id from /api/meta; empty until meta has loaded. */
  env: string;
  /** Plan id shown on the detail screen. */
  plan: string;
}

export const DEFAULTS: LinkState = { screen: 'plan', env: '', plan: '' };
const KEYS = ['screen', 'env', 'plan'] as const;
const same = (a: LinkState, b: LinkState) => KEYS.every((k) => a[k] === b[k]);

export function parseHash(hash: string): LinkState {
  const p = new URLSearchParams(hash.replace(/^#/, ''));
  const screen = p.get('screen');
  return {
    screen: (SCREENS as readonly string[]).includes(screen ?? '') ? (screen as Screen) : DEFAULTS.screen,
    env: p.get('env') ?? DEFAULTS.env,
    plan: p.get('plan') ?? DEFAULTS.plan,
  };
}

/** Defaults are left out, so a fresh link stays short. Unknown keys from newer links are kept. */
export function toHash(s: LinkState, current = ''): string {
  const p = new URLSearchParams(current.replace(/^#/, ''));
  for (const k of KEYS) {
    if (s[k] && s[k] !== DEFAULTS[k]) p.set(k, s[k]);
    else p.delete(k);
  }
  const q = p.toString();
  return q ? `#${q}` : '';
}

type Listener = (s: LinkState, prev: LinkState) => void;

/** A tiny store for link state, kept in sync with location.hash both ways. */
export function createLinkStore(win: Window = window) {
  let state = parseHash(win.location.hash);
  const listeners = new Set<Listener>();
  const emit = (prev: LinkState) => listeners.forEach((l) => l(state, prev));

  win.addEventListener('hashchange', () => {
    const prev = state;
    state = parseHash(win.location.hash);
    if (!same(state, prev)) emit(prev);
  });

  return {
    get: () => state,
    set(patch: Partial<LinkState>, { replace = false } = {}) {
      const prev = state;
      state = { ...state, ...patch };
      if (same(state, prev)) return;
      const url = `${win.location.pathname}${win.location.search}${toHash(state, win.location.hash)}`;
      if (replace) win.history.replaceState(null, '', url);
      else win.history.pushState(null, '', url);
      emit(prev);
    },
    subscribe(l: Listener) {
      listeners.add(l);
      return () => listeners.delete(l);
    },
  };
}

export type LinkStore = ReturnType<typeof createLinkStore>;
