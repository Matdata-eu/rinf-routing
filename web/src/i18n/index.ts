// Translatable UI (#259). Every user-facing string is a message in ./en.ts (English, the source);
// a language is a file in ./locales/ with the same keys (docs/i18n.md). Messages use a small
// ICU subset:
//   {name}                                   a parameter
//   {n, plural, one {# train} other {# trains}}  plural forms from Intl.PluralRules (`=0 {…}` too)
//   <b>…</b>                                 bold, only through `rich()`
// Parameters are always inserted as text, never parsed as markup.
import { en, type MessageKey } from './en';

export type { MessageKey } from './en';
type Messages = Partial<Record<MessageKey, string>>;
type Param = string | number;

export const LANG_KEY = 'rr.lang';
export const SOURCE = 'en';
/** Pseudo-localisation for tests and development: every message accented and bracketed, so text
 *  that does not go through the catalogue stands out. Never offered in a production build. */
export const PSEUDO = 'en-XA';

// Outside Vite (a test importing a module from Node) there are no translations to load. Vite
// rewrites the glob call itself, so `typeof import.meta.glob` is undefined even there: test
// import.meta.env, which Vite fills and Node leaves out.
const LOADERS: Record<string, () => Promise<{ default: Messages }>> = import.meta.env ? import.meta.glob<{ default: Messages }>('./locales/*.ts') : {};
const codeOf = (path: string) => path.replace(/^.*\/([^/]+)\.ts$/, '$1');

/** Real languages only: the language picker goes in the top bar once there are two. */
export const translated = () => [SOURCE, ...Object.keys(LOADERS).map(codeOf)];

/** The languages offered: English, every file in ./locales/, and the pseudo-locale in development. */
export function languages(): string[] {
  const codes = [SOURCE, ...Object.keys(LOADERS).map(codeOf).sort()];
  if (import.meta.env?.DEV) codes.push(PSEUDO);
  return codes;
}

/** A language's own name for itself ("Deutsch", "français"), for the language picker. */
export function languageName(code: string): string {
  if (code === PSEUDO) return '[Pseudo]';
  try {
    const n = new Intl.DisplayNames([code], { type: 'language' }).of(code);
    return n ? n.charAt(0).toLocaleUpperCase(code) + n.slice(1) : code;
  } catch { return code; }
}

let lang = SOURCE;
let messages: Messages = {};

/** The language in use: the one picked before, else the browser's first one offered, else English. */
export function pickLanguage(stored: string | null, wanted: readonly string[], offered = languages()): string {
  if (stored && offered.includes(stored)) return stored;
  for (const w of wanted) {
    const exact = offered.find((o) => o.toLowerCase() === w.toLowerCase() && o !== PSEUDO);
    if (exact) return exact;
    const base = offered.find((o) => o.toLowerCase() === w.split('-')[0].toLowerCase());
    if (base) return base;
  }
  return SOURCE;
}

function storedLanguage(): string | null {
  try { return localStorage.getItem(LANG_KEY); } catch { return null; }
}

/** Loads the language before the app draws. */
export async function initI18n(): Promise<void> {
  lang = pickLanguage(storedLanguage(), navigator.languages ?? [navigator.language]);
  const load = LOADERS[`./locales/${lang}.ts`];
  messages = load ? (await load()).default : {};
  document.documentElement.lang = lang === PSEUDO ? SOURCE : lang;
}

export const language = () => lang;

/** Picks a language and draws the app again in it (the address, and so the screen, stays). */
export function setLanguage(code: string) {
  try { localStorage.setItem(LANG_KEY, code); } catch { /* private mode: for this page only */ }
  location.reload();
}

/** The locale for numbers and dates: British English for English, the app's EU readers write
 *  "28 Nov 2026" rather than "Nov 28, 2026". */
export const locale = () => (lang === PSEUDO || lang === SOURCE ? 'en-GB' : lang);

// --- Messages ---------------------------------------------------------------------------------

function template(key: MessageKey): string {
  return messages[key] ?? en[key] ?? key;
}

/** Index of the brace that closes the one at `open`. */
function closing(s: string, open: number): number {
  let depth = 0;
  for (let i = open; i < s.length; i++) {
    if (s[i] === '{') depth++;
    else if (s[i] === '}' && --depth === 0) return i;
  }
  return s.length - 1;
}

/** Resolves `{n, plural, …}` blocks; `#` in a form is the number, formatted. */
function plurals(s: string, params: Record<string, unknown>): string {
  let out = '';
  let i = 0;
  while (i < s.length) {
    const m = /\{(\w+), plural,/.exec(s.slice(i));
    if (!m) { out += s.slice(i); break; }
    const start = i + m.index;
    const end = closing(s, start);
    out += s.slice(i, start);
    const n = Number(params[m[1]] ?? 0);
    const body = s.slice(start + m[0].length, end);
    const forms = new Map<string, string>();
    for (let j = 0; j < body.length;) {
      const sel = /^\s*(=\d+|\w+)\s*\{/.exec(body.slice(j));
      if (!sel) break;
      const open = j + sel[0].length - 1;
      const close = closing(body, open);
      forms.set(sel[1], body.slice(open + 1, close));
      j = close + 1;
    }
    const form = forms.get(`=${n}`) ?? forms.get(new Intl.PluralRules(locale()).select(n)) ?? forms.get('other') ?? '';
    out += plurals(form, params).replace(/#/g, num(n));
    i = end + 1;
  }
  return out;
}

const PSEUDO_MAP: Record<string, string> = { a: 'á', e: 'é', i: 'í', o: 'ó', u: 'ú', y: 'ý', c: 'ç', n: 'ñ', A: 'Á', E: 'É', I: 'Í', O: 'Ó', U: 'Ú', C: 'Ç', N: 'Ñ' };
const pseudo = (s: string) => s.replace(/[aeiouycnAEIOUCN]/g, (c) => PSEUDO_MAP[c]);

type Piece = string | { param: string } | { bold: Piece[] };

/** Splits a resolved message into text, parameters and bold parts. */
function pieces(s: string, markup: boolean): Piece[] {
  const out: Piece[] = [];
  const re = markup ? /\{(\w+)\}|<b>([\s\S]*?)<\/b>/g : /\{(\w+)\}/g;
  let last = 0;
  for (let m = re.exec(s); m; m = re.exec(s)) {
    if (m.index > last) out.push(s.slice(last, m.index));
    out.push(m[1] !== undefined ? { param: m[1] } : { bold: pieces(m[2], false) });
    last = m.index + m[0].length;
  }
  if (last < s.length) out.push(s.slice(last));
  return out;
}

function text(ps: Piece[], params: Record<string, unknown>): string {
  return ps.map((p) => (typeof p === 'string' ? (lang === PSEUDO ? pseudo(p) : p) : 'param' in p ? String(params[p.param] ?? `{${p.param}}`) : text(p.bold, params))).join('');
}

const wrap = (s: string) => (lang === PSEUDO ? `⟦${s}⟧` : s);

/** A message as text. */
export function t(key: MessageKey, params: Record<string, Param> = {}): string {
  return wrap(text(pieces(plurals(template(key), params), false), params));
}

/** A message as nodes: `<b>…</b>` becomes bold, and a parameter may be a node (a link, a badge). */
export function rich(key: MessageKey, params: Record<string, Param | Node> = {}): (Node | string)[] {
  const out: (Node | string)[] = [];
  const put = (ps: Piece[], into: (Node | string)[]) => {
    for (const p of ps) {
      if (typeof p === 'string') into.push(lang === PSEUDO ? pseudo(p) : p);
      else if ('param' in p) {
        const v = params[p.param];
        into.push(v instanceof Node ? v : String(v ?? `{${p.param}}`));
      } else {
        const b = document.createElement('b');
        const inner: (Node | string)[] = [];
        put(p.bold, inner);
        b.append(...inner);
        into.push(b);
      }
    }
  };
  put(pieces(plurals(template(key), params as Record<string, unknown>), true), out);
  if (lang === PSEUDO) { out.unshift('⟦'); out.push('⟧'); }
  return out;
}

// --- Numbers, dates and lists, per locale --------------------------------------------------------

const nf = new Map<string, Intl.NumberFormat>();
/** A number, with at most `digits` decimals. */
export function num(n: number, digits = 0): string {
  const k = `${locale()} ${digits}`;
  if (!nf.has(k)) nf.set(k, new Intl.NumberFormat(locale(), { maximumFractionDigits: digits }));
  return nf.get(k)!.format(n);
}

/** A number with exactly `digits` decimals ("50.8500"), for coordinates. */
export const fixed = (n: number, digits: number) => new Intl.NumberFormat(locale(), { minimumFractionDigits: digits, maximumFractionDigits: digits, useGrouping: false }).format(n);

/** Whole kilometres ("1,234"); the unit is part of the message. */
export const km = (n: number) => num(Math.round(n));

/** A share as a whole percentage ("12 %" in English, "12 %" or "12%" per locale). */
export const percent = (share: number) => new Intl.NumberFormat(locale(), { style: 'percent', maximumFractionDigits: 0 }).format(share);

/** A day, `YYYY-MM-DD` or a timestamp ("28 Nov 2026"). */
export function day(iso: string): string {
  const d = /^\d{4}-\d{2}-\d{2}$/.test(iso) ? new Date(`${iso}T00:00:00Z`) : new Date(iso);
  return d.toLocaleDateString(locale(), { day: 'numeric', month: 'short', year: 'numeric', timeZone: /^\d{4}-\d{2}-\d{2}$/.test(iso) ? 'UTC' : undefined });
}

/** A day as a <time> element: the date in the language's format, the ISO date for machines. */
export function dayEl(iso: string): HTMLTimeElement {
  const el = document.createElement('time');
  el.dateTime = iso;
  el.textContent = day(iso);
  return el;
}

/** A moment, with date and time. */
export const dateTime = (iso: string) => new Date(iso).toLocaleString(locale(), { dateStyle: 'medium', timeStyle: 'short' });

/** "a, b and c" per locale. */
export const list = (items: string[], type: 'conjunction' | 'disjunction' = 'conjunction') => new Intl.ListFormat(locale(), { style: 'long', type }).format(items);
