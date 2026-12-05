# Backlog draft

> Created as issues on 2026-12-04: trackers #9 (Foundations), #10 (Route from A to B), #11 to #14 (0.2.0 to 1.0.0), sub-issues #15 to #35 and #37, TripleTrail dependencies #36. The issues are the reference now; this file stays as the record of the breakdown.

Drafted by the PM from `docs/PLAN.md` on 2026-12-04. Nothing here is created as an issue until
Mathias has answered the questions at the end. Effort: L = Low, M = Medium. Every item will get
Goal, Acceptance criteria, Out of scope, Test plan and Docs to update when it is created; the
lines below are the gist.

`nd` marks `needs-design` (the Architect reviews before builders start).

## 0.1.0 Tracker: Foundations (plan phase 0)

| # | Title | Effort | Depends | Notes |
|---|---|---|---|---|
| F1 | `chore: repository scaffold (compose, planner, web, CI)` | M | | nd. Compose with TripleTrail and the RINF Atlas worker image; FastAPI planner skeleton with `/api/meta`; Vite + MapLibre web skeleton; CI with lint and tests; CONTRIBUTING checks |
| F2 | `spike(routing): hybrid network on PROD, connectivity and border links` | M | F1 | Build `micro`, `sol` and hybrid networks; connectivity per country and across borders with Routebook's border-link rule; settle the reversal rule. Output: decision record |
| F3 | `spike(routing): track behind an edge on Norway micro topology` | L | F1 | Confirms the focus node the rules use |
| F4 | `spike(routing): request-scoped vehicle vs TripleTrail filter caches` | L | F1 | Gap 3. Output: numbers and a `tripletrail` issue if caches drop |
| F5 | `docs(rules): rule classification and the rr: vocabulary` | M | Mathias's classification | nd. `ontology/rr.ttl`: category, derogable, scope, message template, mitigation |
| F6 | `feat(rules): one rule file from RINF Atlas's compatibility.ttl with rr: annotations` | M | F5 | All 29 characteristics with English message templates |
| F7 | `feat(planner): port the RINF Atlas evaluator with four results per rule` | M | F6 | Pass, fail, unknown, not checked; runs on a list of tracks |
| F8 | `feat(planner): port train combination and ERATV lookup` | M | F1 | `/api/trains/combine`, `/api/eratv/*`, unchanged behaviour |

## 0.1.0 Tracker: Route from A to B (plan phase 1)

| # | Title | Effort | Depends | Notes |
|---|---|---|---|---|
| R1 | `feat(planner): network build and border-link derivation after each sync` | M | F2 | |
| R2 | `feat(planner): place search and snapping to micro topology or sections` | M | R1 | `/api/places`, net point then net area reference |
| R3 | `feat(planner): tiered search over five rule sets` | M | R1, F7 | nd. One TripleTrail route call per tier |
| R4 | `feat(planner): rank, deduplicate and merge candidates` | M | R3 | Three to five plans, shortest always included |
| R5 | `feat(planner): candidate report: segments, outcome level, findings as sentences` | M | F7, R3 | `POST /api/journeys` returns the plan structure |
| R6 | `feat(web): Plan screen (origin, destination, via, train, options)` | M | F1, R2 | |
| R7 | `feat(web): Plans screen with cards and routes coloured by level` | M | R5, R6 | |
| R8 | `feat(web): Plan detail with findings grouped by segment` | M | R7 | |
| R9 | `feat(web): vehicle editor with ERATV lookup (port)` | M | F8 | |
| R10 | `feat(web): train builder (port)` | M | R9 | |
| R11 | `feat(web): shareable link contract, JSON and Turtle import and export` | M | R6, R10 | |
| R12 | `feat(web): Datasets dialog with the routing column` | L | F1 | |
| R13 | `test(e2e): Oslo S to Bergen and Antwerp to Milan milestone journeys` | M | R8 | The release's exit check |

## 0.2.0 Tracker: Explain and compare (plan phase 2)

Strip along the route; suggestions from mitigations; no-route diagnosis (map and words); vehicle
alternatives matrix; via and avoid; validity date; Network view in five levels; plan exports
(PDF, CSV, GeoJSON, Turtle); visual parameter cards. Plus `rinf-atlas`: read the shared rule file
instead of its own `compatibility.ttl`. About 10 issues, broken down when 0.1.0 is half done.

## 0.3.0 Tracker: Staged journeys (plan phase 3)

Traction and load roles in the train builder; several trains per request; facilities (curated
list, user additions, primary location codes); handover search with cost matrices; the ERA
presentation journey as end-to-end test.

## 0.4.0 Tracker: Driver analysis (plan phase 4)

Driver table with import and export; route knowledge picked on the map; coverage per leg and a
proposed cover.

## 1.0.0 Tracker: Hardening and launch (plan phase 5)

Tour, What's new, About and disclaimer, privacy page; accessibility pass and phone layout;
end-to-end suite and planner load test; architecture, API, URL contract and rule authoring docs;
demo instance on the Hetzner server. Plus `rinf-atlas`: replace its vehicle check with a link to
the Network view (after 0.2.0), and `rinf-routebook`: open a chosen plan's route.

## Board and process (no release)

| # | Title | Effort | Notes |
|---|---|---|---|
| P1 | `ci: Board hygiene workflow for the RINF apps board` | M | Port from TripleTrail: expire claims, Done on close, Epic for issues with sub-issues |
| P2 | `ci: add project, issue-type and PR-link workflows to rinf-atlas, rinf-routebook, rinf-describe` | L | Pull requests opened with this setup |

## TripleTrail gaps (held for Mathias)

The 13 gaps of the plan become `tripletrail`-labelled issues in rinf-routing so they are on the
board. None is filed in tripletrail until Mathias says which. The plan recommends gaps 3 and 10
first, then the two additions to tripletrail#864 (unknown as a third result, rule classes kept
through compilation).

## Questions for Mathias

1. **Rule classification** (plan, "Proposed classification of the existing rules"): accept the
   table as it is, or which rules move?
2. **TripleTrail issues:** file gaps 3 and 10 and the #864 additions now, or hold until the
   phase 0 spikes have numbers (my recommendation: hold gap 3 until spike F4, file 10 and the
   #864 additions now)?
3. **The plan's decisions table** (Atlas keeps its check until 0.2, one shared TripleTrail,
   Python planner, open edition, no accounts in 1.0, MIT licence (superseded 2026-12-05: closed source, #420) and the name RINF Routing):
   accept the recommendations?
4. **Releases:** phases map to 0.1.0 (phases 0 and 1), 0.2.0, 0.3.0, 0.4.0 and 1.0.0. OK?
