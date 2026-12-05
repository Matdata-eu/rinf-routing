// What's new (#338): parseChangelog reads CHANGELOG.md at build time. A unit test with no page, so
// it runs once, on the desktop project only.
import { expect, test } from '@playwright/test';
import { parseChangelog } from '../plugins/whats-new.ts';

test.beforeEach(({}, info) => test.skip(info.project.name !== 'desktop', 'no browser involved'));

const md = `# Changelog

## [Unreleased]

### Added
- Web: an About page with a disclaimer
  and what is new (#338). More detail here.
- Planner: internal timing log.
- Rules: \`trainLength\` reads the [train](docs/x.md) length; nothing else.

## [0.2.0] - 2026-11-30

### Fixed
- Journeys: staged searches fail soft (#255).

## [0.1.0] - 2026-11-01

### Changed
- QA: only internal changes.
`;

test('keeps user-facing entries, as first sentences', () => {
  const rel = parseChangelog(md);
  expect(rel).toEqual([
    {
      version: null,
      date: null,
      items: [
        { kind: 'added', text: 'An About page with a disclaimer and what is new.' },
        { kind: 'added', text: 'TrainLength reads the train length.' },
      ],
      more: 0,
    },
    { version: '0.2.0', date: '2026-11-30', items: [{ kind: 'fixed', text: 'Staged searches fail soft.' }], more: 0 },
  ]);
});

test('lists at most 8 entries and 3 releases', () => {
  const many = Array.from({ length: 11 }, (_, i) => `- Web: change ${i}.`).join('\n');
  const rels = [5, 4, 3, 2].map((n) => `## [0.${n}.0] - 2026-0${n}-01\n\n### Added\n${many}\n`).join('\n');
  const out = parseChangelog(rels);
  expect(out.map((r) => r.version)).toEqual(['0.5.0', '0.4.0', '0.3.0']);
  expect(out[0].items).toHaveLength(8);
  expect(out[0].more).toBe(3);
});
