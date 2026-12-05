
# Railway routing application: plan

> Snapshot of the plan document, refreshed on 4 December 2026 after Mathias's answers (decisions table agreed, inferred links between networks, state date, PROD/UAT switch, topology check). The source is the plan document; where `planning/decisions/` differs, the decision record wins. Diagrams of the original are not reproduced here.

2026-12-04 · Mathias Vanden Auweele


## Summary

The plan is a new application, working name **RINF Routing**, in its own repository (`Matdata-eu/rinf-routing`), that answers "how do I move this cargo or these passengers from A to B?" and treats the route compatibility check as one step of that answer. TripleTrail is its only backend for data, routing and map tiles. RINF Atlas stays the tool for exploring the whole network, Routebook the tool for what a driver meets along a route, and RINF Describe the page behind every element.

The six decisions that shape everything else:

1. **Journey first.** The home screen asks for an origin, a destination and a train. The result is a ranked list of journey plans, each with its route, its outcome level and plain sentences for every finding. The EU-wide section-of-line view stays available as a second mode.
2. **Route on the best topology each country publishes.** Only a few countries publish micro topology in RINF today (Norway and Lithuania in the October 2026 export). The router therefore uses a hybrid network: micro topology where it exists, sections of line with their individual tracks elsewhere, joined by links inferred from shared and nearby border points, and every result says which level it was computed on.
3. **One rule set in SHACL, classified.** The 29 characteristics of RINF Atlas's `compatibility.ttl` move to one rule file. Each rule gains a category (technical or operational), a statement of whether exceptional transport can lift it, a message template and a mitigation hint. The five outcome levels are computed from these classes, never hard-coded.
4. **Search in tiers, then explain.** The planner asks TripleTrail for the best route under progressively stricter rule sets, reports each candidate rule by rule, and when nothing connects it shows where the network is cut and by which rule.
5. **Transloading and traction change are a search over train configurations.** A journey may switch from one configuration to another at an eligible operational point. Driver compatibility is a secondary analysis on top of a chosen plan.
6. **Generic network features go into TripleTrail, domain orchestration stays in the app.** Thirteen gaps are listed below. The routing and compatibility ones were filed as TripleTrail issues on 4 December 2026, and development starts on the app's side without waiting for them.

Indicative effort is 17 to 19 working weeks in six phases, with a usable A-to-B product after phase 1 (about week 6).


## Findings from the two repositories and the ERA presentation


### RINF Atlas 2.1

RINF Atlas already runs on TripleTrail alone (four containers: TripleTrail 0.3.4, a Python worker, a FastAPI api, an nginx and MapLibre web app). What matters for this plan:

- **The vehicle check is declared in SHACL but not run by a SHACL engine.** `shapes/compatibility.ttl` is one node shape on `era:VehicleType` with 29 characteristics and `atlas:` annotations. The api (`api/app2/compat2.py`, about 1,900 lines with `app/compat.py`) reads an index from TripleTrail and evaluates the rules in Python. A check of 69,711 sections takes 0.35 s.
- **Three states per track and characteristic**: compatible, not compatible, unknown. A section of line takes the best of its tracks. There is no technical or operational distinction and no notion of exceptional transport.
- **Train composition exists**: vehicles front to back with counts and roles, combined per rule with `atlas:combineOver` and `atlas:combineBy`, and the result names which vehicle sets each value.
- **Explanations are generated from the rule annotations**, so a new rule explains itself without code.
- **Reusable as they are**: the ERA sync worker, the ERATV lookup and its conversion to `era:VehicleType`, the train editor with its scale drawing, the line profile strip, the URL scheme for shareable links, the tour, What's new, About, the Datasets dialog and the JSON and Turtle import and export.
- **Routing is an afterthought**: the line profile can route between two operational points with Dijkstra over sections of line, with no compatibility awareness.


### TripleTrail 0.3.4

- **Routing is rich and fast.** pgRouting's functions run as a SPARQL `SERVICE` on any edge query, with K shortest paths, via points, turn restrictions, points along edges, contraction hierarchies, Pareto routes, time-dependent and hierarchical routing. On real RINF data a route answers in 1 to 5 ms.
- **Network profiles for ERA exist**: `era-micro.rq` (edge-based graph that respects switch navigability), `era-micro-reversing.rq` and `era-sol.rq`.
- **Routing with compatibility already ships.** `pgr:vehicle` with `pgr:rules` compiles `compat:` rules and one vehicle's values into SHACL shapes and leaves non-conforming edges out. `profiles/rinf-compatibility.ttl` holds about a dozen of the Atlas rules in that vocabulary.
- **The filter answers yes or no, not why.** Unknown counts as yes or as no per rule. The reasons are the subject of issue [tripletrail#864](https://github.com/Matdata-eu/tripletrail/issues/864) and decision record 0015 (`rail:compatibilityReport`), which is proposed and waits for agreement.
- **The profile header lists what it leaves out of the Atlas rules**: train composition, `atlas:requires`, `atlas:option`, implied and "without" values, the tunnel fire category, braking distance, the section fallback and the three-state result.
- **Map, search and state**: vector tiles, facets, full-text search, OGC API Features, REST and GraphQL from shapes, and access control. The enterprise `rail-era` pack packages the Atlas map shapes and the rinf-describe pages.


### Routebook and RINF Describe

- **Routebook already routes on micro topology, in the browser.** It snapshots each dataset with fixed SPARQL queries and runs Dijkstra in TypeScript (73 ms for Oslo S to Bergen, 455 km). It does not use TripleTrail and has no vehicle or compatibility notion.
- **It has solved three problems this plan needs solved**: placing an operational point on the topology through its `NetPointReference` or `NetAreaReference`, a cost model that prefers running tracks over sidings and fast tracks over station loops, and border links between infrastructure managers (the same UOPID in two datasets, else two border points within 300 m), with which it routes Oslo to Stockholm.
- **Its presentation is directly reusable**: the route strip with bands per parameter, the change items where a parameter changes, a quality flag per item (from RINF, derived, approximate, missing), the "not applicable" versus "not yet available" distinction, and a Datasets dialog that says per network whether routing is possible and why not.
- **RINF Describe lays out a page per RINF class from SHACL DASH shapes**, including a Route compatibility tab on tracks and operational points and illustrative symbols for track gauge, gauging profile, energy supply and platform height. TripleTrail's enterprise `rail-era` pack serves the same pages from the local copy.

The four tools then have distinct jobs: Atlas explores the network, Describe explains one element, Routebook describes one route for a driver, and RINF Routing decides which route and which train.


### What real RINF data looks like

Measured by TripleTrail's phase 0 on the PROD export of 2026-10-31 (41.1 M triples):

| Fact | Value | Consequence |
|---|---|---|
| Countries with micro topology | 2 (Norway, Lithuania): 13,442 linear elements, 21,976 net relations | Micro routing cannot be the only mode |
| Section-of-line network | 60.1 k operational points, 139 k arcs, 200 components | National networks are not joined at borders |
| Random EU pairs that connect on sections of line | 16 % | Border stitching is a prerequisite for international journeys |
| Norway pairs routable on micro topology without reversing | 16 %, with reversing 89 % | Reversal must be modelled, and limited to sensible places |
| Lithuania micro topology | 228 components | "No route" is common and must be explained cheaply |


### Topology behind sections of line, checked on ERA PROD on 4 December 2026

Networks that publish only sections of line and operational points have no hidden routable topology underneath. A query of every provider graph on ERA's endpoint gives:

| What the graphs hold | Result |
|---|---|
| Linear elements with net relations (routable micro topology) | 5 graphs: Norway (7,759 elements, 12,884 relations), Lithuania (5,683 and 8,933) and three small networks |
| Linear elements without relations | Greece: one element per section of line, 257 in all. Positions on them, but nothing that connects them |
| Topological coordinates without any element | Czechia has 71,152 coordinates that carry only an offset. Luxembourg and Poland have one shared placeholder |
| Sections of line with a linear net reference (start and end point) | 70,435 of 71,738 |
| Sections whose start has a line and km position | 64,393 |
| Sections with a line geometry | About 70,200, in 98 graphs |
| UOPIDs that occur in more than one provider graph | 3,641, of which 347 on border-type operational points |
| Operational points of a border type | 927, in 90 graphs |

Two consequences. The section-of-line graph is the topology for most of Europe, and what can still be gained there is track choice. And the links between networks are well supported by the data: thousands of operational points are declared by two infrastructure managers.


### The ERA presentation (Dragos Patru, 3 December 2026)

The RINF part of [the webinar deck](https://www.era.europa.eu/sites/default/files/2026-12/presentation%20-%20don%27t%20miss%20the%20ontology%20train%20%283%20december%202026%29%202026.pdf?t=1796393189) (slides 28 to 42) follows a Ukrainian grain train to the North Adriatic ports: 1520 mm gauge, an M62 diesel locomotive and 32 hopper wagons, about 2,240 t. Its method is the one this plan adopts:

1. Filter the graph to the sections that meet the train's limits (gauge, gauging, load capability, length).
2. Run a shortest path search over what remains.
3. If no path exists, report which constraint cut the network and where.

Its answer is a journey, not a verdict: 1520 mm reaches about 395 km into the EU on the LHS line, the cargo changes trains at one of three transloading candidates (Zamość Bortatycze, Biłgoraj LHS, Sławków LHS, each linked to a facility through its primary location code), then runs on 1435 mm to the sea. The deck also notes that rail service facilities are planned for RINF under Article 6 of the RINF Regulation. This scenario is the acceptance demo for phase 3.


## Goals, users and scope

The product goal is that a planner who needs to move something by rail gets from question to a defensible plan in minutes, with the tools to change the plan when the first answer is "no".

**Users.**

- **Railway undertaking planners** preparing a path request or a new service: which route, which locomotive, where to change.
- **Freight forwarders and wagon keepers** asking whether a consignment can go by rail at all, and where it must be transloaded.
- **Vehicle owners and manufacturers** asking where a type can run and what limits it.
- **Infrastructure managers and ERA** using it to see their own data through a real use, including what is missing.

**In scope.**

- Route finding from A to B with via points and exclusions, on micro topology where published.
- Compatibility of one vehicle or a complete train with every element of a route, in five outcome levels, with an explanation per finding.
- Alternatives: other routes, other vehicles, a traction change, a transloading point.
- An EU-wide section-of-line view for the current train.
- A light driver analysis: which of my drivers can take which part of this plan.
- ERATV vehicle selection, import and export, shareable links, tour, What's new, info, dataset information.

**Out of scope for this plan.**

- Timetabling, capacity and path booking. The app says a route is possible, not that a path is free.
- Possessions and temporary restrictions. TripleTrail's `rail:routeAt` makes this possible later, but RINF does not publish them.
- Running time calculation beyond a rough estimate from line speed.
- An official route compatibility check. Under Article 23 of Directive (EU) 2016/797 the railway undertaking remains responsible for it. The app supports that check and says so in its disclaimer.


## Compatibility taxonomy

A journey's outcome is one of five levels, derived from the class of each rule that fails and from what data is missing. No level is assigned by hand.


### What one rule returns

Each rule, applied to one infrastructure element and one train, returns one of four results:

| Result | Meaning |
|---|---|
| Pass | Both sides have a value and the constraint holds |
| Fail | Both sides have a value and the constraint does not hold, or the rule says a missing infrastructure value means the system is absent (no contact line) |
| Unknown | The infrastructure has no value for the parameter |
| Not checked | The train has no value for the characteristic |


### How rules are classified

Every rule carries three annotations in the rule file:

- **Category**: `technical` (the train physically or electrically fits the track) or `operational` (the train fits the rules under which traffic runs).
- **Derogable**: for technical rules, whether an infrastructure manager can lift the failure through an exceptional transport authorisation with conditions. Operational rules are by nature conditional.
- **Scope**: which vehicles set the train's value (all vehicles, traction units, leading cab, raised pantographs, the whole train). RINF Atlas already has this as `atlas:combineOver`. It drives the mitigation hint: a failure set only by the traction unit suggests a traction change, one set by the wagons suggests transloading.


### The five outcome levels

The levels are evaluated top down and the first that applies wins:

| Level | Shown as | Applies when | Typical next step |
|---|---|---|---|
| E | Not compatible | A technical rule that is not derogable fails | Other route, traction change or transloading |
| D | Not technically compatible, exceptional transport may be possible | No E failure, and a derogable technical rule fails | Request an exceptional transport path, or avoid the segment |
| C | Technically compatible, operational rules not respected | No technical failure, and an operational rule fails | Change how the train is planned: shorter, slower, other stop |
| B | No incompatibility found, data missing | No failure, and at least one result is Unknown or Not checked | Ask the infrastructure manager or complete the vehicle |
| A | Compatible | Every applicable rule passes | Request the path |

A level never hides the others. A route at level D still lists its operational failures and its missing data as secondary flags, because they matter once the exceptional transport is granted.


### Aggregation

- **Along a route**: a route takes the worst level of its segments, and a journey the worst of its legs.
- **On micro topology**: the route names the tracks it uses, so each track is judged on its own.
- **On sections of line**: a section takes the best level of its running tracks, as in RINF Atlas, because the route does not choose a track. The result says "at least one track" and lists the tracks.


### Proposed classification of the existing rules

This is a first proposal for review, since the class of a rule is a domain judgement and can differ per infrastructure manager.

| Class | Rules |
|---|---|
| Technical, not derogable | Track gauge, energy supply system, pantograph head, contact wire heights, minimum wheel diameter, train detection system, ETCS level, class B system |
| Technical, derogable | Gauging profile, line category, axle load, mass per metre, tunnel fire category |
| Operational | Train length, maximum speed, braking distance, maximum deceleration, raised pantographs and their spacing, maximum train current and current limitation, magnetic, eddy current and regenerative brakes, train integrity, safe consist length, red tail lights, quiet route |
| To add | Platform length and height for passenger stops, minimum curve radius, gradient where published, national rules as optional packs |

Signalling rules (ETCS, class B) are not derogable for the vehicle, but they are set by the leading cab only, so their standard mitigation is a pilot or a different locomotive.


### Explainability

Every finding is a sentence built from a template on the rule, filled with both values and the element:

- "The track is not electrified and the vehicle expects 25 kV AC."
- "The track allows line category C2 at 100 km/h. The train needs D4, set by wagon 12 (Hopper 19-752)."
- "The maximum train length here is 600 m. The train is 648 m."
- "RINF has no gauging profile for this track (dataset Infrabel, published 2026-11-18)."

Each finding also carries the rule's IRI and Turtle, the RINF parameter path, a link to the element's describe page, the dataset it came from, and a "How is this checked?" text generated from the rule, as RINF Atlas does today. Templates live in the rule file as `sh:message` with placeholders, in English first, with language tags so translations can follow.


## Architecture

TripleTrail holds the data, runs every route search and rule filter, and serves the map. The application adds a thin planner that orchestrates several TripleTrail queries into a journey, and a web app.

_(diagram in the original document)_

The worker writes RINF graphs, validation reports and ERATV types into TripleTrail. The planner and the web app only read, except for the planner's small records in the `app` dataset.


### Services

| Service | Technology | Role |
|---|---|---|
| `tripletrail` | TripleTrail, published image | Dataset per environment with RINF as named graphs. Named routing networks, the rule graph, map shapes. Dataset `app` for ERATV types and shared configurations |
| `worker` | RINF Atlas's worker image, unchanged at first | Polls ERA, loads changed graphs, validates against ERA's SHACL shapes, performs ERATV lookups |
| `planner` | Python, FastAPI | Journey planning: snapping, tiered search, alternatives, findings, no-route diagnosis, staged journeys, train combination, driver analysis, exports |
| `web` | TypeScript, Vite, MapLibre GL JS, nginx | The single-page app. nginx proxies `/api/` to the planner and `/tt/{env}/` read-only to TripleTrail |


### Design principles

- **Nothing queries ERA live.** As in RINF Atlas, every answer comes from the local copy.
- **TripleTrail first.** A feature that is about networks in general (reports, penalties, staged search, diagnosis) is proposed to TripleTrail. The planner carries a temporary implementation only until the engine has it, behind the same planner endpoint, so the web app never changes.
- **Rules are data.** One Turtle file of rules in the repository, installed into a named graph. A new or changed rule needs no code and no reindex.
- **User data stays with the user.** Vehicles, trains, drivers and journeys live in the browser, as RINF Atlas keeps profiles in `localStorage`. They travel to the planner in the request and are not stored. Sharing is a link or a file.
- **Reuse before rewrite.** The worker image runs unchanged. The ERATV conversion, the train combination, the rule explanations and the web modules listed under UX are ported from RINF Atlas.
- **One deployment or two.** RINF Routing can point at the TripleTrail of an existing RINF Atlas deployment, which avoids a second copy of about 6 GB and a second sync, or run on its own.


### Planner API sketch

| Method and path | Purpose |
|---|---|
| `GET /api/meta` | Environments, data versions, network levels per country, rule list with classes and help texts |
| `GET /api/places?q=` | Operational points and facilities by name or code, from TripleTrail's search |
| `POST /api/trains/combine` | A train's vehicles combined into one profile, with which vehicle sets each value |
| `POST /api/journeys` | Origin, destination, via, train or trains, options. Returns ranked plans with legs, segments, findings and geometry |
| `POST /api/journeys/explain` | One segment of one plan: every rule with both values and the rule text |
| `POST /api/journeys/diagnose` | Where and why the network is cut when no plan reaches a level |
| `POST /api/network` | The section-of-line view: outcome level of every section for one train |
| `POST /api/drivers/cover` | Which drivers can take which part of a plan |
| `GET, POST /api/eratv/...` | The ERATV lookups of RINF Atlas, unchanged |
| `POST /api/exports` | A plan as PDF report, CSV, GeoJSON or Turtle |


### Why a planner service at all

A single journey needs several routing calls (one per tier and per train configuration), a report per candidate and a small search over handover points. That orchestration is domain logic that should not live in the browser, and most of it should not live in a generic triple store either. The planner is also where requests are rate limited and where the ERATV queue is exposed.


## Data model

Everything is RDF. Infrastructure and vehicles use the ERA ontology as published. What ERA has no terms for (trains, journeys, findings, drivers, rule classes) uses a small application vocabulary, prefix `rr:`, documented as an ontology file in the repository.


### Entities

| Entity | Vocabulary | Where it lives | Notes |
|---|---|---|---|
| Infrastructure | ERA ontology | TripleTrail, one named graph per infrastructure manager | Loaded by the worker, never edited |
| Routing networks | `pgr:Network` with an edge query | TripleTrail, app graph | Named networks `rr:net-micro`, `rr:net-sol`, `rr:net-hybrid`, built once and cached |
| Border links | `rr:BorderLink` | TripleTrail, derived graph | Derived after each sync with Routebook's rule: same UOPID in two graphs, else border points within 300 m |
| Rules | `compat:` rules with `rr:` annotations | TripleTrail, rule graph, source in the repository | Category, derogable, scope, message template, mitigation |
| Vehicle type | `era:VehicleType` with its configuration parameter sets | Browser, or `app` dataset for ERATV types | Same model as RINF Atlas's Turtle export |
| Train | `rr:Train` with ordered `rr:VehicleGroup`s (vehicle, count, roles) and train-level values | Browser | Combined into one profile node for the engine |
| Facility | `rr:Facility` at an operational point, with kinds (transloading, traction change, gauge change) and what it handles | TripleTrail, curated graph, plus user additions in the browser | Linked through the primary location code, as in the ERA presentation. Replaced by RINF's rail service facilities when ERA publishes them |
| Journey request | `rr:JourneyRequest` | Browser, shareable link | Origin, destination, via, avoid, date, trains offered, options |
| Plan | `rr:Plan` with `rr:Leg`s, `rr:Handover`s, `rr:Segment`s and `rr:Finding`s | Returned by the planner, exportable | A finding is also a valid `sh:ValidationResult` |
| Driver | `rr:Driver` with `rr:VehicleCompetence` and `rr:RouteKnowledge` | Browser only | Personal data, see the driver section |


### Train and journey request

A train is what RINF Atlas's train editor already produces: vehicle groups front to back with a count and the roles leading cab and pantograph raised. Two additions make staged journeys possible:

- Each vehicle group is marked **traction** or **load**. A traction change replaces the traction groups and keeps the load. Transloading replaces the load groups, and usually the traction too.
- A journey request can offer several trains or vehicles: the one the user wants to run, and the alternatives they have (another locomotive, wagons of another gauge).

The request's options map one to one to the outcome levels and the mitigations: accept missing data, accept operational findings, accept exceptional transport, allow a traction change, allow transloading, and a maximum number of handovers.


### Plan structure

Segments, not single tracks, are the unit of display. A 400 km route has thousands of track elements and typically a few dozen segments.


### Rule vocabulary

There are two rule vocabularies today: RINF Atlas's `atlas:` annotations (29 characteristics, complete, evaluated in Python) and TripleTrail's `compat:` rules (about a dozen, executed by the engine). The target is one file in TripleTrail's `compat:` vocabulary, extended to cover the Atlas constructs and annotated with the `rr:` classes:

Until TripleTrail covers every construct, the planner evaluates the remaining rules itself on the tracks of a candidate route only, with RINF Atlas's evaluator ported as it is. The rule file is the single source for both.


## Routing approach

A journey is found in six steps: build the network once, snap the endpoints, search in tiers, report each candidate, diagnose when nothing connects, and extend to several train configurations when the user allows handovers.


### 1. The hybrid network

The router uses one named network that mixes two levels of detail:

- **Micro level** where an infrastructure manager publishes `era:LinearElement` and `era:NetRelation`: TripleTrail's `era-micro` profile, an edge-based graph in which a train never goes from one diverging leg of a switch to the other.
- **Section-of-line level** elsewhere: operational points as vertices and, as edges, each running track of a section of line on its own, so a route names the track it uses and the rules judge that track (a track-aware variant of `era-sol`).
- **Joins**: inferred links between infrastructure managers (below), and connector edges where a micro network meets a section-of-line network at an operational point.

Three refinements over the shipped profiles, all learned from Routebook and from TripleTrail's phase 0 measurements:

- **Reversing only where it is plausible.** Without reversal 16 % of Norwegian pairs connect, with reversal on every element 89 %. The profile allows reversal on elements inside an operational point, with a cost for the train's length and a time penalty.
- **Main tracks first.** Cost is length times a factor per track type, so routes follow running tracks and use sidings only when needed, as Routebook's default cost model does.
- **Edge columns for the report**: the track behind each edge (the focus node of the rules), the country, the infrastructure manager, the network level and the line speed.

Every plan states which parts were computed on which level. On the section-of-line level a finding says "at least one track of this section", and the route is not track-exact.

**Links between networks are inferred.** RINF has no net relation or section of line that crosses from one provider graph to another, so the navigability at a border is not published. The links are derived after every sync, in this order:

1. The same UOPID declared in two graphs is one place (3,641 cases today).
2. Two border-type operational points of different graphs within a snapping distance (300 m in Routebook) are joined.
3. Where both sides have micro topology, the link joins the element ends that face out of each network, found by snapping the dead ends to the border point, and is assumed navigable both ways.
4. Where one side has only sections of line, the link joins the operational points.

Every inferred link is stored with how it was found and the distance, is marked as derived in a plan ("Infrastructure manager change, link inferred"), and can be overridden by a curated list for the cases the rules get wrong.


### 2. Snapping the endpoints

- An operational point is placed on the micro topology through its net point reference, else its net area reference, as in Routebook. Both directions of each element are offered as start vertices.
- A click on the map resolves to the nearest operational point, or to a point along an edge with `pgr_findCloseEdges` and the `withPoints` functions.
- Via points use `pgr_dijkstraVia`. "Avoid" places are a `pgr:constraint` on the edge columns.


### 3. Tiered search

The planner asks for the best route under five rule sets, strictest first, and stops adding tiers once it has enough distinct candidates:

| Tier | Edges left out | Best possible outcome |
|---|---|---|
| 1 | Any edge with a failure or an unknown | A |
| 2 | Any edge with a failure | B |
| 3 | Edges with a technical failure | C |
| 4 | Edges with a technical failure that is not derogable | D |
| 5 | None (the shortest route) | E, shown as the baseline with its blockers |

Each tier is one `rail:route` call with `pgr:vehicle` and a rule graph for that tier. TripleTrail caches the filtered network per rule graph and vehicle, so the second journey with the same train is as fast as an unconstrained one. Within a tier, alternatives come from `pgr_KSP` and from `rail:paretoRoutes` on length and estimated time.

Candidates are deduplicated by their element list, merged when they differ only inside a station, and ranked by outcome level first, then by handovers, then by length. The user sees three to five plans, always including the shortest route as the reference, even when it is not compatible.


### 4. Reporting a candidate

For each candidate the planner collects the findings on the route's tracks, groups consecutive elements with the same findings into segments, and computes the outcome level. The target is one TripleTrail call (`rail:compatibilityReport`, proposed in decision record 0015). Until it ships, the planner runs the ported evaluator on the route's tracks, a few thousand focus nodes at most.


### 5. When nothing connects

An empty answer is the common case on fragmented data, so it gets a real answer, in the spirit of step 3 of the ERA presentation:

1. Compute what is reachable from the origin and what can reach the destination under the tier's rules (`rail:reachable` forward and backward).
2. The edges between the two reachable sets that the rules removed are the cut. Group them by rule and place.
3. Show them on the map and in words: "Every way from Hrubieszów towards Koper is cut by track gauge. 1520 mm ends at Sławków LHS, Zamość Bortatycze and Biłgoraj LHS."
4. If the two sets do not touch even without rules, say that the published networks are not connected there, and name the datasets.

The frontier places of step 2 are exactly the candidate handover points for step 6.


### 6. Staged journeys: traction change and transloading

A staged journey is a shortest path in a layered network: one layer per train configuration, each filtered by that configuration's rules, with handover edges between layers at eligible places.

- **Configurations** come from the request: the main train, the same load with each alternative traction, and each alternative load with its traction.
- **Handover edges** exist at operational points that have a matching facility (or, with a relaxed option, at any operational point of a suitable type such as a border or freight terminal). They carry a cost: a fixed time for a traction change, a larger one for transloading.
- **Limits**: a maximum number of handovers (default 2) keeps the search small and the plans realistic.

Implementation in two stages:

1. **In the planner, with what TripleTrail has today.** For each configuration, one `pgr_dijkstraCostMatrix` call under its rules between the origin, the destination and the handover candidates (tens of places, found from facilities and from the diagnosis frontier). The planner then solves a small shortest path over that matrix and asks TripleTrail for the full route of each chosen leg.
2. **In TripleTrail, as a generic function** (proposed gap 7), once the behaviour is settled: a layered search with handover edges, which also suits road and utility questions.

Passenger journeys use the same mechanism: a change of trains is a handover without a facility requirement.


### Alternatives in vehicles

"Which of my vehicles can take this route?" is the report of step 4 with several vehicles at once. The result is a small matrix, routes by vehicles, each cell an outcome level. The same call ranks ERATV types the user has loaded.


### Time and validity

A journey is planned for a **state date**, today by default and any future date on request, so traffic can be planned on infrastructure that is not in service yet. RINF publishes validity periods, and future elements are in the data before they open. The date drives three things: which edges the network holds, which version of a track's parameters the rules read, and which version each finding names. A plan for a future date lists what differs from today along its route (a new section, a changed parameter, a closure).

The app filters on `era:validity` in its own edge queries until TripleTrail does it in the engine (issue #315, where this need is now described). Networks are cached per date, so the picker offers today plus the dates on which something in the data changes.

**PROD and UAT.** As in RINF Atlas, the user switches between ERA's published register and its acceptance environment. Each is a dataset in TripleTrail with its own networks, rules installation and caches, and the environment is part of every shareable link. UAT is also a second way to look ahead, since infrastructure managers test upcoming data there.

Estimated time is length over the lower of line speed and train speed, shown as an estimate. Possessions and timetable paths are out of scope.


### Expected performance

| Operation | Measured today | Source |
|---|---|---|
| Route with full path rows on real micro topology | 1 to 5 ms | TripleTrail phase 0, Norway and all of RINF |
| Route over all sections of line in the EU | 1.5 ms search, 4 to 15 ms query | TripleTrail phase 0 |
| First filter of a network for a vehicle | about 1 s per 320,000 edges and 3 rules, then cached | TripleTrail routing docs, generated grid |
| Network build after a data change | 2.5 to 3 s on disk | TripleTrail phase 0 |
| EU-wide section check for one train | 0.35 s for 69,711 sections | RINF Atlas README |

A journey with five tiers and three alternatives should therefore answer in well under 2 s for a known train and in a few seconds for a new one. This is an estimate to confirm in phase 0.


## Driver compatibility analysis

The driver analysis is a second pass over a plan the user has chosen: it says which of their drivers can take which part, and where a driver change or a pilot is needed. It never influences which route is found.

**What a driver record holds.** Directive 2007/59/EC splits a driver's authorisation into a licence and complementary certificates that name the rolling stock and the infrastructure the driver may drive on. The app models the part that matters for planning:

| Field | Content |
|---|---|
| Name or code | Free text. A code is enough, a name is optional |
| Vehicle competence | Vehicle types or series the driver is certified for, picked from the user's vehicles or typed |
| Route knowledge | Lines, sections of line or areas, picked on the map or as national line numbers, with an optional validity date |
| Languages | Languages with level, checked against the operating language of each infrastructure manager on the route |
| Category | A (shunting, work trains) or B (carriage of passengers or goods) |

**The analysis.** For each leg of the plan:

1. Required vehicle competence is the leading traction unit's type.
2. Required route knowledge is the list of lines and sections the leg runs over.
3. Each driver gets a coverage: the stretches of the leg they are qualified for, and the reason for each stretch they are not (no route knowledge between X and Y, no certificate for this locomotive, language).
4. A cover is proposed: the smallest number of drivers that covers the leg, with changes only at operational points, or the statement that a stretch has no qualified driver.

**Light management.** Drivers are added and edited in a table, imported and exported as CSV or JSON, and can be grouped in a pool. There is no rostering, no working time rule and no licence administration.

**Privacy.** Driver records are personal data. They stay in the browser's storage, are sent to the planner only for the duration of an analysis, are never written to TripleTrail or to logs, and are never part of a shareable link. An export file is the only way they leave the browser.


## User experience

The app opens on a question, not on a map of Europe: where from, where to, with what. The map is the canvas for the answer.


### Screens

| Screen | What the user does | What it shows |
|---|---|---|
| Plan | Picks origin and destination by name, code or map click, adds via points, picks a train, sets options | A compact form over the map, with the last journeys and example journeys |
| Plans | Compares the three to five plans found | One card per plan: outcome badge, length, estimated time, countries and infrastructure managers, handovers, number of findings by class. The routes on the map, coloured by segment outcome |
| Plan detail | Reads why a plan has its outcome and what would improve it | A strip along the distance with one band per rule group, the findings as sentences grouped by segment, and suggestions |
| Train builder | Composes a train from vehicles | RINF Atlas's train editor: scale drawing, drag to reorder, roles, the train's values and which vehicle sets them |
| Vehicle editor | Describes one vehicle or loads it from ERATV | One card per parameter group with a drawing of what the parameter means |
| Network | Sees where the current train fits across the EU | Sections of line coloured by the five levels, click for the explanation. This is RINF Atlas's vehicle check, refocused |
| Drivers | Maintains a driver pool and runs the analysis on a plan | A table of drivers, and per leg a coverage bar per driver |


### Plan detail in practice

- **The strip** reuses RINF Atlas's line profile and Routebook's line strip: distance on one axis, bands for gauge, gauging, energy, signalling, load, length. A band is coloured where its rules fail or lack data, and the map follows the pointer.
- **Findings read as sentences**, worst first, each with the place ("between Zamość and Biłgoraj, 38 km"), both values, the vehicle that sets the train's value, and links to the element's describe page and to the rule.
- **Suggestions come from the rule's mitigation**, and each is an action: "Find a route that avoids this segment", "Try with another locomotive", "Look for a transloading point before this segment", "Shorten the train to 600 m and check again".
- **Data honesty**, as in Routebook: each plan says which datasets it used with their publication dates, which parts were computed on sections of line, and how much of the route has no data per parameter, split into "not applicable" and "not yet available" where the infrastructure manager declares it.


### The five levels on screen

| Level | Label | Colour | Icon |
|---|---|---|---|
| A | Compatible | Green | Check |
| B | No incompatibility found, data missing | Grey-blue, dashed on the map | Question mark |
| C | Operational rules not respected | Yellow | Clock or sign |
| D | Exceptional transport may be possible | Orange | Warning triangle |
| E | Not compatible | Red | Stop |

Colour is never the only carrier: every level has an icon and a line style, and the palette is checked for colour-blind use as RINF Atlas's is.


### Visual vehicle and train input

RINF Atlas's vehicle form is a long list of small fields. The new editor is built around what a parameter means:

- **A drawing per group**: a cross-section for gauge and gauging profile, a pantograph under a contact wire with the two heights marked, an axle with its load, a train with its length and the leading cab. RINF Describe already has illustrative symbols for track gauge, gauging profile, energy supply and platform height.
- **Plain names first, RINF names second**: "Power supply" with "Energy supply system" and its RINF index underneath, the help text from the ERA ontology, and "How is this checked?" from the rule.
- **Start from something**: an ERATV type, one of the example vehicles, or a file. Typing 29 values from nothing is the last resort.
- **Completeness meter**: how many rules the vehicle can be checked against, since an empty value means "not checked" and leads to level B at best.
- **Presets for the common trains**: a locomotive with n identical wagons is one line, not n vehicles.


### Features kept from RINF Atlas

| Feature | How it carries over |
|---|---|
| ERATV selection | Same lookup, queue, upload fallback and conversion. A loaded type becomes one vehicle per configuration |
| Import and export | Vehicles, trains, drivers and journey requests as JSON. Vehicles also as Turtle with `era:VehicleType`. Plans as PDF, CSV, GeoJSON and Turtle |
| Shareable links | Everything that shapes the view is in the address after `#`, with a written contract as in `docs/urls.md`. A link carries the journey request and the train's combined values, never drivers |
| Getting started tour | A short tour on first visit, built on the same module, with one page per screen |
| What's new | The same `whats-new.json` mechanism, per release |
| Info and help | About dialog with the disclaimer, licence, data credits and feedback link. Help per screen |
| Dataset information | The Datasets dialog, extended with Routebook's routing column: per dataset whether micro topology is published and routable |
| PROD and UAT | The environment switch, since the two run different ontology versions |
| Map layers | OpenStreetMap, OpenRailwayMap and the deployer's own layers |


### Not in the interface

Facets, class filters, data quality rings, exports of raw data and views such as TEN-T stay in RINF Atlas. The app links to Atlas for the element under the pointer, to RINF Describe for its page and to Routebook for the driver's view of the chosen route, and does not copy them.


## TripleTrail gaps and proposed issues

Thirteen gaps separate TripleTrail 0.3.4 from what this application needs. None blocks phase 1, because the planner can carry a temporary implementation of each. The app does not wait for any of them and switches to the engine's function when one ships.

| # | Gap | Why the app needs it | Until it exists | Existing issue | Needed by |
|---|---|---|---|---|---|
| 1 | A compatibility report: which element fails which rule, with both values and a message | Explanations, segments, outcome levels | Ported Atlas evaluator on the route's tracks | [#864](https://github.com/Matdata-eu/tripletrail/issues/864), decision record 0015 (proposed) | Phase 1 |
| 2 | Unknown as a third result, and rule classes kept through compilation | Levels B, C and D. Today a missing value is pass or fail | Five rule graphs, one per tier | Extends #864 | Phase 1 |
| 3 | A vehicle given in the request, not stored | A train exists only in the user's browser. Writing it to the store for each request can drop the filter caches and leaves user data behind | Write a temporary node to a scratch graph and delete it. To verify in phase 0 | New | Phase 1 |
| 4 | The Atlas rule constructs the `compat:` vocabulary leaves out: `requires`, `option` with matches and maybe, implied and "without" values, linked classes (tunnels), braking distance, `noneFrom`, section fallback | One rule file instead of two engines | Ported evaluator for these rules | New, listed in the header of `rinf-compatibility.ttl` | Phase 2 |
| 5 | An outcome level per edge in one pass, as a cost or a column | Five filter runs per train, and the cache holds eight filtered graphs per network | Five calls | New | Phase 2 |
| 6 | Penalties instead of exclusion: a cost factor per failing rule class | "The least bad route" in one search, and better alternatives | Tiered search | Listed as out of scope in decision record 0015 | Phase 2 |
| 7 | No-route diagnosis: the rule-removed edges between what the origin reaches and what reaches the destination | "Which constraint cut the network, and where" | Two `rail:reachable` calls and a join in the planner | Related: #724 | Phase 2 |
| 8 | Dissimilar alternatives: K shortest paths on micro topology differ by one parallel track | Three plans a user can tell apart | Deduplicate and merge in the planner | New | Phase 2 |
| 9 | Staged routing over several vehicle configurations with handover edges | Traction change and transloading as one optimal search | Cost matrices per configuration and a small search in the planner | New | Phase 3 |
| 10 | ERA profiles for real networks: reversal only inside operational points, main-track preference, border links, a hybrid micro and section-of-line network | International journeys and plausible routes. Only 16 % of random EU pairs connect today | Profiles and a border-link derivation shipped in the app, offered upstream | New (profiles) | Phase 1 |
| 11 | Validity date in routing networks | Routes valid on the journey's date | Filter in the edge query | [#315](https://github.com/Matdata-eu/tripletrail/issues/315) | Phase 2 |
| 12 | Map shapes for micro topology in the rail pack (linear elements, track-level geometry) | Drawing a track-exact route and its surroundings from tiles | Draw the route from `rail:routeGeometry` as GeoJSON | New (pack) | Phase 2 |
| 13 | Cacheable tiles with the data version in the URL | A public instance with many map views | Works as it is, slower | [#869](https://github.com/Matdata-eu/tripletrail/issues/869) | Phase 5 |

Filed in the TripleTrail repository on 4 December 2026:

| Gap | Issue |
|---|---|
| 2, and the additions to gap 1 | [#941](https://github.com/Matdata-eu/tripletrail/issues/941) three-state results and the rule behind each |
| 3 | [#942](https://github.com/Matdata-eu/tripletrail/issues/942) a vehicle's values in the query |
| 4 | [#943](https://github.com/Matdata-eu/tripletrail/issues/943) the missing rule constructs |
| 5 and 6 | [#944](https://github.com/Matdata-eu/tripletrail/issues/944) graded edges and penalties |
| 7 | [#945](https://github.com/Matdata-eu/tripletrail/issues/945) the edges that cut the network |
| 8 | [#946](https://github.com/Matdata-eu/tripletrail/issues/946) dissimilar alternatives |
| 9 | [#947](https://github.com/Matdata-eu/tripletrail/issues/947) staged routes with handovers |
| 10 | [#948](https://github.com/Matdata-eu/tripletrail/issues/948) ERA profiles for real RINF data |
| 11 | A note on [#315](https://github.com/Matdata-eu/tripletrail/issues/315): routing on a chosen state date, including a future one |

Gaps 12 and 13 are about the rail pack and tiles, not routing or compatibility, and are not filed.

Three observations on this list:

- **Gap 1 is already designed.** Decision record 0015 proposes `rail:compatibilityReport` in four pull requests and waits for agreement. This plan adds two requirements to it: the unknown result and the rule's class in each row.
- **Gaps 2, 5 and 6 are one design question**: whether a rule's result is a boolean filter or a graded value. Deciding it once would give tiers, penalties and the five levels together.
- **Gap 3 needs a measurement before a design.** If a scratch write does drop the caches, every journey with a new train pays the full filter cost and concurrent users interfere with each other.

Bugs found during the build are reported to the TripleTrail repository as they appear, with a reproduction on public data.


## Phases and milestones

The work is six phases over an indicative 17 to 19 working weeks for one full-time developer or the equivalent. Each phase ends in a milestone that can be shown to a user.

_(diagram in the original document)_

Weeks are effort, not calendar dates, and the phases are equal bands, not to scale. No start date is set.


### Phase 0: foundations and spikes (weeks 1 to 2)

- Repository scaffold from RINF Atlas's layout: compose file, planner and web skeletons, CI, conventional commits, licence.
- Spike 1, hybrid network: build the three named networks on PROD, measure connectivity per country and across borders with the border-link rule, and settle the reversal rule.
- Spike 2, track behind an edge: confirm on Norway how a linear element maps to its running track, so the rules get the right focus node.
- Spike 3, request-scoped vehicle: measure what a scratch write does to TripleTrail's filter caches (gap 3).
- Rule classification reviewed, and the `rr:` vocabulary written down.
- **M0, network decided**: a short decision note with the measurements, and the TripleTrail issues agreed and filed.


### Phase 1: route from A to B (weeks 3 to 6)

- Plan, Plans and a first Plan detail screen.
- Hybrid network, snapping, tiered search, three to five plans.
- Vehicle editor and train builder ported, ERATV lookup, the five levels with sentences for every finding.
- Shareable link, import and export of vehicles and trains, Datasets dialog with the routing column.
- **M1, first usable release** (0.1): Oslo S to Bergen with an electric and a diesel train on micro topology, and Antwerp to Milan on sections of line, each with a correct outcome and readable findings.


### Phase 2: explain and compare (weeks 7 to 10)

- The strip along the route, segments, suggestions from mitigations.
- No-route diagnosis on the map and in words.
- Vehicle alternatives matrix, via and avoid, validity date.
- Network view for the current train in five levels.
- Plan exports (PDF, CSV, GeoJSON, Turtle).
- Visual parameter cards in the vehicle editor.
- **M2, every no explained** (0.2): for any pair of places, the app returns either a plan or the rule and place that prevent one.


### Phase 3: staged journeys (weeks 11 to 14)

- Traction and load roles in the train builder, several trains in a request.
- Facilities: a curated starting list, user additions, primary location codes.
- Handover search with cost matrices, plans with legs and handovers.
- **M3, grain train demo** (0.3): the app reproduces the ERA presentation's journey from the Ukrainian border on 1520 mm to a transloading point and on to an Adriatic port on 1435 mm, from the published data alone.


### Phase 4: driver analysis (weeks 15 to 16)

- Driver table, import and export, route knowledge picked on the map.
- Coverage per leg and a proposed cover.
- **M4, driver cover** (0.4): for a chosen plan and a pool of drivers, the app names who can drive what and where a change is needed.


### Phase 5: hardening and launch (weeks 17 to 19)

- Tour, What's new, help texts, About and disclaimer, privacy page.
- Accessibility pass, phone and tablet layouts, end-to-end tests in a browser, load test of the planner.
- Documentation: architecture, API, URL contract, rule authoring guide.
- Replace temporary planner logic with TripleTrail functions that shipped in the meantime.
- **M5, public 1.0**: a public demo instance next to RINF Atlas, and the published images.


## Risks and open questions

The largest risk is data, not software: most of Europe has no published micro topology and national networks are not joined, so the quality of an answer varies by country.


### Risks

| Risk | Likelihood | Effect | Response |
|---|---|---|---|
| Micro topology is published for only a few countries | Certain | Track-exact routing is the exception | Hybrid network, level of detail stated on every plan, routing column in the Datasets dialog |
| National networks do not connect at borders | Certain | International journeys fail without help | Derived border links, shown as derived, with the diagnosis saying when two datasets do not touch |
| Missing RINF parameters push most plans to level B | High | Users read "data missing" as "useless" | Show how much of the route is affected per parameter, distinguish "not applicable" from "not yet available", let the user accept missing data per rule |
| The rule classification is contested or differs per infrastructure manager | High | Wrong level D or E | Classification is data in the rule file, reviewed in phase 0, overridable per deployment, and the level always shows the rule behind it |
| Users treat the result as an official route compatibility check | Medium | Liability and reputational harm | Disclaimer on first use and on every export, wording "no incompatibility found" and not "approved" |
| TripleTrail's report function is not agreed or arrives late | Medium | Temporary planner logic stays longer | The planner hides the source behind one endpoint. The ported evaluator is already proven in RINF Atlas |
| Per-request vehicles invalidate filter caches | Unknown | Slow journeys under concurrent use | Measured in phase 0 (spike 3), gap 3 |
| ERATV has no API and answers with a CAPTCHA | Certain | Lookups can pause | Keep RINF Atlas's queue, rate limit and XML upload fallback |
| Facility data is not in RINF yet | Certain | Handover points are incomplete | Curated list plus user additions, replaced when ERA publishes rail service facilities |
| Driver data is personal data | Certain | Legal exposure if stored | Browser only, never stored or logged server-side |
| Two rule files drift apart (Atlas and Routing) | Medium | Different answers in two apps | One rule file, consumed by both. RINF Atlas reads it for its section view |
| PROD and UAT run different ontology versions (3.3.4 and 4.0.0) | Certain | Queries break on one environment | Profiles and rules tested on both in CI, as RINF Atlas does |
| Scope grows into timetabling or rostering | Medium | The plan never finishes | The out-of-scope list in this document is the reference |


### Decisions, agreed on 4 December 2026

| Question | Recommendation |
|---|---|
| Does RINF Atlas keep its vehicle check? | Keep it until RINF Routing 0.2, then replace it in Atlas with a link to the Network view |
| One TripleTrail for Atlas and Routing, or two? | One on the public demo, both supported |
| Planner in Python or in TypeScript? | Python, to port RINF Atlas's evaluator, train combination and ERATV code unchanged. Routebook's TypeScript routing stays in Routebook |
| Open or enterprise TripleTrail? | Open edition for the public app. Rule packs beyond public data belong in the enterprise rail pack |
| Accounts and server-side storage? | None in 1.0. Reconsider for shared driver pools |
| Licence and name? | MIT like RINF Atlas, name RINF Routing until decided otherwise. **Superseded 2026-12-05:** closed source, repository private, a limited demo for evaluation (#420) |
| Which TripleTrail issues to file, and in what order? | Filed as #941 to #948 and a note on #315. The app starts on its own side and switches when they ship |


## Sources

- [RINF Atlas](https://github.com/Matdata-eu/rinf-atlas): README, `docs/DESIGN.md`, `docs/architecture.md`, `docs/eratv.md`, `docs/urls.md`, `shapes/compatibility.ttl`, `api/app2/compat2.py`
- [TripleTrail](https://github.com/Matdata-eu/tripletrail): README, `docs/routing.md`, `docs/phase-0.md`, `profiles/`, issue [#864](https://github.com/Matdata-eu/tripletrail/issues/864) and the open issue list on 4 December 2026
- TripleTrail Enterprise (private): `packs/rail-era/README.md`, `planning/decisions/0015-route-compatibility-report.md`
- [Routebook](https://github.com/Matdata-eu/rinf-routebook): README, `docs/architecture.md`, `docs/datasets.md`
- [RINF Describe](https://github.com/Matdata-eu/rinf-describe): README, `docs/widgets.md`, `shapes/`
- [ERA webinar deck, 3 December 2026](https://www.era.europa.eu/sites/default/files/2026-12/presentation%20-%20don%27t%20miss%20the%20ontology%20train%20%283%20december%202026%29%202026.pdf?t=1796393189), slides 28 to 42, read through a text extraction of the PDF
- Legal references (Directive (EU) 2016/797 Article 23, Directive 2007/59/EC) are cited from general knowledge and should be checked against the texts before publication

