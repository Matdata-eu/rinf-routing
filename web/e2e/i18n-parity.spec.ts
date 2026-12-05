import { globSync } from 'node:fs';
import { expect, test } from './fixtures';
import { en } from '../src/i18n/en';

// Every language in src/i18n/locales has exactly the keys of en.ts (#448), and each message the
// same parameters, the same bold markup, and plural blocks with an `other` form. A missing or
// extra key also fails the typecheck: each file is a Record<MessageKey, string>.
const LOCALES = globSync('src/i18n/locales/*.ts', { cwd: new URL('..', import.meta.url).pathname }).map((p) => p.replace(/^.*\/([^/]+)\.ts$/, '$1')).sort();

/** The names a message reads: `{name}` and `{name, plural, …}`, wherever they are; not a plural
 *  form's text such as `one {Train}`. */
const params = (s: string) => [...new Set([...s.matchAll(/(?<!(?:zero|one|two|few|many|other|=\d+)\s*)\{(\w+)(?=[,}])/g)].map((m) => m[1]))].sort();
const bold = (s: string) => (s.match(/<\/?b>/g) ?? []).join('');
/** Each plural block's forms, e.g. ['one', 'other']; a block without `other` would show nothing. */
function plurals(s: string): string[][] {
  const out: string[][] = [];
  for (const m of s.matchAll(/\{\w+, plural,/g)) {
    let depth = 1; let i = m.index! + m[0].length; const forms: string[] = [];
    while (i < s.length && depth > 0) {
      if (depth === 1) {
        const f = /^\s*(=\d+|zero|one|two|few|many|other)\s*\{/.exec(s.slice(i));
        if (f) { forms.push(f[1]); i += f[0].length; depth++; continue; }
      }
      if (s[i] === '{') depth++;
      else if (s[i] === '}') depth--;
      i++;
    }
    out.push(forms);
  }
  return out;
}

test('the languages are German, French and Dutch', () => {
  expect(LOCALES).toEqual(['de', 'fr', 'nl']);
});

for (const code of LOCALES) {
  test(`${code}: every key of en.ts, with the same parameters, bold and plurals`, async () => {
    const messages: Record<string, string> = (await import(`../src/i18n/locales/${code}.ts`)).default;
    expect(Object.keys(messages).sort()).toEqual(Object.keys(en).sort());
    const bad: string[] = [];
    for (const [key, source] of Object.entries(en) as [string, string][]) {
      const m = messages[key];
      if (!m.trim()) bad.push(`${key}: empty`);
      if (params(m).join() !== params(source).join()) bad.push(`${key}: parameters ${params(m)} instead of ${params(source)}`);
      if (bold(m) !== bold(source)) bad.push(`${key}: bold ${bold(m)} instead of ${bold(source)}`);
      // A language may need more or fewer plural blocks than English, but each must end in other.
      for (const f of plurals(m)) if (!f.includes('other')) bad.push(`${key}: a plural block without other`);
    }
    expect(bad).toEqual([]);
  });
}
