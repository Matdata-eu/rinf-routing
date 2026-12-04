# Planner HTTP API

Field definitions live in `planner/rinf_routing/models.py` and the generated
`planner/openapi.json` (served at `/api/openapi.json`, browsable at `/api/docs`). This page
describes behaviour. ADR 0008 governs changes.

| Method and path | Status | Purpose |
|---|---|---|
| `GET /api/health` | done | `ok` when TripleTrail answers |
| `GET /api/meta` | skeleton | Environments, data versions, network levels per country, rules with classes |
| `GET /api/places?q=` | planned | Operational points and facilities by name or code |
| `POST /api/trains/combine` | planned | A train's vehicles combined into one profile, with `set_by` |
| `POST /api/journeys` | 501 | Ranked plans with legs, segments, findings, geometry |
| `POST /api/journeys/explain` | planned | Every rule for one segment, with both values and the rule text |
| `POST /api/journeys/diagnose` | planned (phase 2) | Where and why the network is cut |
| `POST /api/network` | planned (phase 2) | Level of every section of line for one train |
| `POST /api/drivers/cover` | planned (phase 4) | Which drivers can take which part of a plan |
| `/api/eratv/...` | done | RINF Atlas's ERATV lookups, unchanged |
| `POST /api/exports` | planned (phase 2) | PDF, CSV, GeoJSON, Turtle |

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
