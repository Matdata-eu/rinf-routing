# Running the planner

How to watch the planner in production (#288). The endpoints below sit at the planner's root,
outside `/api/`, so the web container's nginx does not serve them to the public. Scrape and
probe the planner directly (compose publishes it on `127.0.0.1:${RR_PLANNER_PORT:-8000}`).

## Health

| Endpoint | Use | Answer |
|---|---|---|
| `GET /healthz` | Liveness. Restart the container when it fails. | `200 {"status": "ok", "version": …}` while the process answers. It does not ask TripleTrail. |
| `GET /readyz` | Readiness. Send traffic only when it is 200. | `200` when TripleTrail answers and every environment in `RR_ENVS` has a routing network, else `503`. The body lists each network's `data_version`, `schema_version`, `built_at` and `build_seconds`. `current_schema: false` means an older planner built it and the watcher will rebuild it. The planner still serves it meanwhile. `?fresh=true` also asks each network's current data version and adds `up_to_date`; it is `503` until every network is built by this planner from the data TripleTrail holds now (no rebuild due or running). Use it after a deploy, not for frequent probes. |
| `GET /api/health` | Kept for the web and old checks | `ok` or `degraded` (TripleTrail). |

The Docker image's `HEALTHCHECK` calls `/healthz`. A network build takes about ten minutes on
PROD, so a fresh install stays not ready until the first build ends.

## Metrics

`GET /metrics` returns the Prometheus text format. The image runs two uvicorn workers and sets
`PROMETHEUS_MULTIPROC_DIR`, so one scrape covers both. The network gauges are read from
TripleTrail at most once a minute, on a scrape.

| Metric | Type | Labels | What |
|---|---|---|---|
| `rr_http_requests_total` | counter | `method`, `route`, `status` | Requests per route template, for example `/api/journeys`. `/metrics` and `/healthz` are not counted. |
| `rr_http_request_duration_seconds` | histogram | `method`, `route` | Request time. |
| `rr_search_stage_seconds` | histogram | `stage` | Journey search stages: `snap`, `tier_1` to `tier_5`, `route`, `report` (the Reporter), `staged`, `total`. |
| `rr_tripletrail_request_seconds` | histogram | `operation`, `outcome` | TripleTrail requests: `query`, `update`, `shacl`, `data` (Graph Store). Outcome is `ok`, `error` (an HTTP error status) or `unreachable`. |
| `rr_network_build_seconds` | gauge | `env` | How long the last network build took. |
| `rr_network_built_timestamp_seconds` | gauge | `env` | When the network in use was built. Its age is `time() - rr_network_built_timestamp_seconds`. |

Process metrics (`process_*`, `python_*`) come with the client library when there is one worker.

### Alerts to set

| Alert | Expression (PromQL) | For |
|---|---|---|
| Planner not ready | `probe_success{job="rinf-routing-readyz"} == 0` (blackbox probe of `/readyz`) | 15 min (longer than a build) |
| Server errors | `sum(rate(rr_http_requests_total{status=~"5.."}[5m])) / sum(rate(rr_http_requests_total[5m])) > 0.05` | 10 min |
| Slow journeys | `histogram_quantile(0.95, sum by (le) (rate(rr_http_request_duration_seconds_bucket{route="/api/journeys"}[15m]))) > 10` | 15 min |
| TripleTrail failing | `sum(rate(rr_tripletrail_request_seconds_count{outcome!="ok"}[5m])) > 0.1` | 10 min |
| Network stale | `time() - max by (env) (rr_network_built_timestamp_seconds) > 9 * 86400` | 1 h |
| Build slower than usual | `rr_network_build_seconds > 1800` | — |

ERA publishes RINF updates weekly, so a network older than nine days means the watcher or the
sync has stopped. Tune the thresholds to what you measure.

## Logs

The planner logs to stderr, one JSON object per line (`RR_LOG_FORMAT=json`, the default; `text`
for reading by hand). `RR_LOG_LEVEL` sets the level (default `INFO`).

```json
{"time": "2026-12-05T10:40:42.788+00:00", "level": "info", "logger": "rinf_routing.access", "message": "request", "request_id": "abc-123", "method": "POST", "route": "/api/journeys", "status": 200, "duration_ms": 2690.4}
```

- **Request id.** A caller's `X-Request-ID` is kept when it is a plain token (letters, digits,
  `.`, `_`, `-`, at most 64 characters). Otherwise the planner makes one. Every line logged
  while the request runs carries it, and the response returns it in `X-Request-ID`.
- **One access line per request** names the route template, never the raw path or query
  string. Uvicorn's own access log is off, because it logs both.
- **No user data** (ADR 0016). No request or response bodies, and no train, vehicle or driver
  fields, in logs or in metric labels. Search timings named after a train (`train_<id>`) stay in
  the response and never become metrics. `tests/test_ops.py` sends a journey with marked train
  and vehicle names at `DEBUG` level and fails if any of them shows up in the logs or in
  `/metrics`. `tests/test_drivers.py` does the same for drivers.

## Limits

Every number is per uvicorn worker, set by environment variable. The image runs two workers, so the
effective rate limit and heavy-request cap are double what is set.

| What | Default | Answer |
|---|---|---|
| Request body (`RR_MAX_BODY_BYTES`) | 1 MB | 413 before the body is read. Bodies without `Content-Length` are counted as they arrive. |
| Driver cover body (`RR_MAX_COVER_BODY_BYTES`), which carries a whole plan | 16 MB | 413 |
| ERATV upload body (`RR_MAX_UPLOAD_BODY_BYTES`). The endpoint also checks its own 5 MB. | 6 MB | 413 |
| Request fields | see below | 422 by validation |
| Rate limit per client address on `/api/` (`RR_RATE_LIMIT_PER_MIN`, `RR_RATE_LIMIT_BURST`) | off (0), burst 20 | 429 with `Retry-After` |
| Heavy requests at once: journeys, compare, diagnose, network levels and edge, driver cover (`RR_MAX_HEAVY_REQUESTS`) | 4 | A request waits up to `RR_HEAVY_WAIT_S` (10 s) for a slot, then gets 503 with `Retry-After`. |
| TripleTrail calls: timeout (`RR_TIMEOUT_S`) and connect timeout (`RR_TRIPLETRAIL_CONNECT_TIMEOUT_S`) | 30 s, 5 s | 503 or 500 on the request. A network build uses its own, longer timeouts. |
| TripleTrail connections open at once (`RR_TRIPLETRAIL_MAX_CONNECTIONS`) | 32 | Further calls wait for a free connection. |
| TripleTrail's own timeout (`deploy/tripletrail-limits.json`) | 120 s for a request that asks for none, at most 1800 s | Every planner call asks for its own timeout (`?timeout=`): `RR_TIMEOUT_S` for API requests, 900 s for a network build, whose final MOVE takes minutes on PROD. |

Field bounds (`models.py`):
- ids, labels, keys and codes: 200 characters. IRIs and text values: 2,000.
- A request: 8 trains (5 to compare), 10 vias, 50 avoided places, 100 facilities.
- A train: 50 vehicle types, 100 groups, 300 values. A vehicle: 300 values, 100 items in a list value, and a group count of 200.
- Positions are in degrees within ±180 and ±90. A network view bbox must have west < east and south < north, and the edge `limit` (at most 20,000) bounds its answer.
- A cover takes 200 drivers. Each driver has at most 2,000 route knowledge entries, 200 vehicles, 50 systems and 20 languages.
- Place search `q`: 100 characters. ERATV search: 100.

**Client address.** Requests reach the planner through the web container's nginx, so the address
the rate limit uses must come from `X-Forwarded-For`. nginx appends the client's address to it in
`/api/`. Uvicorn's `--proxy-headers` reads it only from addresses in `FORWARDED_ALLOW_IPS`. The
image sets this to loopback and the private ranges Docker networks use, where nginx is. Uvicorn
then takes the right-most entry that is not trusted, which is the address nginx appended, so a
client cannot choose its own bucket by sending the header. If another proxy (a TLS terminator)
sits in front of nginx, configure nginx's `real_ip` module for it, or every user shares that
proxy's bucket. Keep the planner's port unpublished, or published on loopback only as compose
does, because a caller inside a trusted range can set the header. The rate-limit defaults depend on how the
planner is hosted, so set them for a public demo. 30 a minute with a burst of 20 lets a person
plan freely.

## Load test

`tests/load/` holds a Locust script for the planner (#323). Each simulated user waits 1 to 3 s
between requests and mixes, by weight: place search 6, network tiles 3, a single-train journey 4
(Oslo to Bergen electric or diesel, Antwerp to Milan), a compare of 3 trains 1, and the staged
grain train Hrubieszów to Koper 1. All requests use PROD.

Run it against any planner with `tests/load/run.sh <url> [root@<server>]`. It steps through
`LOAD_USERS` (default 1, 5, 10 and 25 users) for `LOAD_STAGE` each (default 3 minutes) and
writes `load-results/report.md` with p50, p95 and errors per request and stage. With an SSH
target it also samples `docker stats` on the server every 5 s, so the report shows peak memory
and CPU of the planner and TripleTrail. The staging workflow runs it when started with
`load_test` on. Locust then runs on the GitHub runner and reaches the planner through an SSH
tunnel, so every time includes that round trip.

The results and the defaults they lead to follow here once the first staging run is in.

## Threat model

What the planner exposes and how it is protected. Reviewed for #289.

| Threat | Protection |
|---|---|
| Large or deeply nested request bodies exhaust memory | Body size limits and field bounds (above). |
| Many requests, or many heavy ones, starve TripleTrail or the planner | Optional rate limit, the heavy-request cap, TripleTrail timeouts and the connection cap. |
| A public map request asks TripleTrail for a long timeout | TripleTrail lets a request raise its timeout up to `maxTimeout` (1800 s) for the planner's network build. nginx answers 400 to any `timeout` argument on the public `/tt/` paths, also percent-encoded, so those requests keep the 120 s default; the staging run checks it (#342). |
| SPARQL injection through IRIs, ids or search text | Every IRI from a request is checked against the SPARQL IRIREF grammar (`network/queries.is_iri`, the train profile's `_IRI`) before it is written as `<iri>`. Literals go through `json.dumps`. Edge ids are written as literals. ERATV type ids must match their pattern. |
| Personal data leaks (drivers, trains) | Drivers stay in the browser and are sent for one analysis. Logs and metrics carry no request fields (see Logs; tested). |
| TripleTrail's update token leaks | It is only sent as a bearer header from the planner, never logged or returned. TripleTrail is not published by nginx except its tiles, OGC and describe paths. |
| Operational endpoints are reached from outside | `/healthz`, `/readyz` and `/metrics` are outside `/api/`, and nginx serves only `/api/`. |
| An uploaded ERATV file is trusted | Uploads are marked `source: upload` and never answer a lookup (eratv.py). |
| Memory grows with what clients send | The Reporter's label cache is capped (50,000 concepts). |

**Known risk, until tripletrail#942.** Each distinct train writes a small profile node into
`net-{env}` (`engine/stopgap/profiles.py`), and the write drops TripleTrail's cached filters for
that dataset. A client that varies its train values on every request therefore adds triples and
slows routing until the next network build clears them. On a public instance the rate limit
bounds this. tripletrail#942 (vehicle values in the query) removes the write.
