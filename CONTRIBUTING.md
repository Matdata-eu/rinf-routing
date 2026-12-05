# Contributing

RINF Routing is proprietary software of Matdata (see [LICENSE](LICENSE)). It takes no outside
contributions: pull requests and patches from outside the team are closed unread. Report a
problem with the public demo to Matdata instead.

This guide is for the team.

Read [docs/architecture.md](docs/architecture.md) and the [decision records](planning/decisions/README.md)
first. If an issue conflicts with an accepted ADR, the ADR wins: say so on the issue.

## Picking up work

1. Pick an item in **Ready** on the [RINF apps board](https://github.com/orgs/Matdata-eu/projects/4)
   that has no Worker, and claim it (`.github/board.sh <repo>#<n> 'Worker=<you>; Status=In progress'`
   and a comment `Claimed by <you>.`).
2. Branch, and open a draft pull request early. Its body names the issue on a line of its own:
   `Closes Matdata-eu/<repo>#<n>`, or `Part of Matdata-eu/<repo>#<n>` for one step.

## Layout

| Path | |
|---|---|
| `planner/` | FastAPI planner (`rinf_routing`), its tests and the generated `openapi.json` |
| `web/` | TypeScript + MapLibre app, served by nginx; browser tests in `web/e2e/` |
| `rules/` | `rules.ttl`, the single rule set (ADR 0005), vendored from the public rinf-routing-rules repository at the tag in `rules/PIN`: change rules there, then run `scripts/sync-rules.sh <tag>` (#440) |
| `ontology/` | `rr.ttl`, the app vocabulary |
| `tests/` | QA's acceptance scenarios and fixture networks |
| `docs/` | architecture, ADRs, API, URL contract |
| `planning/` | Roadmap, decision records (`decisions/`), agent roles (`agents/`) |

## Running locally

```sh
cp .env.example .env          # set RR_TRIPLETRAIL_TOKEN
docker compose up -d --build  # TripleTrail, worker, planner, web on :8090
```

Planner alone: `cd planner && pip install -e '.[dev]' && uvicorn rinf_routing.main:app --reload`.
Web alone: `cd web && npm ci && npm run dev` (proxies `/api` to :8000 and `/tt` to :7878).

## Checks (CI runs the same)

```sh
pip install -e './planner[dev]'
ruff check planner && ruff format --check planner
pytest -q planner
(cd web && npm ci && npm run gen:api && npm run build)   # gen:api must leave no diff
bash scripts/check-commits.sh
```

## Rules for every PR

- Commits follow [Conventional Commits](https://www.conventionalcommits.org):
  `feat(planner): …`, `fix(web): …`, `docs(decisions): …`. Scopes: `planner`, `web`, `rules`,
  `network`, `journeys`, `ontology`, `ci`, `deps`, `decisions`, `qa`.
- Agents commit as Mathias and add no Co-Authored-By or other attribution, in commits or PR
  bodies (`planning/agents/00-project-instructions.md`).
- The PR body names its issue on its own line: `Closes Matdata-eu/rinf-routing#<n>`, or
  `Part of …` for one step. A chore without an issue gets the label `no-issue`.
- Stay in one lane (docs/architecture.md, "Workstreams"). A contract change is its own PR.
- A contract change runs `npm run gen:api` and commits `openapi.json` and `types.ts`.
- Nothing queries ERA live. Nothing but `tripletrail.py` talks to TripleTrail.
- No vehicle, train or driver data in logs or in TripleTrail (ADR 0007).
- Ported code names its RINF Atlas source path and commit in a header comment.
- Under about 400 changed lines.
- A user-visible change updates the docs and `CHANGELOG.md` (Unreleased).
- A change to what the network build writes into `net-{env}`, `data/facilities.ttl` included, bumps `SCHEMA_VERSION` in
  `planner/rinf_routing/network/build.py`, so running servers rebuild (#171).

## TripleTrail

Found a TripleTrail bug or a missing feature? File it here with the label `tripletrail` and a
reproduction on public RINF data. It is filed in the TripleTrail repository after Mathias's
review. Until it ships, a temporary implementation goes in `planner/rinf_routing/engine/stopgap/`
(ADR 0006).

## Releasing

1. On main, rename `## Unreleased` in `CHANGELOG.md` to `## [X.Y.Z] - YYYY-MM-DD` and start a new,
   empty `## Unreleased` above it. What's new on the About page lists the release from that section.
2. Make the release on GitHub's Releases page with a new tag `vX.Y.Z` on main, and leave the notes empty.
3. The Release notes workflow (`.github/workflows/release-notes.yml`) fills them in from that
   `CHANGELOG.md` section and the Conventional Commits since the previous tag
   (`.github/scripts/release-notes.sh`). To redo them, run the workflow by hand with the tag and `overwrite`.
