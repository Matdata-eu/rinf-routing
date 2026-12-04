# 0002. Four services, TripleTrail as the only backend, repository layout

**Status:** Accepted (2026-12-04)

## Context
RINF Atlas 2.x already runs on TripleTrail alone with a worker that syncs ERA. The new app needs
the same data, routing (which TripleTrail ships) and map tiles (which TripleTrail serves).

## Decision
Four services in one compose file:

| Service | Source | Role |
|---|---|---|
| `tripletrail` | `ghcr.io/matdata-eu/tripletrail` (pinned) | Data, routing, rule filtering, tiles, search |
| `worker` | `ghcr.io/matdata-eu/rinf-atlas-worker`, unchanged | ERA sync, validation, ERATV lookups |
| `planner` | `planner/` | Journey orchestration, reports, diagnosis, exports |
| `web` | `web/` | Single-page app; nginx proxies `/api/` to the planner and `/tt/` read-only to TripleTrail |

The planner and web only read TripleTrail, except the planner's own graphs in the `routing`
dataset (rules, networks, border links, facilities). Nothing queries ERA live.

Repository layout: `planner/`, `web/`, `rules/`, `ontology/`, `docs/`, `planning/` (roadmap, decisions, agent roles),
`tests/` (QA acceptance scenarios and fixtures), `scripts/`, `.github/`.

RINF Routing may point at the TripleTrail of an existing RINF Atlas deployment
(`RR_TRIPLETRAIL_URL`) instead of running its own.

## Consequences
A worker change is made in rinf-atlas, not copied here. Missing engine features are TripleTrail
issues (ADR 0006).

## Alternatives
A fork of RINF Atlas: mixes the two products' UIs, which is what this app exists to avoid.
