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
