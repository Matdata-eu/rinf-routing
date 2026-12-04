# Architecture

RINF Routing answers "how do I move this cargo or these passengers from A to B by rail?". The
route compatibility check is one step of that answer. Source: the plan "Railway routing
application: plan" (2026-12-04). Decisions: [planning/decisions/](../planning/decisions/README.md).

```
ERA ──> worker (rinf-atlas image) ──> TripleTrail ──┬── planner (FastAPI) ── /api/ ──┐
                                      prod, uat,    │                                ├── web (nginx + MapLibre)
                                      routing,atlas └── /tt/{env}/ tiles, search ────┘
```

| Service | Reads | Writes |
|---|---|---|
| worker | ERA | RINF graphs, validation reports, ERATV types |
| planner | TripleTrail (`prod`, `uat`) | `net-prod`, `net-uat` (materialised routing network, rules, vehicle profiles; ADR 0013) and `routing` (network versions, border links, facilities) |
| web | planner, TripleTrail tiles and search (GET only) | browser storage only |

## Tools around it

| Tool | Job |
|---|---|
| RINF Atlas | Explore the whole network |
| RINF Describe | Explain one element |
| Routebook | Describe one route for a driver |
| **RINF Routing** | Decide which route and which train |

The app links to the others for the element or route at hand and does not copy their features
(facets, data-quality rings, raw exports, TEN-T views stay in Atlas).

## Planner modules

`planner/rinf_routing/`:

| Module | Owns | Phase |
|---|---|---|
| `models.py` | The HTTP contract (ADR 0008) | 0 |
| `levels.py` | Rule results to levels, aggregation, tiers (ADR 0004). The only place a level is computed | 0 |
| `config.py` | `RR_*` settings | 0 |
| `tripletrail.py` | The only HTTP client to TripleTrail (ADR 0006) | 0 |
| `engine/` | Protocols: Snapper, Router, Reporter, Diagnoser, StagedSearch; `engine/tt_*.py` TripleTrail implementations; `engine/stopgap/` temporary ones, each naming its TripleTrail issue | 1 to 3 |
| `network/` | Named networks: SPARQL edge queries in `network/queries/*.rq`, border-link derivation, network build and refresh after a sync | 0 to 1 |
| `rules/` | Load `rules/rules.ttl`, rule metadata for `/api/meta`, the evaluator ported from RINF Atlas, message templates | 1 |
| `trains.py` | Combine a train's vehicles into one profile with `set_by` (port of Atlas's combination) | 1 |
| `journeys/` | Tiered search, dedupe and rank, segmenting, plan assembly | 1 |
| `diagnose/` | No-route diagnosis | 2 |
| `exports/` | PDF, CSV, GeoJSON, Turtle | 2 |
| `staged/` | Handover search over train configurations | 3 |
| `drivers/` | Driver coverage on a plan (request-scoped, never stored) | 4 |
| `eratv/` | ERATV lookups, proxied from the worker as in Atlas | 1 |
| `main.py` | FastAPI app; thin endpoints only | 0 |

## Web modules

`web/src/`:

| Path | Owns |
|---|---|
| `api/types.ts` | Generated contract (do not edit) |
| `api/client.ts` | Typed fetch wrapper |
| `api/fixtures/` | Example responses, so screens are built before the planner endpoint exists |
| `screens/` | One module per screen: `plan`, `plans`, `plan-detail`, `train`, `vehicle`, `network`, `drivers` |
| `ui/` | Shared widgets: level badge and legend (`levels.ts`), strip, dialogs, tour, What's new, About, Datasets |
| `state/` | Browser storage of vehicles, trains, journeys, drivers; `url.ts` for links (`docs/urls.md`) |
| `map/` | MapLibre setup, base layers, route and segment layers |

Modules ported from RINF Atlas keep their name and a header comment with the Atlas path and
commit they came from.

## Network (spike 1 on PROD, ADR 0009)

One TripleTrail network, `rr:net-hybrid`: micro topology for graphs that pass the quality gate
(Norway on PROD), sections of line elsewhere, joined by derived border links. On the PROD export
of 2026-12-04 it has about 161,000 edges and 89,000 vertices, builds in 1.3 s, and connects
86.5 % of random EU pairs of operational points (17.5 % without border links). Reachability
queries take 2 to 6 ms. Reversal is allowed on operational-point elements up to 2 km.

## Request flow: POST /api/journeys

1. Snap origin, destination and via points to network vertices (Snapper).
2. Combine each offered train into one profile (`trains.py`).
3. For tiers 1 to 5, strictest first, ask the Router for up to k routes until enough distinct
   candidates exist. Always keep the tier 5 shortest route as reference.
4. For each candidate, ask the Reporter for findings per element; group consecutive elements
   with the same findings into segments; compute levels (`levels.py`).
5. Dedupe, merge candidates that differ only inside a station, rank by level, handovers, length.
6. Return 3 to 5 plans. If none reaches the requested level, set `diagnosis_available`.

## Workstreams for parallel builders

To keep three builders from colliding, issues are cut along these lanes. A PR stays inside one
lane unless the issue says otherwise; a contract change (`models.py`) is its own small PR.

| Lane | Paths | First issues |
|---|---|---|
| **Network and routing** | `planner/rinf_routing/network/`, `engine/tt_router.py`, `engine/tt_snapper.py` | Spikes 1 and 2, era-sol network on the sample, snapping, Router on one tier |
| **Rules and findings** | `rules/`, `planner/rinf_routing/rules/`, `trains.py`, `engine/stopgap/reporter.py` | Port the 29 Atlas rules with classes, the evaluator port, train combination, `/api/meta` rules |
| **Web** | `web/` | Shell and map, port train editor and vehicle editor with ERATV, Plan form, Plans cards on fixtures, URL state |

`journeys/` joins the first two lanes and starts once a Router and a Reporter exist. QA owns
`tests/`, `docs/qa/` and `.github/workflows/acceptance.yml`.

## Conventions

- Conventional Commits, checked in CI (`scripts/check-commits.sh`).
- Python: ruff lint and format, type hints everywhere, async for I/O. No module but
  `tripletrail.py` imports httpx for TripleTrail.
- SPARQL lives in `.rq` files next to the module that runs them, never inlined in long strings.
- Settings are `RR_*` environment variables, read only in `config.py`.
- No request body, vehicle or driver data in logs (ADR 0007).
- A user-visible change updates `docs/` (api.md, urls.md) in the same PR.
- PRs under about 400 changed lines; split rather than grow.

## Glossary

| Term | Meaning |
|---|---|
| Journey request | Origin, destination, via, avoid, date, trains offered, options |
| Plan | One way to do the journey: legs, handovers, a level |
| Leg | Part of a plan run by one train configuration |
| Handover | Traction change, transloading or change of trains between legs |
| Segment | Consecutive route elements with the same findings; the unit of display |
| Finding | One rule's result on one segment, with a sentence |
| Level | A to E (ADR 0004) |
| Tier | Search with a rule set that leaves out edges below a level |
| Network level | micro, section of line, border link, connector |
