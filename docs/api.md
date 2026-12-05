# Planner HTTP API

Field definitions live in `planner/rinf_routing/models.py` and the generated
`planner/openapi.json` (served at `/api/openapi.json`, browsable at `/api/docs`). This page
describes behaviour. ADR 0008 governs changes.

| Method and path | Status | Purpose |
|---|---|---|
| `GET /api/health` | done | `ok` when TripleTrail answers |
| `GET /api/meta` | done | Environments (with RINF Describe's URL from `RR_DESCRIBE_URL_<ENV>` and RINF Routebook's from `RR_ROUTEBOOK_URL`), data versions, network levels per country, rules with classes |
| `GET /api/datasets?env=` | done | The environment's datasets, with the routing column |
| `GET /api/places?q=` | done | Operational points by name or code (facilities later) |
| `GET /api/facilities?env=` | done | Curated facilities matched to the environment's operational points |
| `GET /api/places/nearest?lon=&lat=` | done | The operational point on the routing network nearest a map position |
| `POST /api/trains/combine` | done | A train's vehicles combined into one profile, with `set_by` |
| `POST /api/journeys` | done (one train) | Ranked plans with legs, segments, findings, geometry |
| `POST /api/journeys/compare` | done | Up to five trains on one journey: each one's best plan and level, the rules that differ |
| `POST /api/journeys/explain` | planned | Every rule for one segment, with both values and the rule text |
| `POST /api/journeys/diagnose` | done (stopgap, tripletrail#945) | Where and why the network is cut |
| `POST /api/network` | planned (phase 2) | Level of every section of line for one train |
| `POST /api/drivers/cover` | done | Which drivers can take which part of a plan |
| `/api/eratv/...` | done | RINF Atlas's ERATV lookups, unchanged |
| `POST /api/exports` | planned (phase 2) | PDF, CSV, GeoJSON, Turtle |

**Limits on every endpoint** (#289, docs/operations.md): 413 for a body over the size limit, 422
for a field past its bound, 429 with `Retry-After` when rate limiting is on and the client is over
it, and 503 with `Retry-After` when the heavy endpoints (journeys, compare, diagnose, network levels
and edge, driver cover) are all busy for longer than the wait. Liveness, readiness and metrics
(`/healthz`, `/readyz`, `/metrics`) are described in docs/operations.md.

## Stability

From 1.0.0 the planner API is public: a demo instance, and links from RINF Atlas and RINF
Routebook. Its contract has its own version, `API_VERSION` in `planner/rinf_routing/api.py`,
which `GET /api/meta` reports as `api_version` and the OpenAPI document as `info.version`. The
planner's release version stays `version` in `/api/meta`.

Each operation in the OpenAPI document carries `x-stability-level`:

| Level | Endpoints | Promise |
|---|---|---|
| `stable` | health, meta, datasets and change dates, places and nearest, facilities, trains/combine, journeys, journeys/compare, drivers/cover | Within a major version of the API, only additive changes |
| `alpha` (experimental) | journeys/diagnose (stopgap until tripletrail#945), network/levels, network/edge | May change or go in any release |
| `draft` (internal, also `x-internal: true`) | `/api/eratv/...` (the train editor's ERATV lookups), `/healthz`, `/readyz` | Serve this project's web app and operations; not for other clients |

**Additive changes** to a stable endpoint, allowed within a major version: a new endpoint, a new
optional request field or query parameter, a new response field, a new value where a field
documents that the list grows (finding results, mitigations, handover kinds, rules in
`/api/meta`). Clients must ignore response fields they do not know.

**Breaking changes**, which take a new major version: removing or renaming an endpoint, a field
or a parameter; making an optional request field required; narrowing what a request accepts;
changing a field's type or meaning; removing an enum value from a response.

**Deprecation.** Before anything stable is removed, it is marked deprecated in the OpenAPI
document, the CHANGELOG says so under "Deprecated", and responses of a deprecated endpoint carry
a `Deprecation` header and a `Sunset` header with the date after which it may go (RFC 9745,
RFC 8594). It is removed no earlier than the next major version.

**The check.** CI's "API contract" workflow (`.github/workflows/api-contract.yml`) runs oasdiff
on every pull request that changes `planner/openapi.json` and fails on a breaking change to a
stable endpoint. To make an intended break, raise the major of `API_VERSION`; to correct a
mistake that no client can rely on yet, add the label `api:breaking`. Either way the breaking
changes are still listed in the job's log. A new endpoint must be given a level in
`api.STABILITY`; a test fails otherwise.

## Errors

Errors answer `{"detail": "…"}`. Those a client should tell apart also carry a stable,
machine-readable `reason` (#411), so a client maps them to its own message without matching
text:

| Status | `reason` | When | `Retry-After` |
|---|---|---|---|
| 429 | `rate_limited` | The client is over the rate limit (`RR_RATE_LIMIT_PER_MIN`) | yes |
| 503 | `busy` | Every slot for heavy requests stayed taken for `RR_HEAVY_WAIT_S` | yes |
| 503 | `tripletrail` | TripleTrail does not answer | 10 s |
| 503 | `not_built` | The environment has no routing network yet (a new stack before its first build, #299): a journey, compare or diagnose that would otherwise answer 404 for a place or 422 for a date | 60 s |

While a network is rebuilt after a sync or a deploy, the old one keeps answering: `/api/meta`
says `rebuilding: true` for that environment (see below), and answers may be slower or from the
previous data. A planner worker only takes requests once it has warmed up (#394), so a client
never sees a cold worker. `GET /api/meta` also says `demo: true` on a public demo instance
(`RR_DEMO`).

## GET /api/places

`q` (1 to 100 characters), `env` (default `prod`), `limit` (1 to 50, default 10), `date` (ISO,
default today: only points valid that day, as the journey on that date sees them; 422 when it is
not a date). Answers
`Place[]`, best first: an exact UOPID first, then names that start with `q`, then TripleTrail's
full-text ranking (`tt:search` over `era:opName` and `era:uopid`, the last word as a prefix, so it
works as you type). Every operational point of the environment is searchable, also one that is not
on the routing network; `POST /api/journeys` answers 404 for such a place.

## GET /api/places/nearest

`lon`, `lat` (WGS84), `env`, `date` (as above). Answers the `Place` a map click resolves to: of
the ten nearest operational points valid on the date, the nearest one on the routing network. 404
when none of them is. A journey snaps its positions the same way, on its own `date`.

## Snapping

The planner resolves a `PlaceRef` (an operational point IRI, or a position, which takes the
nearest point as above) to vertices of the routing network (`rinf_routing/network/places.py`):

| Where the point is | A route starts at | and ends at |
|---|---|---|
| On micro topology, placed through its net point reference, else its net area reference | `<op>#dep`, which leaves into each element it is placed on in both directions | `<op>#arr` |
| On the section-of-line level (no micro topology, or its graph fails the quality gate) | the point's IRI | the point's IRI |

Points along an edge (between operational points) are not snapped yet.

## GET /api/meta

Response: `Meta`: the environments, and every rule of `rules/rules.ttl` as a `RuleInfo` with its
class, scope, mitigations, help text and `vehicle`, the values the rule reads from a vehicle
(issue #90). The vehicle editor draws one field per `VehicleParam`:

- `key`: where the value goes in `Vehicle.values` (the rule's `rr:key`); `path`: the ERA vehicle
  property it comes from (the last step of the rule's `compat:vehiclePath`, or its field's).
- `datatype`: `concept` (pick from `values`, several allowed: `multiple`), `decimal`, `integer`
  (`rr:datatype xsd:integer`) or `boolean`; `unit` from `rr:unit`; `group` from `rr:paramGroup`.
- `era_factor`: multiply the ERA property's value, as ERATV gives it, by this to get the value in
  `unit` (the rule's `compat:factor`). Only axle load has one (0.001: ERATV in kg, the rules in t);
  for every other parameter ERATV and the rules use the same unit (#143, as RINF Atlas's
  `atlas:pathFactor`).
- `combine_by`: how several vehicles' values make the train's: `rr:combineBy` (`sum`, `max`, `min`,
  `intersection`, `union`, `all`, `spacing`, `ratio`), else what the constraint implies (`max` for a
  minimum, `min` for a maximum, `intersection` for concepts, `all` for booleans). The web uses it
  too to pick one of the nested values ERATV gives a vehicle.
- `values` (concepts): the ERA code list of the track property the rule compares with
  (`era:inSkosConceptScheme`, deprecated concepts left out), with English labels; the rule's
  `compat:noneValue` first, marked `none`. `comment` is the ERA property's `rdfs:comment`, else
  the rule's.
- An `rr:Input` the rule reads (its `compat:selectBy` or `compat:field` names its `rr:key`) comes
  after the rule's own parameter (#124): the maximum speed under the load capability rules, the
  pantograph spacing under raised pantographs. An input is no rule of its own, so the same
  parameter can come under several rules: the editor shows one field per `key`.
- `inputs`: the `rr:Input`s that no rule lists under `vehicle` (#349), as `VehicleParam`s in
  `rr:order`, each with its `scope` and `order`: braked mass, braked mass percentage, brake
  position, service and brake response time today. A choice (`rr:option`) lists its options in
  `values`, in `sh:order`.

The rules are read once; the code lists, labels and comments come from TripleTrail (the first
environment's dataset) on the first request that reaches it. Until then the parameters come
without them. The response carries an `ETag`; `If-None-Match` with it gives 304.

## POST /api/trains/combine

Request: a `Train` (vehicles, and groups front to back that name a vehicle with a count, a kind
`traction` or `load`, and the roles `leading_cab` and `pantograph_raised`). Response:
`CombinedTrain`, one `CombinedValue` per rule of `rules/rules.ttl`.

Per rule, the groups in the rule's `rr:scope` count (all, traction units, the leading cab or the
first group, raised pantographs, the last group, or a value entered in `Train.values` for the
whole train), and `rr:combineBy` makes one value of theirs (docs/rules.md). A value entered in
`Train.values` always wins. `set_by` names the vehicles without which the value would differ
(all of them for a sum; each tied vehicle for a tie). `value` is `null` when a vehicle that
counts has no value: the rule is then not checked. `applicable` is `false` (and `value` `null`)
when the scope selects no group, for example raised pantographs on a diesel train: the rule is
then not applicable (ADR 0004). Vehicles with no value in common for a
terms rule give `["urn:rinf-routing:no-common-value"]`, which matches no track.

Errors: 422 when a group names a vehicle the train does not have, or a value has the wrong
shape (a word where a number is expected). Nothing is stored or logged (ADR 0007).

## POST /api/journeys

Request: `JourneyRequest`. `trains[0]` is the train the user wants to run; further trains are
alternatives used for staged journeys and the vehicle matrix. Options map to levels:
`accept_missing_data` admits B, `accept_operational` C, `accept_exceptional_transport` D.

`env` picks RINF PROD or UAT. `date` is the day the journey runs, past or future (empty means
today): only elements valid on that date are routed over (ADR 0011).

Response: `JourneyResponse` with 1 to `max_plans` plans, best first. The unconstrained shortest
route is always included (`is_shortest: true`), even at level E. Each plan's level is the worst
of its legs; each leg's the worst of its segments. `diagnosis_available` is true when no plan
reaches the level the options accept. `date` is the day the plans were computed for (the
request's, else today in UTC). `datasets` lists the RINF datasets that publish the operational
points the plans pass, with their title and `published` (ERA's modification date) where RINF
Atlas records them; without worker records the label is the graph's code and `published` is
empty.

**What differs from today** (#294). For a `date` other than today, each plan's `changes` lists
what along it differs from today's network, by leg and segment:
- `new`: an element (track or section of line) that is not valid today in any version, with
  `valid_from`.
- `changed`: another version of the element, sharing its `era:canonicalURI`, is valid today
  (`today_element`), and a rule reads another value or gives another result on the two
  versions. The change has the rule `key`, `value` and `today_value`, and `result` and
  `today_result`. A new version with the same values (Germany's yearly republication) is not
  listed.

`closed_today` lists the elements of today's shortest route (tier 5, the main train) that are not
valid on the date in any version, with `valid_until`. The plans cannot show them because they
avoid them. Both lists are empty for today. If TripleTrail fails while they are read, they stay
empty and `timings_ms` has `changes_failed`. `timings_ms.changes` is their time.

Errors: 422 for an invalid request or a `date` before the first validity window; 404 when a place cannot be snapped (body names it); 503 when
TripleTrail is unreachable.

How plans are found (ADR 0014, `journeys/search.py`): the five search tiers run at once, each
asking for 3 routes; tier 5 has no rule filter and its first route is the shortest. Routes that
pass the same operational points in the same order differ only inside stations, so only the
shorter is kept (the stricter tier on a tie). Every distinct route is reported, then ranked by
level, handovers, length and tier. `plan.tier` is the tier that found it. `timings_ms` gives
`snap`, `route` (and `tier_1` to `tier_5`), `report` and `total`.

Each train in `trains` gets its own tiered search, and all their plans are ranked together, so
the time a request takes grows with the number of trains.
`date` picks the network of its validity window (ADR 0011, #92).

**Staged journeys** (ADR 0015, #203). A staged search runs when the request has two trains or
more, `max_handovers` > 0 and no via points. It finds plans that hand over from one train to
another on the way:

- A **traction change** keeps the same load behind other traction and needs
  `allow_traction_change`.
- **Transloading** moves to another load and needs `allow_transloading`.
- A **change of trains** is between trains without load.

Handovers happen at these places:

- curated facilities (`GET /api/facilities`) and the request's own `facilities`;
- stations, freight terminals, yards and border points, for a traction change, when
  `handover_at_stations` is on (the default);
- stations, for a change of trains.

These places must lie within `RR_HANDOVER_CORRIDOR_KM` (200) of the unconstrained route, and at
most 40 are used. Each sequence's legs are routed and reported with their own train at the
accepted tier.

A handover adds a fixed planning weight to the plan's cost (`handover.cost_km`, from
`RR_COST_*_KM`). The plan's level is the worst leg's level. `timings_ms` adds `handover_places`,
`staged_search` and `staged_legs`. If TripleTrail fails or times out during the staged search,
the response holds only the single-train plans and `timings_ms` has `staged_failed`.

**How many trains get their own search** (#260). The first `RR_MAX_TRAINS_FULL_SEARCH` trains
(default 3: the main train and two alternatives) each get a full tiered search. Every further
train is only reported along the main train's candidate routes: its plans show how it fares on
those routes, and a route that only it could take is not found. `trains_not_searched` lists the
ids of those trains, empty when the cap did not apply. The staged search (above) still uses
every train. A request carries at most 8 trains (`MAX_TRAINS`); more is refused with a 422
by validation.

**Place codes** (rinf-routebook#55). A leg's `places` are operational point IRIs; in most
countries the IRI does not contain the UOPID (checked on rinf-plus 2026-12-05: most graphs use hashes).
`place_uopids` gives each place's `era:uopid` as published, in the same order (null where RINF
gives none), and each segment has `from_place_uopid` and `to_place_uopid`.

**Via and avoid** (#155). `via` places are passed in order: each tier routes leg by leg (one
route per tier). `avoid` keeps every tier's routes away from places: an operational point (by
IRI or position) leaves out every edge that passes it; any other IRI, such as a section of line,
a line or a track, leaves out its tracks. With either, the best route without them is searched
too (one route per tier, the strictest found is reported), and a plan that is worse than it, by
level or by length, carries `constraint_cost` (that route's level and length, and a sentence).
`timings_ms.without_via_avoid` times that search.

### Plan structure

A plan has legs (one per train used), a leg has segments, in route order (ADR 0014):

- A **segment** is a run of consecutive edges with the same network level (`micro`, `sol`,
  `border`), country, infrastructure manager and findings. `from_km` and `to_km` are distances
  along the leg; `elements` lists the tracks (or sections without tracks) it covers.
  `sections` lists the sections of line those elements are part of, and `line_ids` their national
  line numbers (`era:nationalLine/era:lineId`, for example "6343"), for the driver cover (ADR
  0015). A segment inside a station, whose tracks belong to an operational point only, has none.
- In a staged journey each leg is reported with its own train (`leg.train`), and the plan's level
  is the worst leg's level. Its length is the legs' lengths added up, and its `handovers` say
  where the trains change.
- `segment.findings` holds only what is not a pass: `fail`, `unknown` and `not_checked`, each
  with both values, the vehicles that set the train's value (`set_by`, by id), the rule's class
  and a sentence, which names those vehicles by label. All results, passes included, come from `/api/journeys/explain`.
- A failed finding carries `passes_with` where the rule can say in one condition: the train
  values that would pass the track (`one_of` or `all_of` the IRIs or choices in `values`,
  `at_most`/`below`/`at_least`/`above` a number in the track's units, or `equipped`). Records,
  ranked categories and braking distances leave it out.
- `segment.suggestions` (#138), best resulting level first: per finding, the change that would
  resolve it and the segment's `level` then, the other findings unchanged. `kind` is `vehicle`
  (a value that passes, from `passes_with`, or one to enter where the train has none),
  `derogation` (a derogable technical rule, ADR 0004) or `data` (RINF lacks the track's value).
  The web app names the rule and its vehicle parameter from `RuleInfo` by `key`.
- On a **section of line** the route does not pick a track: the segment takes the running track
  of the section with the best level, and its sentences end with "(at least one track of this
  section)". A section without tracks is judged on its own.
- `segment.from_place` and `to_place` are the first and last operational point of the segment
  (the last point before, or the first after, when it starts or ends inside a micro element).
  `leg.places` lists every operational point the leg passes, in order, even inside one segment.
  `from_place_label`, `to_place_label` and `infrastructure_manager_label` are their names
  (`era:opName`, else `era:name`, `skos:prefLabel` or `rdfs:label`), read from the environment's
  RINF dataset; null when it has none (#153).
- Levels: segment from its findings, leg the worst of its segments, plan the worst of its legs
  (`levels.py`). `finding_counts` counts a plan's segments per level.

## POST /api/journeys/compare

The vehicle alternatives matrix (#160): the body of `POST /api/journeys` with up to five
`trains` (distinct ids), all compared as main trains.

- `trains[]`, in the request's order: `level` and `plan` are the train's best plan (rank 1 of
  its own search, as `/api/journeys` would rank it), null when no route was found;
  `diagnosis_available` as in `/api/journeys`, for that train.
- `rules[]`: only the rules whose result differs between the trains that have a plan, with
  `results` per train id: the rule's worst result over the segments of that train's best plan,
  `pass` when it found nothing there. The web names a rule from `RuleInfo` by `key`.
- Shared work runs once: the places are snapped once and tier 5 (no rule filter) is routed once
  for all trains; tiers 1 to 4 and the reports run per train, side by side. `timings_ms` gives
  each train's as `<train id>.route`, `<train id>.report`, ...

## POST /api/journeys/diagnose

Request: the same `JourneyRequest` as `/api/journeys`. Call it when `diagnosis_available` is
true. It diagnoses the main train (`trains[0]`) at the search tier the options accept (A only:
tier 1; missing data: 2; operational: 3; exceptional transport: 4), on the journey's `date`,
leg by leg with via points, and returns a `Diagnosis` for the first leg that is cut (`leg`):

- `connected`: a route reaches the accepted level; nothing to explain.
- `not-connected`: no track joins the two places that day, whatever the train. `datasets`
  names the datasets of the two places.
- `cut-by-rule`: the network joins them, but rules leave out every way. `cuts` groups the left
  out edges by rule, most edges first, each with the rule's sentence for one of them (both
  values), the operational points on the origin's side (`places`) and the tracks (`elements`).
  `rule` is the key of the first cut, `frontier` the points of every cut, and `message` the
  first cut's sentence with its places. A staged request (more than one train, transloading
  allowed, a handover left) cut by the track gauge also says when no curated transloading or
  gauge change facility is at the frontier (#307, ADR 0015).
- `cut-by-avoid`: avoiding the request's `avoid` places leaves no route for this leg, at this
  level or at all, but there is one without avoiding them.
- `cut-by-via`: this leg has no route at this level, but the journey without the via points
  does.

Avoided places are left out of every search and reach, also for `cut-by-rule`.

For a map (#173), each cut has `geometry`, the GeoJSON line of its cut edges (`rr:geom`, a
LineString or MultiLineString). `cut-by-rule` and `not-connected` also give `origin_area` and
`destination_area`: GeoJSON outlines of the network the origin reaches and of the network joined
to the destination, under the tier's rules (`cut-by-rule`) or for any train (`not-connected`).
Each is the concave hull of the 0.05° grid cells (about 5 km) that the part's edges end in,
simplified to the grid and rounded to 3 decimals, usually a Polygon; null when the part holds no edge (the train can use no track at
that place). The outlines are left out (null, `timings_ms.areas_failed` counts them) when
their query fails or takes more than 15 s; the rest of the diagnosis still comes.

How (a stopgap until tripletrail#945, `engine/stopgap/diagnoser.py`): what the origin reaches
under the tier's rules and what is joined to the destination are two parts of the network; the
edges between them are the ones the rules left out (when the parts do not touch, the edges
leaving the origin's part). The Reporter names the rule behind each. Errors as for
`/api/journeys`.

## POST /api/network/levels

The Network view (#158). Request: `NetworkLevelsRequest`, with `bbox` as `[west, south, east,
north]` in degrees, `env`, `date` (default today) and `train` (as in `POST /api/journeys`).
Response: `NetworkLevels`, a GeoJSON FeatureCollection of the routed edges (`rr:Edge` in
`net-{env}`, ADR 0013) whose geometry meets the bbox and that are valid on `date`, one
LineString feature per edge with `track`, `network` (`micro` or `sol`) and `level`. `levels`
counts the features per level (and `none`). At most `limit` edges (20,000, the default) come
back; `truncated` says there were more, so the map should zoom in. Features come worst level
first, so a map that draws them in order shows the best of a section's tracks on top. 422 for a
bbox that is not west < east and south < north, a bad date or a bad train; 502 when TripleTrail
fails a query or the validation.

An edge's level is the train's level on its track as the search tiers see it (ADR 0004): A
when the track passes tier 1's rules for the train, B tier 2, C tier 3, D tier 4, else E.
TripleTrail compiles each tier's rules for the train's profile into SHACL shapes
(`rail:compatibilityShapes`) and validates the bbox's tracks against them (`POST
/net-{env}/shacl`). As in routing, a rule the train has no value for is not checked, so a
route's level from the Reporter can be lower (B). An edge without a track (a section of line
without running tracks) has no level; without `train` no edge has one. Levels are kept per
train profile and track for 10 minutes, so panning validates only tracks not seen yet.

On PROD (2026-12-05, a 500 m electric AC 25 kV train of gauging GC): Belgium (5,271 edges)
takes 0.6 s cold; Germany at the 20,000 cap 2.6 s cold and 0.8 s warm, most of it the 10 MB
response. `web/src/api/fixtures/network-levels-fixtureland.json` is the Fixtureland answer for
that train, one edge at each level and more.

## POST /api/network/edge

One edge of the Network view explained for a train (#222). Request: `NetworkEdgeRequest`
`{env, date?, id, train}`, where `id` is a feature's `id` from `POST /api/network/levels`.
Response: `NetworkEdge` `{id, level, track, findings}`: the level and findings that a plan's
segment over this edge alone shows. They come from the Reporter's findings for the edge's track,
or on a section of line from the section's best track, with the same fail, unknown and
not-checked findings, messages and `passes_with`. An edge without a track has `level: null`
and no findings. 404 when there is no such edge in `env` on `date` (default today), 422 for
a bad train, 502 when TripleTrail fails.

The level can be lower than the map's (B instead of A): the map's level is the search tiers',
which skip a rule the train has no value for, while the Reporter reports it as not checked. On
PROD a click takes about 0.08 s.

## POST /api/drivers/cover

Body `CoverRequest` (ADR 0016): a plan the user chose, its trains and a pool of drivers. Driver
records are personal data. The planner reads them for this one answer and never logs, stores or
caches them, and no error names a driver. The answer has one `LegCover` per leg:

- `stretches`: the runs between the operational points the leg passes (`Leg.stops`, each with
  its km and the sections of line since the previous stop), with consecutive ones merged where
  nothing a driver needs changes (sections of line, national lines, infrastructure manager,
  operating language). A driver changes only at the operational point between two stretches,
  so at least wherever a section of line ends, also inside one segment (#385). A plan stored
  before `stops` existed gives its segments instead.
- `coverage`: per driver and stretch, `ok` or the `reasons`. `category` means category B is
  needed to drive a train. `vehicle` means no competence for the leading traction unit (its
  vehicle id, ERATV type, or a series that its label contains). `route_knowledge` means not every
  section of line is known, by section, by national line in its country, or as part of a route
  known between two operational points that enclose the stretch on this leg. `system` means the
  driver is trained on none of the train protection systems the leading cab carries.
  `language` means the stretch's operating language is missing at the level needed (B1 by
  default). `expired` means the competence exists but its `valid_until` is before the plan's
  date (or today).
- `cover`: from the first stretch on, the driver who can go furthest, then the next, so the
  fewest drivers. `gaps` are the stretches nobody can take, and the cover starts again after one.
- `runs` on each driver's coverage and `gap_runs` on the leg group the same answers (#428):
  consecutive stretches with the same `ok` and `reasons` become one run, and consecutive gaps
  one gap from a point to a point, with `from_stretch` and `to_stretch` (inclusive) indexing
  `stretches`. With `"detail": "runs"` in the request, `parts` and `gaps` come back empty and only
  the runs are sent. On Antwerp to Milan (340 stretches) with 200 drivers that is 0.24 MB instead
  of 4.4 MB. The default, `"stretches"`, sends both, as before.

The operating languages come from `data/im-languages.ttl` (#234): an entry for the
infrastructure manager, else the country's. Where an entry lists several languages, any one at
the level will do, and the stretch's `language` lists them separated by `/` (`de/fr/nl`). A
stretch whose IM and country have no entry needs no language. A segment inside a station has no
section of line, so it needs no route knowledge.

## ERATV

Ported unchanged from RINF Atlas (`api/app2/eratv2.py`), so the web app can pick a vehicle type
from the European Register of Authorised Types of Vehicles. The records live in the Atlas dataset
(`RR_ATLAS_DATASET`, default `atlas`) and are written by Atlas's worker; the planner only reads
them and queues requests. Field names stay camelCase, as in Atlas.

| Method and path | Purpose |
|---|---|
| `GET /api/eratv` | `lookup` (lookups on, `RR_ERATV_LOOKUP`), `stored` types, `ready` (vocabulary loaded) |
| `GET /api/eratv/types?q=&limit=` | Stored types by Type ID, name or manufacturer. Uploads are left out |
| `GET /api/eratv/types/{typeId}` | One type: summary values, unmapped fields, coverage, Turtle |
| `POST /api/eratv/types/{typeId}/fetch` | Queue a lookup at ERATV. `done` at once when stored |
| `POST /api/eratv/upload?filename=` | Queue an ERATV XML export (at most 5 MB). Drafts and cancelled types are refused |
| `GET /api/eratv/requests/{id}` | A queued lookup or upload and its outcome |

Errors: 400 for a malformed Type ID or upload, 404 for an unknown type or request, 413 for an
upload over 5 MB, 429 when 20 requests are already queued, 503 when lookups are turned off.
Uploads are untrusted: they are converted by the worker and never answer a lookup.

## GET /api/facilities?env=

Response: a list of `Facility`, the curated facilities (`data/facilities.ttl`, ADR 0015) as
the last network build matched them to `env`'s operational points by UOPID (graph
`http://w3id.org/rinf-routing/graph/facilities` of `net-{env}`), sorted by IRI. Each has `iri`,
`label`, `uopid`, `kinds` (`transloading`, `traction_change`, `gauge_change`), `gauges` (track
gauge concepts) and `source: "curated"`. `place` is the matched operational point with its
position, as `/api/places` gives it (null when it has none), or null when the UOPID matched
nothing. An empty list before the first build; 422 for an unknown `env`. Cached for 60 s. On
PROD (2026-12-05) all seven facilities match.

## GET /api/datasets?env=

Response: `DatasetList`, one `DatasetInfo` per provider graph of `env` (`prod` or `uat`; 404
for another). Rows are sorted by graph. Removed datasets are left out. The response is cached
for 60 s.

What a dataset is comes from RINF Atlas's worker records in the `atlas` dataset: `title`,
`provider`, `country`, `published` (ERA's modification date), `status` and `triples`. Without
worker records (data loaded by hand) the provider graphs are listed with their triple counts,
and those fields are empty. `sections_of_line`, `sections_with_tracks` (sections whose running
track the rules can judge) and `operational_points` are counted in the environment's data.

`routing` comes from the last network build (ADR 0009):

| Case | `level` | `routable` | `reason` |
|---|---|---|---|
| Micro topology passes the quality gate | `micro` | true | none |
| Micro topology fails the gate | `sol` | true | its share of routable sample pairs against the sections of line's |
| Micro topology with no operational point placed on it | `sol` | true | says so |
| Sections of line without running tracks | `sol` | true | the rules find no track values |
| Sections of line | `sol` | true | none |
| No sections of line | none | false | nothing to route on |
| No network built yet | none | false | says so |

`micro_published` is true when the dataset has linear elements and net relations.
`placed_points`, `micro_share` and `sol_share` are the gate's numbers for datasets with micro
topology. `network_built_at` and `network_data_version` say which build the column is from.
`web/src/api/fixtures/datasets-prod.json` is a PROD response from 2026-12-04, trimmed to six
rows.

## GET /api/datasets/{env}/change-dates?from=&until=

Response: `ChangeDates`, the dates on which `env`'s network changes, for a date picker to mark
(#94). A change is a RINF entity (track, operational point, element, section of line, ...)
becoming valid that day (`starts`) or no longer being valid (`ends`: its validity ended the day
before, as RINF's end dates are inclusive). `from` defaults to today (UTC) and `until` to
2032-12-31; both are `YYYY-MM-DD` (422 otherwise), and an unknown `env` is 404.

```json
{"env": "prod", "from": "2026-12-05", "until": "2032-12-31",
 "dates": [{"date": "2026-12-07", "starts": 0, "ends": 15},
           {"date": "2027-01-01", "starts": 130337, "ends": 157622}, ...]}
```

The dates come from the last network build, which keeps them from its first routing date on. A
network built before builds kept them is read from RINF's validities once per data version
(about 10 s on PROD). PROD on 2026-12-05 had 33 such dates up to 2032, the example's two among
them.

