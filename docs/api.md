# Planner HTTP API

Field definitions live in `planner/rinf_routing/models.py` and the generated
`planner/openapi.json` (served at `/api/openapi.json`, browsable at `/api/docs`). This page
describes behaviour. ADR 0008 governs changes.

| Method and path | Status | Purpose |
|---|---|---|
| `GET /api/health` | done | `ok` when TripleTrail answers |
| `GET /api/meta` | skeleton | Environments, data versions, network levels per country, rules with classes |
| `GET /api/datasets?env=` | done | The environment's datasets, with the routing column |
| `GET /api/places?q=` | planned | Operational points and facilities by name or code |
| `POST /api/trains/combine` | done | A train's vehicles combined into one profile, with `set_by` |
| `POST /api/journeys` | 501 | Ranked plans with legs, segments, findings, geometry |
| `POST /api/journeys/explain` | planned | Every rule for one segment, with both values and the rule text |
| `POST /api/journeys/diagnose` | planned (phase 2) | Where and why the network is cut |
| `POST /api/network` | planned (phase 2) | Level of every section of line for one train |
| `POST /api/drivers/cover` | planned (phase 4) | Which drivers can take which part of a plan |
| `/api/eratv/...` | planned | RINF Atlas's ERATV lookups, unchanged |
| `POST /api/exports` | planned (phase 2) | PDF, CSV, GeoJSON, Turtle |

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

