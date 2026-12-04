# Planner HTTP API

Field definitions live in `planner/rinf_routing/models.py` and the generated
`planner/openapi.json` (served at `/api/openapi.json`, browsable at `/api/docs`). This page
describes behaviour. ADR 0008 governs changes.

| Method and path | Status | Purpose |
|---|---|---|
| `GET /api/health` | done | `ok` when TripleTrail answers |
| `GET /api/meta` | skeleton | Environments, data versions, network levels per country, rules with classes |
| `GET /api/places?q=` | done | Operational points by name or code (facilities later) |
| `GET /api/places/nearest?lon=&lat=` | done | The operational point on the routing network nearest a map position |
| `POST /api/trains/combine` | done | A train's vehicles combined into one profile, with `set_by` |
| `POST /api/journeys` | 501 | Ranked plans with legs, segments, findings, geometry |
| `POST /api/journeys/explain` | planned | Every rule for one segment, with both values and the rule text |
| `POST /api/journeys/diagnose` | planned (phase 2) | Where and why the network is cut |
| `POST /api/network` | planned (phase 2) | Level of every section of line for one train |
| `POST /api/drivers/cover` | planned (phase 4) | Which drivers can take which part of a plan |
| `/api/eratv/...` | planned | RINF Atlas's ERATV lookups, unchanged |
| `POST /api/exports` | planned (phase 2) | PDF, CSV, GeoJSON, Turtle |

## GET /api/places

`q` (1 to 100 characters), `env` (default `prod`), `limit` (1 to 50, default 10). Answers
`Place[]`, best first: an exact UOPID first, then names that start with `q`, then TripleTrail's
full-text ranking (`tt:search` over `era:opName` and `era:uopid`, the last word as a prefix, so it
works as you type). Every operational point of the environment is searchable, also one that is not
on the routing network; `POST /api/journeys` answers 404 for such a place.

## GET /api/places/nearest

`lon`, `lat` (WGS84), `env`. Answers the `Place` a map click resolves to: of the ten nearest
operational points, the nearest one on the routing network. 404 when none of them is.

## Snapping

The planner resolves a `PlaceRef` (an operational point IRI, or a position, which takes the
nearest point as above) to vertices of the routing network (`rinf_routing/network/places.py`):

| Where the point is | A route starts at | and ends at |
|---|---|---|
| On micro topology, placed through its net point reference, else its net area reference | `<op>#dep`, which leaves into each element it is placed on in both directions | `<op>#arr` |
| On the section-of-line level (no micro topology, or its graph fails the quality gate) | the point's IRI | the point's IRI |

Points along an edge (between operational points) are not snapped yet.

## POST /api/trains/combine

Request: a `Train` (vehicles, and groups front to back that name a vehicle with a count, a kind
`traction` or `load`, and the roles `leading_cab` and `pantograph_raised`). Response:
`CombinedTrain`, one `CombinedValue` per rule of `rules/rules.ttl`.

Per rule, the groups in the rule's `rr:scope` count (all, traction units, the leading cab or the
first group, raised pantographs, the last group, or a value entered in `Train.values` for the
whole train), and `rr:combineBy` makes one value of theirs (docs/rules.md). A value entered in
`Train.values` always wins. `set_by` names the vehicles without which the value would differ
(all of them for a sum; each tied vehicle for a tie). `value` is `null` when a vehicle that
counts has no value: the rule is then not checked. Vehicles with no value in common for a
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
reaches the level the options accept.

Errors: 422 for an invalid request; 404 when a place cannot be snapped (body names it); 503 when
TripleTrail is unreachable.
