// Link state: everything that shapes the view lives in the address after `#` (docs/urls.md).
// Keys are added, never renamed, so old links keep working.

export const SCREENS = ['plan', 'plans', 'detail', 'compare', 'network', 'trains', 'drivers', 'help', 'about'] as const;
export type Screen = (typeof SCREENS)[number];

export interface LinkState {
  screen: Screen;
  /** RINF environment id from /api/meta; empty until meta has loaded. */
  env: string;
  /** Plan id shown on the detail screen. */
  plan: string;
  // The journey (state/journey-link.ts): set once a journey is asked, so the link reopens it.
  /** Origin and destination: an operational point IRI (shortened) or `lon/lat`. */
  from: string;
  to: string;
  /** Via and avoid points, `,` separated, in order. */
  via: string;
  avoid: string;
  /** ISO date the journey runs on; empty: today. */
  date: string;
  /** Outcome levels accepted besides A, e.g. `B,C`; `-` for none; empty: the default B,C. */
  acc: string;
  /** The train's name, and the train itself, compressed (state/train-link.ts). */
  trn: string;
  train: string;
  /** Alternative trains for a staged journey, by name, `,` separated (#214). */
  alt: string;
  /** Handover options (#214): `tc` traction change, `tl` transloading, `ns` not at any station,
   *  `m0`…`m4` most handovers; empty: none allowed, at stations, at most 2. */
  hnd: string;
  /** The trains compared on the journey (#181), compressed together (state/train-link.ts). */
  cmp: string;
  /** The help section shown on the help screen (#257): `levels`, `search`, `staged`, `drivers`, `data`, `privacy`. */
  topic: string;
}

export const DEFAULTS: LinkState = { screen: 'plan', env: '', plan: '', from: '', to: '', via: '', avoid: '', date: '', acc: '', trn: '', train: '', alt: '', hnd: '', cmp: '', topic: '' };
export const JOURNEY_KEYS = ['from', 'to', 'via', 'avoid', 'date', 'acc', 'trn', 'train', 'alt', 'hnd'] as const;
const KEYS = ['screen', 'env', 'plan', ...JOURNEY_KEYS, 'cmp', 'topic'] as const;
const same = (a: LinkState, b: LinkState) => KEYS.every((k) => a[k] === b[k]);

export function parseHash(hash: string): LinkState {
  const p = new URLSearchParams(hash.replace(/^#/, ''));
  const screen = p.get('screen');
  return {
    screen: (SCREENS as readonly string[]).includes(screen ?? '') ? (screen as Screen) : DEFAULTS.screen,
    env: p.get('env') ?? DEFAULTS.env,
    plan: p.get('plan') ?? DEFAULTS.plan,
    cmp: p.get('cmp') ?? DEFAULTS.cmp,
    topic: p.get('topic') ?? DEFAULTS.topic,
    ...Object.fromEntries(JOURNEY_KEYS.map((k) => [k, p.get(k) ?? DEFAULTS[k]])) as Pick<LinkState, (typeof JOURNEY_KEYS)[number]>,
  };
}

/** Defaults are left out, so a fresh link stays short. Unknown keys from newer links are kept. */
export function toHash(s: LinkState, current = ''): string {
  const p = new URLSearchParams(current.replace(/^#/, ''));
  for (const k of KEYS) {
    if (s[k] && s[k] !== DEFAULTS[k]) p.set(k, s[k]);
    else p.delete(k);
  }
  // `/ : , ; @ ! ( )` are safe after `#` and stay readable (docs/urls.md, "Encoding").
  const q = p.toString().replace(/%(2F|3A|2C|3B|40|21|28|29)/g, (_, c: string) => String.fromCharCode(parseInt(c, 16)));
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
