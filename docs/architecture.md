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
| `engine/stopgap/diagnoser.py` | No-route diagnosis (`POST /api/journeys/diagnose`, until tripletrail#945) | 2 |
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

## Routing network

One named network per environment, `rr:net-hybrid`, built by `planner/rinf_routing/network/`
(ADR 0009, 0012, 0013). The build reads RINF over the union of `prod`/`uat` and materialises
every edge as an `rr:Edge` in the default graph of `net-{env}`, which routing runs on; it never
writes `prod` or `uat`:

| Level (`?c_level`) | Edges | Vertices |
|---|---|---|
| `micro` | A move into a linear element through a navigable relation, in graphs whose micro topology passes the quality gate (below). Reversal only on elements an operational point is placed on, up to 2 km long (element length + 1 km) | `<element>#fwd`, `<element>#bwd` |
| `connector` | From `<op>#dep` into, and from the elements into `<op>#arr`, for points on micro topology, cost 0 | `<op>#dep`, `<op>#arr` |
| `sol` | One edge per running track of a section of line, in the other graphs | the point's IRI |
| `border` | Links derived between infrastructure managers: same UOPID, else border points within 300 m, else a border point and the nearest point of another graph within 300 m (#269), else micro dead ends within 300 m of another graph's point | as above |

Each edge also carries `?c_track` (the rules' focus node: `pgr:focus "c_track"`),
`?c_country`, `?c_im` and `?c_speed` (km/h). On micro topology the track is the one whose net
reference lists the element the edge enters, else the one track of its navigable neighbours
(marked `rr:trackDerived`), else none; an element on several tracks gives one edge per track.

**Validity (issues #91, #92).** RINF gives an element `era:validity` with `time:hasBeginning`
and/or `time:hasEnd` (`time:inXSDDate` or `time:inXSDDateTimeStamp`); both ends are inclusive, an
open end or no validity means always. A version is its own IRI: Germany publishes the whole
network until 2026-12-31 and again from 2027-01-01, sharing `era:canonicalURI` and micro topology.
The build keeps every version (from a year before the build date on), and each edge carries the
period in which every RINF entity it names is valid (relation, elements, points, section, track)
as `rr:validFrom` / `rr:validUntil`; an element gives one edge per track version. The dates on
which some element becomes or stops being valid cut time into **validity windows**. Links are
derived per window from the points valid in it, and a link holds over the windows it was found
in. Each window is an `rr:DatedNetwork` (`rr:net-hybrid/<first day>`) whose edge query keeps the
edges valid on its first day; TripleTrail builds and caches one on its first use. The router
routes on the window of the journey date (`build.network_for`, today by default), so the rules
read the track version of that date, and no date needs a rebuild. `rr:net-hybrid` itself is the
build date's network. `/api/places` and `/api/places/nearest` return the points valid today.
TripleTrail keeps each dated network it builds in its network cache (about 160k edges each on
PROD), bounded by `--network-cache-mb` and dropped least recently used first, so many dates
cost memory up to that bound and then rebuilds (about 2 s each); size the bound once the API
takes a date (#93). The journey date is validated as an ISO date before it reaches a query.
Stopgap until TripleTrail's validity view (tripletrail#315) ships; the API date is #93.

**Micro quality gate.** A graph with micro topology is routed on it only when, over 100 fixed
pairs of operational points placed on its elements, at least as many pairs are routable on micro
topology as on its sections of line; a graph with no point placed on its elements stays on
sections of line. On PROD (2026-12-04) Norway passes (98 % against 47 %) and Lithuania does not
(17 % against 100 %). The build report lists the gate per graph. A derived link whose two ends
are one vertex (the same point published in two graphs) adds no edge.

A build:
1. reads the source edge query (`network/queries/*.rq`, over the union of RINF graphs), derives
   the links and assigns the tracks;
2. keeps the links (`urn:rr:links:{env}`) and the element tracks (`urn:rr:element-tracks:{env}`)
   in the `routing` dataset;
3. copies what the rules read from every track (`network/rule_data.py`: for each
   `compat:edgePath` of `rules/rules.ttl`, one CONSTRUCT per step over the union of RINF graphs),
   with the rules' implied values where RINF states none (derived facts, below), and loads
   `rules/rules.ttl` as the named graph `http://w3id.org/rinf-routing/graph/rules` of
   `net-{env}`, which `pgr:rules` names. A path read only for an implied value is copied only
   where it ends in the value the rule looks for: a track's `era:notApplicable` names dozens of
   parameters (6.5 M triples on PROD) and the rules look for a few (#136);
4. writes the edges and the `pgr:Network` (whose edge query reads only the default graph) into a
   named graph of `net-{env}`, adds the copied rule data to it one query at a time (Graph Store
   POST, so the build never holds it whole, #136), and moves it to the default graph in one
   update (`network/materialise.py`);
5. asks TripleTrail for `pgr:networkInfo` on `net-{env}`, which builds and caches the graph and
   reports its size and timings, and keeps the build report and data version in `routing`
   (`urn:rr:network:{env}`).

**Rebuild after a sync.** The planner checks every `RR_NETWORK_WATCH_S` seconds (300; 0 turns it
off) the worker's records in the `atlas` dataset (`RR_ATLAS_DATASET`): the data version is a
hash of the (graph, fingerprint) pairs loaded for the environment. When it differs from the
network's `rr:dataVersion`, the network is rebuilt and the report logged. Without worker records
(data loaded by hand, the test fixtures) the version is a hash of each data graph's triple count,
so a load by hand also triggers a rebuild; an environment without data is not built. The network also records the
build's `SCHEMA_VERSION` (`network/build.py`, `rr:schemaVersion`): a network built by code with
another one is rebuilt by the next refresh, so a deploy that changes what the build writes
reaches a running server without new data (#171). **Bump `SCHEMA_VERSION` in every PR that
changes what the build materialises** (edges and their attributes, the rule data, derived facts,
the networks, `data/facilities.ttl`). Errors
reading the worker's records other than a missing dataset skip the cycle. By hand: `python -m rinf_routing.network build|refresh --env prod`.

**Facilities (ADR 0015, #205).** The build reads the curated facilities from `RR_FACILITIES_PATH`
(the image's `/app/data/facilities.ttl`, else the checkout's `data/facilities.ttl`), finds the
operational points of the environment with each facility's `rr:uopid`, and writes the
facilities with `rr:atOperationalPoint` (every version of the point) into the graph
`http://w3id.org/rinf-routing/graph/facilities` of `net-{env}` (`network/facilities.py`). A
missing or broken file and an unmatched UOPID are warnings in the log and in the build report
(`facilities.unmatched`), never a failed build. The acceptance stack points the variable at
Fixtureland's own file.
**Curated network data (#225).** What RINF lacks and a journey needs, curated from public
sources: today the LHS broad-gauge line (line 65, 1520 mm, Hrubieszów LHS to Sławków Południowy
LHS), which RINF PROD does not publish. The Turtle files of `RR_CURATED_PATH` (the image's
`/app/data/curated`, else the checkout's `data/curated`) hold sections of line, their running
tracks and operational points in RINF form, each with `rr:curated true` and a `dct:source`. The
build (`network/curated.py`) turns them into section-of-line edges like the RINF ones, links
each curated point with `rr:transferTo` to the RINF points with that UOPID (level `border`, cost
0, both ways), and writes the triples, with the rules' implied values, into the default graph of
`net-{env}` and into the graph `http://w3id.org/rinf-routing/graph/curated`. Never into `prod` or
`uat`. The Reporter adds the finding "Not in RINF: curated from public sources" (unknown, so
level B at best) on every curated track. Only public facts go in: route, gauge, electrification,
lengths and positions; the rules answer unknown for the rest. When ERA publishes the data, the
file is deleted.
**IM operating languages (ADR 0016, #234).** `data/im-languages.ttl` (`RR_IM_LANGUAGES_PATH`)
lists per country, or per IM where one differs, the languages a driver needs for safety
communication: any one of them at CEFR B1 unless the entry says otherwise (Directive
2007/59/EC Annex VI as amended by (EU) 2016/882). `rinf_routing.im_languages.required(im,
country)` reads it for the driver cover. Each entry carries `rr:checked`, false until it was
checked against the IM's Network Statement.

**Vehicle filtering.** The Router routes on `net-{env}` with `pgr:vehicle <urn:rr:profile:…>`,
`pgr:rules <http://w3id.org/rinf-routing/graph/rules>` and `pgr:focus "c_track"`. The profile is
written by `engine/stopgap/profiles.py` (until tripletrail#942): an `rr:TrainProfile` holding only
the train's values for the rules' `compat:vehiclePath`s, named by the SHA-256 of those values and
written only when absent, so the same train reuses TripleTrail's cached filter. A rebuild drops
the profiles with the old default graph; the next request writes its profile again. On PROD
(2026-12-05) the build's `rule_data` stats are 37 paths, 42 queries, 3,828,025 triples and 40,703
derived ones, adding about 70 s; the whole build takes 330 s, 196 s of it TripleTrail committing
the move to the default graph, with the build process at 2.5 GB at most. A
filtered route takes under 0.2 s: Vilnius to Klaipėda routes for a 1520 mm train and not for a
1435 mm one, Kaunas to Białystok for 1435 mm only, over Rail Baltica.

**Derived facts (issue #126).** TripleTrail does not read `rr:impliedValue`, so the build writes
the implied values into `net-{env}` itself: for each implied value whose `rr:path` shares all but
its last step with the rule's `compat:edgePath`, one CONSTRUCT (`rule_data.implied_queries`) gives
the node at the end of that shared prefix the `rr:value` on the edge path's last predicate, when
the node has `rr:when` at the end of `rr:path` and no value of its own there. So a contact line
whose `era:contactLineSystemType` is "not electrified" (/40) gets `era:energySupplySystem` /40,
the energy rule's `compat:noneValue`, and an electric-only train is no longer routed over it; a
track whose `era:notApplicable` names `era:redLightsRequired` gets `era:redLightsRequired false`.
A stated value always wins: no derived triple goes next to one. The triples go into the default
graph with the copied rule data (where the filter reads them) and are also recorded in the named
graph `http://w3id.org/rinf-routing/graph/derived`, which is how to tell them from RINF; they
carry no annotation of their own. Implied values of another shape stay with the evaluator. The
build report's `rule_data.derived` counts them; on PROD (2026-12-04) 24,756 contact lines get
"not electrified" and 15,947 tracks `redLightsRequired false`, in 0.3 s. Stopgap until
tripletrail#979 ships.

**Router (`engine/tt_router.py`, issue #19).** One call searches one tier (ADR 0004) on
`net-{env}`: `pgr_KSP` with `pgr:K k` from the origin's start vertex to the destination's end
vertex (`<op>#dep` / `<op>#arr` on micro topology, the point's IRI on sections of line), or one
Dijkstra per leg when there are via points (a micro via point is two vertices, so
`pgr_dijkstraVia` does not fit; one route then). Below tier 5 it filters with the train's profile
and the tier's rules graph, which the build writes next to the rules (`network/tiers.py`):

| Tier | Admits | `pgr:rules` |
|---|---|---|
| 1 | A | every rule with `compat:whenMissing compat:Fail` (`…/graph/rules/tier-1`) |
| 2 | A, B | the rules as written (`…/graph/rules`) |
| 3 | A to C | technical rules only (`…/tier-3`) |
| 4 | A to D | non-derogable technical rules only (`…/tier-4`) |
| 5 | all | no filter |

A rule the train has no value for is not checked in any tier, so the Reporter still computes each
route's exact level. Each route comes back with its edges (the track behind each, level, country,
infrastructure manager, line speed, km from the start) and its geometry as GeoJSON, from the
`rr:geom` of the materialised edges: the element's line in the direction travelled on micro
topology, the section's line on sections of line, or a straight line between the section's
operational points where RINF has none. The journey date is not used yet (ADR 0011).

**Tiered search (`journeys/search.py`, issue #25, ADR 0014).** `POST /api/journeys` snaps the
places, runs the Router for all five tiers at once (k = 3 each) and keys each route by the
operational points it passes: the vertices on sections of line, `<op>#dep`/`<op>#arr` on micro
topology, and the points placed on each micro element, which the build writes on the micro edges
as `rr:op`. Routes with the same points keep the shorter. Each distinct route goes through the
Reporter and `journeys/report.py` into a plan; plans are ranked by level, handovers, length and
tier, and the tier 5 shortest route always stays in, at level E if need be.

**Spike 1 on PROD (ADR 0009).** On the PROD export of 2026-12-04 the hybrid network has about
161,000 edges and 89,000 vertices, builds in 1.3 s, and connects 86.5 % of random EU pairs of
operational points (17.5 % without border links). Reachability queries take 2 to 6 ms.

## Request flow: POST /api/journeys

1. Snap origin, destination and via points to network vertices (Snapper).
2. Combine each offered train into one profile (`trains.py`).
3. For tiers 1 to 5, strictest first, ask the Router for up to k routes until enough distinct
   candidates exist. Always keep the tier 5 shortest route as reference.
4. For each candidate, ask the Reporter for findings per element; group consecutive elements
   with the same findings into segments; compute levels (`levels.py`).
5. Dedupe, merge candidates that differ only inside a station, rank by level, handovers, length.
6. Return 3 to 5 plans. If none reaches the requested level, set `diagnosis_available`.

### Findings until TripleTrail reports them

TripleTrail's routing filter says whether a track is left out, not why. Until
`rail:compatibilityReport` (tripletrail#864) exists, `engine/stopgap/reporter.py` is the
Reporter: one CONSTRUCT reads from `net-{env}` every triple the rules reach from the route's
elements (the paths of `network/rule_data.py`), and a Python port of the evaluator runs the
same `compat:` rules of `rules/rules.ttl` on it, as TripleTrail compiles them, with four results
instead of two: `not_checked` (the train has no value), `unknown` (the track has none, where
TripleTrail lets it pass), `fail` and `pass`. Its passes and failures agree with the filter, so
a routed track never shows a failure the router did not see. Each rule's four cases in
`rules/tests/` run against it (`planner/tests/test_evaluator.py`). The Atlas constructs beyond
`compat:` (#58) are added to it, and to TripleTrail, together. When TripleTrail's report ships,
a `tt_reporter.py` asks for it and the stopgap module is deleted; the cases stay as the test.

### Staged journeys until TripleTrail searches layers

TripleTrail has no layered search yet (tripletrail#947). Until it does,
`engine/stopgap/staged.py` is the StagedSearch (ADR 0015). It makes one
`pgr_dijkstraCostMatrix` call per train, under that train's vehicle profile and the tier's
rules, between the origin, the destination and the handover places. Spike #201 measured about
3 ms warm on PROD for 40 places. A label-setting Dijkstra then runs in memory over
(place, train, handovers used). The handover kind comes from the trains' groups, and its fixed
cost from `RR_COST_*_KM`. The search keeps the cheapest sequence for each handover count and
each set of handover places. A sequence alternates one matrix hop and one handover, because a
matrix entry is already a shortest path. The Router then fetches each leg in full.

The handover places come from `journeys/candidates.py` (#204):

- the curated facilities that the build matched into `net-{env}` (#205);
- with `handover_at_stations` on, stations, freight terminals, shunting yards, technical change points and border points, for a traction change;
- stations, for a change of trains;
- the frontier places of the no-route diagnosis.

They must lie within `RR_HANDOVER_CORRIDOR_KM` (200) of the tier-5 route, after that route is simplified to about 5 km. The list is capped at 40, ranked frontier first, then facilities, border points, freight terminals and stations, and nearest first within each group.

## Workstreams for parallel builders

To keep three builders from colliding, issues are cut along these lanes. A PR stays inside one
lane unless the issue says otherwise; a contract change (`models.py`) is its own small PR.

| Lane | Paths | First issues |
|---|---|---|
| **Network and routing** | `planner/rinf_routing/network/`, `engine/tt_router.py`, `engine/snapper.py` | Spikes 1 and 2, era-sol network on the sample, snapping, Router on one tier |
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
