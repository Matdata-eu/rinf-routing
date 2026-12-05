// Finds user-facing text written into the code instead of the message catalogue (#259). A rough
// scanner, not a parser: it lists string literals (template literals by their fixed parts) that
// read like words for people, and leaves out what is code: imports, keys, CSS classes, ids,
// selectors, event names, URLs, and arguments of t() and rich(). A line that must keep its text
// says why with `// i18n-ok`.
import { readFileSync } from 'node:fs';

export interface Literal { line: number; text: string; before: string; after: string }

/** String literals of a TypeScript file, comments skipped; `${…}` parts of a template become {}. */
export function literals(src: string): Literal[] {
  const out: Literal[] = [];
  let i = 0;
  let line = 1;
  const stack: number[] = []; // brace depth of each template `${` we are inside
  let depth = 0;
  const lineAt = (k: number) => src.slice(0, k).split('\n').length;
  function readQuoted(q: string) {
    const start = i;
    i++;
    let text = '';
    while (i < src.length && src[i] !== q) {
      if (src[i] === '\\') { text += src[i + 1]; i += 2; continue; }
      if (src[i] === '\n') break;
      text += src[i++];
    }
    i++;
    out.push({ line: lineAt(start), text, before: src.slice(Math.max(0, start - 40), start), after: src.slice(i, i + 3) });
  }
  function readTemplate(start: number, prefix: string) {
    // From after a backtick or a `}` closing an expression, up to the next `${` or backtick.
    let text = prefix;
    while (i < src.length) {
      if (src[i] === '\\') { text += src[i + 1]; i += 2; continue; }
      if (src[i] === '`') { i++; out.push({ line: lineAt(start), text, before: src.slice(Math.max(0, start - 40), start), after: src.slice(i, i + 3) }); return; }
      if (src[i] === '$' && src[i + 1] === '{') { i += 2; text += '{}'; stack.push(depth); depth++; pending.push({ start, text }); return; }
      text += src[i++];
    }
  }
  const pending: { start: number; text: string }[] = [];
  /** A regular expression literal: skipped, quotes inside it are not strings. */
  function skipRegex() {
    i++;
    let inClass = false;
    while (i < src.length && src[i] !== '\n') {
      const ch = src[i];
      if (ch === '\\') { i += 2; continue; }
      if (ch === '[') inClass = true;
      else if (ch === ']') inClass = false;
      else if (ch === '/' && !inClass) { i++; break; }
      i++;
    }
  }
  while (i < src.length) {
    const c = src[i];
    if (c === '\n') { line++; i++; continue; }
    if (c === '/' && src[i + 1] === '/') { while (i < src.length && src[i] !== '\n') i++; continue; }
    if (c === '/' && src[i + 1] === '*') { i = src.indexOf('*/', i + 2) + 2; continue; }
    if (c === '/' && /[(,=:[!&|?{};]\s*$|^\s*$|\breturn\s*$/.test(src.slice(Math.max(0, i - 20), i))) { skipRegex(); continue; }
    if (c === '\'' || c === '"') { readQuoted(c); continue; }
    if (c === '`') { const start = i; i++; readTemplate(start, ''); continue; }
    if (c === '{') { depth++; i++; continue; }
    if (c === '}') {
      depth--;
      i++;
      if (stack.length && stack[stack.length - 1] === depth) {
        stack.pop();
        const p = pending.pop()!;
        readTemplate(p.start, p.text);
      }
      continue;
    }
    i++;
  }
  void line;
  return out;
}

/** Context before a literal that marks it as code. */
const CODE_BEFORE = [
  /\b(?:t|rich)\(\s*$/, /\bimport\s*\(?\s*$/, /\bfrom\s*$/, /\bimport\s+[^;]*$/,
  /(?:querySelector(?:All)?|closest|getElementById|matches|addEventListener|removeEventListener|createElement(?:NS)?|setAttribute|getAttribute|removeAttribute|hasAttribute|toggleAttribute|dispatchEvent|getItem|setItem|removeItem|matchMedia|Event|getLayer|getSource|addLayer|addSource|setPaintProperty|setLayoutProperty|setFilter|on|off|once)\(\s*$/,
  /(?:class|className|style|id|href|type|role|rel|name|value|for|lang|accept|autocomplete|inputmode|pattern|download|src|method|key|kind|tabindex|'aria-(?:describedby|labelledby|controls|haspopup|live|current|expanded|selected|hidden|pressed|modal|invalid|required|sort|owns|activedescendant|autocomplete|atomic)'|'data-[\w-]+')\s*:\s*[^,{}]*$/,
  /\.(?:value|className|id|dataset\.\w+)\s*=\s*[^;]*$/,
  /console\.\w+\(\s*$/, /(?:===|!==|==|!=|case)\s*$/, /\bnew URL\(\s*$/, /\bfetch\(\s*$/,
];

/** Reads as text for people: two words, a capitalised word, or a sentence end. */
export function looksLikeText(s: string): boolean {
  const plain = s.replace(/\{\}/g, ' ').trim();
  // A template that puts a word next to a value: "{} suggestions", "{} km".
  const parts = s.split('{}');
  if (parts.length > 1 && !/^[#./]|^--|:\/\//.test(s) && parts.some((part, i) => !/[=&?]/.test(part)
    && ((i > 0 && /^\s+[A-Za-z]{2,}/.test(part)) || (i < parts.length - 1 && /[A-Za-z]{2,}\s+$/.test(part))))) return true;
  if (!/[A-Za-z]{2,}/.test(plain)) return false;
  if (/^</.test(plain)) return false; // fixed markup (icons)
  if (/^(?:https?:|mailto:|data:|#|\.|\/|[\w-]+:\/\/)/.test(plain)) return false; // URLs, selectors, paths
  if (/^[\w.-]+$/.test(plain) && !/^[A-Z][a-z]+$/.test(plain)) return false; // keys, ids, classes
  if (/^[a-z][\w-]*(?:\s+[a-z][\w-]*)*$/.test(plain) && /-/.test(plain)) return false; // class lists
  if (/^[\d\s.,%a-z()-]+$/.test(plain) && /\d/.test(plain)) return false; // CSS values ("1px solid")
  if (/^[A-Z]{2,}(?:\s|$)/.test(plain) && plain.length <= 5) return false; // codes: PROD, UAT, CSV
  return /[A-Za-z]{2,}\s+[A-Za-z]{2,}/.test(plain) || /^[A-Z][a-z]+/.test(plain) || /[.:?!…]$/.test(plain);
}

export interface Finding { file: string; line: number; text: string }

export function scan(file: string): Finding[] {
  const src = readFileSync(file, 'utf8');
  const lines = src.split('\n');
  return literals(src)
    .filter((l) => looksLikeText(l.text))
    .filter((l) => !CODE_BEFORE.some((re) => re.test(l.before)))
    .filter((l) => !(/^\s*:/.test(l.after) && /[{,]\s*$/.test(l.before))) // object keys: { 'Key': … }
    .filter((l) => !/i18n-ok/.test(lines[l.line - 1] ?? ''))
    .map((l) => ({ file, line: l.line, text: l.text }));
}
