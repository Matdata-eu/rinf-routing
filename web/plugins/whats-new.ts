// What's new (#338): a short list per release, read from the repository's CHANGELOG.md when the
// app is built, so the bundle carries only the list and not the whole file. Only changes people
// see in the app (Web, Rules, Journeys, Network); each as its first sentence, without issue refs.
import { readFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import type { Plugin } from 'vite';

export interface Release {
  /** The version, or null for changes not released yet. */
  version: string | null;
  date: string | null;
  items: { kind: string; text: string }[];
  /** How many more user-facing entries the release has than are listed. */
  more: number;
}

const AREAS = /^(Web|Rules|Journeys|Network):\s*/;
const MAX_RELEASES = 3;
const MAX_ITEMS = 8;

function plain(md: string): string {
  return md
    .replace(/\[([^\]]+)\]\([^)]*\)/g, '$1')
    .replace(/`([^`]*)`/g, '$1')
    .replace(/\*\*([^*]+)\*\*/g, '$1')
    .replace(/\s+/g, ' ')
    .trim();
}

function firstSentence(s: string): string {
  const cut = s.search(/[.;:](\s|$)/);
  let out = cut > 0 ? s.slice(0, cut) : s;
  out = out.replace(/\s*\((?:[^()]*#\d+[^()]*)\)\s*$/, '').replace(/[.;:,]$/, '');
  return `${out.charAt(0).toUpperCase()}${out.slice(1)}.`;
}

export function parseChangelog(md: string): Release[] {
  const releases: Release[] = [];
  let rel: (Release & { all: { kind: string; text: string }[] }) | null = null;
  let kind = '';
  let entry: string[] | null = null;
  const flush = () => {
    if (rel && entry) {
      const text = plain(entry.join(' '));
      if (AREAS.test(text)) rel.all.push({ kind, text: firstSentence(text.replace(AREAS, '')) });
    }
    entry = null;
  };
  for (const line of md.split(/\r?\n/)) {
    const head = /^## \[?([^\]\s]+)\]?(?:\s*-\s*(\d{4}-\d{2}-\d{2}))?/.exec(line);
    if (head) {
      flush();
      rel = { version: /^unreleased$/i.test(head[1]) ? null : head[1], date: head[2] ?? null, items: [], more: 0, all: [] };
      releases.push(rel);
      continue;
    }
    const sub = /^### (\w+)/.exec(line);
    if (sub) { flush(); kind = sub[1].toLowerCase(); continue; }
    if (line.startsWith('- ')) { flush(); entry = [line.slice(2)]; continue; }
    if (entry && /^\s+\S/.test(line)) entry.push(line.trim());
    else flush();
  }
  flush();
  return releases
    .filter((r) => (r as Release & { all: unknown[] }).all.length)
    .slice(0, MAX_RELEASES)
    .map((r) => {
      const all = (r as Release & { all: Release['items'] }).all;
      return { version: r.version, date: r.date, items: all.slice(0, MAX_ITEMS), more: Math.max(0, all.length - MAX_ITEMS) };
    });
}

/** `virtual:whats-new`: the releases from CHANGELOG.md (RR_CHANGELOG, else the repository's). */
export function whatsNew(): Plugin {
  const id = 'virtual:whats-new';
  const file = resolve(process.env.RR_CHANGELOG ?? resolve(dirname(fileURLToPath(import.meta.url)), '..', '..', 'CHANGELOG.md'));
  return {
    name: 'rr-whats-new',
    resolveId: (x) => (x === id ? `\0${id}` : null),
    load(x) {
      if (x !== `\0${id}`) return null;
      this.addWatchFile(file);
      let md = '';
      try { md = readFileSync(file, 'utf8'); } catch { this.warn(`${file} not found: What's new stays empty`); }
      return `export default ${JSON.stringify(parseChangelog(md))};`;
    },
  };
}
