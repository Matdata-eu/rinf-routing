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

`GET /metrics` returns the Prometheus text format. The image runs `RR_WORKERS` uvicorn workers (2 by default) and sets
`PROMETHEUS_MULTIPROC_DIR`, so one scrape covers them all. The network gauges are read from
TripleTrail at most once a minute, on a scrape.

| Metric | Type | Labels | What |
|---|---|---|---|
| `rr_http_requests_total` | counter | `method`, `route`, `status` | Requests per route template, for example `/api/journeys`. `/metrics` and `/healthz` are not counted. |
| `rr_http_request_duration_seconds` | histogram | `method`, `route` | Request time. |
| `rr_search_stage_seconds` | histogram | `stage` | Journey search stages: `snap`, `tier_1` to `tier_5`, `route`, `report` (the Reporter), `staged`, `total`. |
| `rr_tripletrail_request_seconds` | histogram | `operation`, `outcome` | TripleTrail requests: `query`, `update`, `shacl`, `data` (Graph Store). Outcome is `ok`, `error` (an HTTP error status) or `unreachable`. |
| `rr_network_build_seconds` | gauge | `env` | How long the last network build took. |
| `rr_network_built_timestamp_seconds` | gauge | `env` | When the network in use was built. Its age is `time() - rr_network_built_timestamp_seconds`. |
| `rr_network_build_rejected` | gauge | `env` | 1 when the last build was rejected as clearly worse than the network in use (see [Build guard](#build-guard)), 0 once a build is accepted. |

Process metrics (`process_*`, `python_*`) come with the client library when there is one worker.

### Alerts to set

Journey errors and journey time are watched against their service levels by burn-rate alerts
(see [Service levels](#service-levels), `deploy/monitoring/rules.yml`). The others:

| Alert | Expression (PromQL) | For |
|---|---|---|
| Planner not ready | `probe_success{job="rinf-routing-readyz"} == 0` (blackbox probe of `/readyz`) | 15 min (longer than a build) |
| TripleTrail failing | `sum(rate(rr_tripletrail_request_seconds_count{outcome!="ok"}[5m])) > 0.1` | 10 min |
| Network stale | `time() - max by (env) (rr_network_built_timestamp_seconds) > 9 * 86400` | 1 h |
| Build slower than usual | `rr_network_build_seconds > 1800` | — |
| Network build rejected | `max by (env) (rr_network_build_rejected) == 1` | — |

ERA publishes RINF updates weekly, so a network older than nine days means the watcher or the
sync has stopped. Tune the thresholds to what you measure.

## Service levels

What the public demo promises (#434). It is an evaluation instance, so these are targets to
watch, not a contract.

| Level | Target, over 30 days | Measured by |
|---|---|---|
| Available | 99 % of the outside probe's checks pass | The Probe workflow, or an uptime service (below) |
| Journeys without a server error | 98 % of `POST /api/journeys` answer without a 5xx | `rr_http_requests_total` |
| Journey time | 95 % of `POST /api/journeys` answer within 5 s | `rr_http_request_duration_seconds` (bucket `le="5"`) |

5 s is the staging budget for the slowest milestone journey (RINF-02, Antwerp to Milan;
docs/qa/README.md). Most journeys take well under 2 s.

**Burn-rate alerts.** `deploy/monitoring/rules.yml` records each level's error share over 5 min,
30 min, 1 h, 6 h and 3 days, and alerts the way the Google SRE workbook proposes:

| Alert | Fires when | Severity |
|---|---|---|
| `JourneyErrorBudgetBurn`, `JourneyLatencyBudgetBurn` | the budget burns 14.4× too fast over 1 h and 5 min, or 6× over 6 h and 30 min (2 % or 5 % of a month's budget gone) | page |
| `JourneyErrorBudgetSlowBurn`, `JourneyLatencyBudgetSlowBurn` | the share has been over the level for 3 days and 6 h | ticket |

The short window makes an alert stop soon after the problem does. An idle planner raises
nothing. CI checks the file with `promtool check rules`, and `rules.test.yml` tests that the
alerts fire on a fast burn and stay quiet when healthy or idle. Load the file into the
Prometheus that scrapes `/metrics`.

**The outside probe.** The planner's metrics stay green when the host's network, TLS or
reverse proxy is down, so `deploy/monitoring/probe.py` checks from outside, through the public
URL:

- `GET /api/health` answers with TripleTrail up;
- it finds Oslo S and Bergen with `/api/places`;
- `POST /api/journeys` plans the first warm-up journey within 30 s.

That journey is the public test train of `data/warmup.json`, with no personal data. A miss is
retried a minute later, and only two misses in a row fail the probe.

- **Probe workflow** (`.github/workflows/probe.yml`). It runs hourly on `RR_RUNNER_LIGHT`, else
  on GitHub's runners, and never on the demo host itself. Set the repository variable `RR_PROBE_URL` to the public URL to turn it on.
  A failed run is mailed to the workflow's last editor, and the run history is the availability
  record. If the workflow itself stops running, the gap shows in that history.
  On GitHub's runners, hourly costs about 720 runner minutes a month. Every 5 minutes would
  cost about 8,600, more than a private repository's free minutes. Once the demo runs on a
  host other than the NUC, and `RR_RUNNER_LIGHT` points at the NUC runner, the probe costs
  nothing: set the cron to `*/5 * * * *`.
- **Or a free uptime service, every 5 minutes.** Point a free uptime service (keyword monitor) at `GET <public
  URL>/api/health` and look for `"tripletrail":true`. Have it confirm a failure before alerting,
  which most do by checking again from a second location. This adds no load: the health check
  is cheap and asks TripleTrail only whether it is ready.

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

Every number is per uvicorn worker, set by environment variable. The image runs `RR_WORKERS`
workers (2 by default, 4 on staging), so the effective rate limit and heavy-request cap are that
many times what is set. A worker takes about one core and 0.5 GiB. Give it the cores TripleTrail
does not use: on staging's 8 vCPU, TripleTrail stayed under one core in the load test.

| What | Default | Answer |
|---|---|---|
| Request body (`RR_MAX_BODY_BYTES`) | 1 MB | 413 before the body is read. Bodies without `Content-Length` are counted as they arrive. |
| Driver cover body (`RR_MAX_COVER_BODY_BYTES`), which carries a whole plan | 16 MB | 413 |
| ERATV upload body (`RR_MAX_UPLOAD_BODY_BYTES`). The endpoint also checks its own 5 MB. | 6 MB | 413 |
| Request fields | see below | 422 by validation |
| Rate limit per client address on `/api/` (`RR_RATE_LIMIT_PER_MIN`, `RR_RATE_LIMIT_BURST`) | off (0) in the planner, 30 in `docker-compose.yml`; burst 20 | 429 with `Retry-After` |
| Heavy requests at once: journeys, compare, diagnose, network levels and edge, driver cover (`RR_MAX_HEAVY_REQUESTS`) | 2 | A request waits up to `RR_HEAVY_WAIT_S` (10 s) for a slot, then gets 503 with `Retry-After`. |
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
sits in front of nginx, set `RR_NGINX_TRUSTED_PROXY` (the web image, default loopback only) to
the address or range it comes from, or every user shares that proxy's bucket. nginx then takes
the client's address from that proxy's `X-Forwarded-For` (deploy/demo does this). Keep the planner's port unpublished, or published on loopback only as compose
does, because a caller inside a trusted range can set the header. The rate-limit defaults depend on how the
planner is hosted, so set them for a public demo. 30 a minute with a burst of 20 lets a person
plan freely.

**What an instance offers (#361).** A limited instance, such as the public demo, sets these. Unset,
the planner offers everything. `/api/meta` lists them under `limits`, so the web app can say why
something is missing.

| What | Default | Answer |
|---|---|---|
| Handovers a journey may ask for (`RR_LIMIT_MAX_HANDOVERS`), on journeys and diagnose | 4 (all) | 403 above it |
| Trains in a comparison (`RR_LIMIT_COMPARE_TRAINS`) | 5 (all) | 403 above it |
| Driver analysis (`RR_DRIVERS`) | on | 403 when 0, before the body is read |
| Downloads in the web app (`RR_EXPORTS`) | on | The web app hides them when 0. The planner has no export endpoint. |

The web app keeps to them (`web/src/state/limits.ts`): the handover picker and the compare screen
stop at the limit, and driver analysis, printing and the CSV and GeoJSON downloads are left out.
Each place says in one line that the full version has it. Exporting your own trains and drivers
stays, since that is your data, not a result.

## Reporter cache

The Reporter keeps, per environment and until the network is rebuilt, the rule data of the tracks
it has read, and the findings per train (#365). A repeated journey then skips both the reading
and the evaluation. Each worker keeps its own cache, bounded in code (`engine/stopgap/reporter.py`):
- **Rule data: 120,000 triples.** A triple takes about 870 bytes, so this is about 105 MB.
  Antwerp to Milan reads 75,000 for 1,890 tracks. New tracks that would pass the bound start the
  cache again.
- **Findings: 120,000.** A kept finding takes about 1.5 kB, so this is about 180 MB. Antwerp to
  Milan keeps 55,000 per train. Findings that would pass the bound start the findings again, but
  keep the data.

Measured on PROD with Antwerp to Milan for five trains, then Oslo to Bergen for two, the planner
process (one worker) peaked at 340 MB and ended at 290 MB. Without the bounds it reached 614 MB.
With `RR_WORKERS=4`, plan on about 1.4 GB for the planner.

Because the cache belongs to each worker, a journey is fast only on a worker that has already
reported it. Without a warm-up, the first long journey on each worker after a restart or a
rebuild costs what it did without the cache (Antwerp to Milan: about 4 s of server time on
staging, #371). The warm-up below takes that cost before users do.

## Build guard

A RINF reload can lose a country, a graph's micro topology or the links between infrastructure
managers. The build guard (#431, `network/guard.py`) keeps such a build from replacing a good
network. Before a build writes anything to `routing` or moves its graph into `net-{env}`, it
compares what it made with the last accepted build and rejects it when:

| Check | Rejected when | Setting (default) |
|---|---|---|
| Edges | more than 5 % fewer edges | `RR_BUILD_MAX_DROP_PCT` (5) |
| Links between infrastructure managers | more than 5 % fewer links | `RR_BUILD_MAX_DROP_PCT` (5) |
| RINF graphs | a graph that published operational points is gone | — |
| Micro topology | a graph's micro topology no longer passes the quality gate | — |
| Sample | the share of the sample pairs the network connects falls by more than 2 points | `RR_BUILD_MAX_SHARE_DROP` (2) |

The sample is `data/build-sample.json` (`RR_BUILD_SAMPLE_PATH`): 52 pairs of operational points
by UOPID, among them Oslo S to Bergen and Antwerpen-Noord to Milano, one pair in each country and
pairs across borders. A pair counts when the new edges join its two points, whatever the
direction, date or train, so the check is cheap and needs no routing. The PROD network of
2026-12-05 connects all 52. With 52 pairs, one lost pair (1.9 points) passes and two fail. A
changed sample file starts a new baseline: the sample is only compared with a build that used
the same pairs.

The first build of an environment has nothing to compare with and is accepted. A report from
before the guard is compared on its edges, links and micro graphs.

**A rejected build** changes nothing in use: the network, its links and tracks, the Reporter
cache and the warm-up stay as they were, and routes keep working on the last accepted network.
Its report goes to the graph `urn:rr:network-rejected:{env}` in `routing`, with the reasons.
The planner logs them at `ERROR`, sets `rr_network_build_rejected{env}` to 1, and shows them
in `GET /readyz` under `networks[].last_rejected` (`latest: true` while no later build was
accepted). `/readyz` stays ready, but `?fresh=true` reports `up_to_date: false`, because the
network is older than the data. The watcher does not try the same data version again. A new
RINF version, or a new SCHEMA_VERSION, builds again.

**When the alert fires**, read the reasons in `/readyz` or the log, then check the RINF data
(the Atlas worker's last sync, the graph in question on the ERA endpoint). If the data is wrong,
wait for the next RINF version: nothing else needs doing. If the change is real (a graph
removed on purpose, a code change that drops many edges), accept the build anyway:

```sh
# staging or production: one forced rebuild, then back to normal
docker compose run --rm -e RR_BUILD_FORCE=1 planner python -m rinf_routing.network build --env prod
```

or set `RR_BUILD_FORCE=1` on the planner and restart it, and remove it again once the build is
accepted. A forced build is logged at `WARNING` and its report has `"forced": true`.

## Warm-up

Each uvicorn worker plans the journeys in `data/warmup.json` (`RR_WARMUP_PATH`) before it takes
requests (#394). That reads the network's pages into TripleTrail's memory and fills the worker's
Reporter cache, so the first user after a restart gets steady-state times. The file lists
`{env, origin, destination, train}`; the places are names, found with the planner's own place
search (an exact label first). Keep it to the journeys users run most: today Oslo S to Bergen
(electric) and Antwerp-Noord to Milano Smistamento (multi-system freight).

- **Before readiness.** uvicorn hands a worker connections only once its startup has finished,
  and the warm-up runs inside the startup. A cold worker therefore stays out of rotation, and the
  container's health check (`/healthz`) only passes once a worker is warm. The image allows
  180 s for that (`HEALTHCHECK --start-period`).
- **Bounded.** The warm-up stops after `RR_WARMUP_TIMEOUT_S` (default 120 s, 0 turns it off) and
  never stops the planner from starting: a journey that fails is logged (`"warmup"` in the JSON
  log) and the next one runs. Environments whose network is not built yet are skipped, so a new
  stack starts at once and builds its network as before.
- **After a rebuild.** Every `RR_NETWORK_WATCH_S`, each worker reads the build time of each
  network and warms up again when one changed. The worker keeps answering meanwhile, so requests
  in the first seconds after a rebuild can still be slow.

Staging restarts the planner after the scenarios' network wait and reports how long it took to
be ready and the time of the first journeys on new connections, `RR_WORKERS + 2` per warm-up
journey, measured inside the planner container (step "First requests after a restart"). It fails
when one takes longer than `RR_FIRST_REQUEST_BUDGET_S` (repository variable, default 10 s).
To time the first requests on another server:

```sh
docker compose exec planner python -m rinf_routing.warmup --repeat 6 --budget 10
```

A timed test of steady state no longer needs untimed requests per worker first, but the
acceptance scenarios keep theirs: they also run against stacks started without a warm-up file.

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

### Results on staging (cpx42, 2026-12-05)

Run 47533847933 on a Hetzner cpx42: 8 shared vCPU (AMD EPYC Genoa), 16 GB, PROD loaded. The
planner runs its two workers, TripleTrail holds 5.4 GiB. Steal time was 0 when sampled.

One user, warm, by stage (median of 5, ms). Wall time is measured on the GitHub runner, so it
includes the SSH tunnel and the transfer of the answer. Total is the planner's own time.

| Journey | Wall | Snap | Route | Report | Total | Local total |
|---|--:|--:|--:|--:|--:|--:|
| Oslo to Bergen, electric | 852 | 30 | 139 | 257 | 480 | 400 to 900 |
| Antwerp to Milan | 4,376 | 15 | 80 | 3,099 | 3,497 | 2,690 |

- Oslo to Bergen costs on staging what it costs locally. A cold TripleTrail adds 1.6 s to the
  route stage of the first request (route 1,753 ms, wall 3.3 s).
- Antwerp to Milan spends 89 % of its time in the Reporter, which is Python on one core. That
  stage runs about 30 % slower than on a laptop, because the vCPU is shared. The route itself
  (80 ms over 5 tiers) is not the problem.
- The tunnel and the answer add 0.4 s to Oslo to Bergen and 0.9 s to Antwerp to Milan.

Under load (p95 in ms, no failures up to 10 users):

| Users | Requests/s | Oslo to Bergen electric | Antwerp to Milan | Compare 3 | Network levels | Failed |
|--:|--:|--:|--:|--:|--:|--:|
| 1 | 0.3 | 1,373 | 4,600 | 3,200 | 1,100 | 0 |
| 5 | 1.5 | 1,400 | 6,600 | 5,600 | 1,300 | 0 |
| 10 | 2.6 | 7,600 | 14,000 | 9,800 | 2,900 | 0 |
| 25 | 3.2 | 18,000 | 20,000 | 19,000 | 11,000 | 44 (503) |

The planner is the bottleneck. From 5 users on it sits at 200 % CPU, which is its two workers
each on one core. TripleTrail stays below one core and 5.4 GiB the whole time, so six of the
eight vCPU are idle. At 25 users heavy requests wait more than `RR_HEAVY_WAIT_S` for a slot and
get 503. Throughput stops at about 3 requests a second.

### What follows from it

- **Heavy requests: `RR_MAX_HEAVY_REQUESTS=2`** per worker, now the default. A worker has one core, so four
  heavy requests at once only share it and all finish late. With two, the others wait their turn
  and the ones that run finish in their single-user time.
- **Rate limit: `RR_RATE_LIMIT_PER_MIN=30`, burst 20,** for a public demo. `docker-compose.yml` sets it; staging turns it off, because all its requests come from one runner. A simulated user here
  sends about 30 requests a minute, which is more than a person clicking. Each worker keeps its
  own buckets, so a client can get up to `RR_WORKERS` times that.
- **Planner workers.** Two workers use two of eight vCPU. A third and fourth worker would add
  about 0.5 GiB each and should double the capacity at 10 users, since TripleTrail has room. `RR_WORKERS`
  sets the count (default 2); staging runs 4 (#366).
- **Code.** Long journeys are slow because of the Reporter. Antwerp to Milan evaluates every rule
  for each of 1,848 tracks: about 1.1 s goes to the parse and 0.8 s to the evaluation (#285).
  #365 keeps each track's data, and its findings per train, until the network is rebuilt:
  a repeated Antwerp to Milan then reports in 0.2 s locally.

Budget per server class, for one user with a warm TripleTrail, measured from outside the server:

| Server | Single-train journey (Oslo to Bergen) | Long journey (Antwerp to Milan) | Users before Oslo to Bergen's p95 passes 5 s |
|---|--:|--:|--:|
| cpx42, 8 shared vCPU (staging) | 2 s | 5 s | between 5 and 10 |
| Dedicated vCPU (CCX line) or a laptop | 1 s | 3.5 s | not measured |

The first request after a restart is in the budget once the warm-up has run (see Warm-up); the
acceptance scenarios still send an untimed warm-up first.

## Public instance (#393)

What faces the internet is the web container's nginx on `RR_PORT`. Everything else listens on
127.0.0.1 (TripleTrail on `RR_TRIPLETRAIL_PORT`, the planner on `RR_PLANNER_PORT`) or not at all
(the worker), so reach those from the host only, or through an SSH tunnel. nginx passes `/api/`
to the planner and TripleTrail's read-only map API (`/tt/{prod,uat}/{tiles,ogc,describe}` and
its UI files); every other `/tt/` path is 404.

**Headers.** Every answer of the app carries a Content-Security-Policy, `X-Content-Type-Options`,
`Referrer-Policy`, `Permissions-Policy` and `X-Robots-Tag` (`web/security-headers.conf`). The
policy allows this origin, the OpenStreetMap and OpenRailwayMap raster tiles, MapLibre's blob
worker and the one inline script of `index.html` by its hash; `frame-ancestors 'none'` keeps the
app out of other sites' frames. If that script changes, update its hash in the policy
(`planner/tests/test_web_security.py` fails until then). TripleTrail's describe pages get the same
headers without the policy, plus `X-Frame-Options: DENY` (`web/security-headers-tt.conf`).
`Strict-Transport-Security` (one year) is sent only over TLS: when nginx itself serves HTTPS, or
when a TLS proxy in front sets `X-Forwarded-Proto: https`. The nginx version is not shown.

**nginx limits.** Bodies over 1 MiB get 413 before they reach the planner. Per client address,
`/api/` takes `RR_NGINX_API_RATE` requests a second (default 5, burst 20) and the map API
`RR_NGINX_TILE_RATE` (default 50, burst 200, since a map pan asks for dozens of tiles); more get
429. This comes on top of the planner's own limit per worker (above). The fixture and staging
stacks raise both rates, since all their tests come from one address. Behind another proxy, set
nginx's `real_ip` module first, or every visitor shares that proxy's address.

**Checking a running stack.** `deploy/check-hardening.sh [URL] [--no-rate-limit]` checks the
headers, the refused paths and methods, the public `timeout` argument, the body limit and (unless
told not to) the API rate limit. The acceptance and staging workflows run it.

**Health and restarts.** Every service restarts unless stopped. TripleTrail's health check is
`tripletrail health` (`/$/ready`), the planner's `/healthz`, the web container's a request for
`/`, and the worker's whether it reaches TripleTrail. The planner and the worker start once
TripleTrail is healthy. `docker compose ps` shows the health of each.

## Build window

On the demo host the planner shares one TripleTrail with RINF Atlas (#361). A PROD network
build runs heavy queries for about ten minutes. Two settings keep it out of Atlas's way (#436,
`network/pacing.py`). Both are off by default, so staging and the acceptance stack build at
once and at full speed:

| Setting | Default | What |
|---|---|---|
| `RR_BUILD_WINDOW` | empty (always) | `HH:MM-HH:MM`, may wrap midnight, e.g. `02:00-06:00`. A rebuild for new RINF data waits until the window opens. An environment with no network yet builds at once. A malformed value stops the planner at start. |
| `RR_BUILD_TZ` | `UTC` | The window's time zone, e.g. `Europe/Brussels`. |
| `RR_BUILD_PAUSE_S` | `0` (off) | A pause after each build stage. With it, the build also sends TripleTrail a tiny probe query after each pause, and waits longer while the probe is slow. |
| `RR_BUILD_SLOW_MS` | `500` | A probe slower than this counts as slow. |
| `RR_BUILD_BACKOFF_MAX_S` | `300` | The most the build waits on a slow TripleTrail per stage, before it goes on anyway. |

**Caches are per dataset.** TripleTrail 0.3.4 keeps one engine per `--dataset`, each with its
own store, network cache, result cache and spatial index. A write invalidates only the engine of
the dataset written: the server's Graph Store and update handlers resolve the dataset's engine
first (`tripletrail-server/src/lib.rs`, `Engine::invalidate` in `tripletrail/src/lib.rs`). A
build writes only `net-{env}` and `routing`, so it never drops Atlas's caches on `prod`, `uat`
or `atlas`. What it shares with Atlas is CPU, memory and disk, and those are what the window
and the pauses bound. Nothing to file upstream.

**Measured** (#436, 2026-12-05, locally on 4 vCPUs and 15 GB, TripleTrail 0.3.4 with PROD,
UAT and Atlas's datasets). An Atlas-style client asked for one random map tile of `prod` at a time
(zoom 9 to 12 over Europe, every 0.5 s) while the planner built `net-prod`:

| | Tiles | p50 | p95 | Max | Build |
|---|---|---|---|---|---|
| Idle | 239 | 2.3 ms | 4.5 ms | 21 ms | — |
| During a build, no pacing | 1,209 | 2.4 ms | 6.8 ms | 21 ms | 608 s |
| During a build, `RR_BUILD_PAUSE_S=10` | 1,228 | 2.3 ms | 6.8 ms | 51 ms | 617 s |

So tiles stay within 1.5× their idle p95 even without pacing: TripleTrail serves them from its
own threads and caches, and the build is mostly the planner's work (streaming rule data). On
this host neither setting is needed. On a smaller host, or when Atlas reports slow maps during a
rebuild, set the window first (ERA publishes weekly, so a night's wait costs nothing), then a
pause. Measure again on the demo host before it goes public (deploy/demo/README.md).

## Backup and restore

The data lives in two volumes: `tripletrail` (every dataset: the ERA graphs, the routing
networks, the app's own state in `routing`) and `worker` (the worker's download cache). All of it
can be rebuilt: the worker reloads the ERA graphs (hours for PROD and UAT), and the planner then
rebuilds each network (10 to 15 minutes for PROD). A backup saves that time and keeps the network
versions in `routing`; the worker volume needs none.

Back up with TripleTrail stopped, so the store's files are consistent:

```sh
docker compose stop planner worker tripletrail
docker run --rm -v rinf-routing_tripletrail:/data:ro -v "$PWD":/backup alpine \
  tar czf /backup/tripletrail-$(date +%F).tgz -C /data .
docker compose start tripletrail worker planner
```

Restore into a stopped stack (this replaces the volume's contents):

```sh
docker compose stop planner worker tripletrail
docker run --rm -v rinf-routing_tripletrail:/data -v "$PWD":/backup alpine \
  sh -c 'rm -rf /data/* && tar xzf /backup/tripletrail-2026-12-05.tgz -C /data'
docker compose up -d
```

The volume name is `<project>_tripletrail`; the project is `rinf-routing` unless `COMPOSE_PROJECT_NAME`
says otherwise (`docker volume ls`). A store from an older TripleTrail can be brought up to the
running version with `tripletrail store`, and the planner rebuilds a network whose
`SCHEMA_VERSION` is older than its own after it starts.

## CI runners

A private repository has only a few thousand GitHub-hosted runner minutes a month, and this
repository's workflows use about 2,600 a day. So CI can run on a self-hosted runner, the NUC that
also runs RINF Atlas's jobs (#422). Three repository variables (Settings → Secrets and variables
→ Actions → Variables) choose the runner. Each holds a JSON string or list of labels. When a
variable is unset, its jobs run on `ubuntu-latest`.

| Variable | Jobs | NUC value |
| --- | --- | --- |
| `RR_RUNNER` | CI (planner, rules, web with Playwright, compose build, commit messages), Acceptance (scenario files, fixture stack), Publish images | `["self-hosted","linux","nuc"]` |
| `RR_RUNNER_STAGING` | Staging and its sweep: they rent a Hetzner server and mostly wait for it, up to almost 6 hours | `["self-hosted","linux","staging"]` (a second runner instance, below) or unset |
| `RR_RUNNER_LIGHT` | Board, Issue type, PR issue link, Project, Release notes: seconds each | unset (hosted; GitHub bills each at least a minute, roughly 50 a day) |

**Falling back.** Delete `RR_RUNNER` (or one of the others) and the next run is on GitHub's
runners again. Nothing else changes.

**Registering the runner.** On the NUC, as a user in the `docker` group, follow Settings →
Actions → Runners → New self-hosted runner (Linux x64). Give it the labels `nuc` and run
`./svc.sh install && ./svc.sh start` so that it survives a reboot. Register it for this
repository, or for the organisation if RINF Atlas shares the same runner. One runner instance
runs one job at a time. That is what keeps RINF Routing's and RINF Atlas's heavy jobs from
running together, because concurrency groups only work within one repository. If Staging should
run on the NUC as well, register a second instance with the label `staging`. That instance only
waits and runs SSH, so it doesn't load the NUC, and a long staging run then doesn't block CI.

**What the NUC needs.** Ubuntu 24.04 (or another glibc Linux on x64). The jobs install what they
need with actions/setup-python and actions/setup-node, into the runner's tool cache. The NUC
itself needs:
- Docker Engine with the compose plugin (v2.24 or later, for `!override` and `!reset`), and the
  runner user in the `docker` group.
- git, curl, tar, jq, ssh, and python3-venv.
- Chromium's system libraries for Playwright, installed once with
  `sudo npx playwright install-deps chromium`. The jobs pass `--with-deps` only on GitHub's
  runners, because it needs sudo.
- Free ports 17879, 18000 and 18090, used by the acceptance stack on 127.0.0.1, and 18090 and
  18091, used by Staging's SSH tunnels.
- About 40 GB of free disk for images, build cache and the tool cache.

**State left behind.** The runner keeps its disk between jobs, so every job cleans up after
itself:
- The acceptance stack runs under its own compose project and image names per run. It is
  removed afterwards with its volumes, also after a failure.
- The compose build job removes its images and prunes build cache unused for three days. That
  prune is daemon-wide, so it also drops RINF Atlas's cache older than three days.
- Python packages go into a venv in the job's temporary folder, not into the tool cache's Python.
- Staging's hcloud CLI, SSH key and known hosts live in the job's temporary folder. The runner
  ends the SSH tunnels with the job.

**One heavy job at a time.** On the self-hosted runner, the fixture stack (`self-hosted-compose`),
the Playwright job (`self-hosted-browser`) and the image builds (`self-hosted-docker`) each have
a job-level concurrency group with `queue: max`. So waiting jobs queue up instead of the newest
one replacing them. On GitHub's runners, each job gets a group of its own, so nothing waits.

**Security.** Once the repository is private, only its members can start workflows. Pull
requests from forks of a private repository don't run unless that is turned on, so a self-hosted
runner is acceptable. No workflow uses `pull_request_target`; keep it that way. The runner sees
the repository's secrets (`HCLOUD_TOKEN`, `PROJECT_TOKEN`) while it runs a job that uses them.

### Runner minutes (#446)

Measured over 24 hours on 2026-12-04/05, from the Actions API (billed minutes: each job is
rounded up to a whole minute):

| Job | Runs | Minutes per run | Billed minutes |
|---|---:|---:|---:|
| CI: Web (typecheck, build, e2e, perf) | 204 | 8.4 | 1,821 |
| Staging (mostly started by hand) | 14 | 26.2 | 374 |
| PR links an issue | 263 | 0.1 | 263 |
| Acceptance: scenario files | 210 | 0.3 | 220 |
| CI: compose file and images build | 204 | 0.5 | 220 |
| CI: rules and vocabulary parse | 204 | 0.2 | 211 |
| CI: planner | 204 | 0.6 | 206 |
| Acceptance: fixture scenarios | 209 | 0.7 | 193 |
| CI: commit messages | 147 | 0.2 | 157 |
| Board, project and issue type helpers | | | about 170 |
| **All** | | | **3,866** |

The Web job's e2e suite (desktop and phone, 426 tests) took 638 s of a run. What changed:

- **Only what a change can affect runs.** `scripts/ci-changes.sh` sorts the changed files into
  `web`, `planner` and `stack`, and the CI jobs and the fixture scenarios run only for their
  part. A job skipped this way reports success, so a required check never waits; if the
  detection fails, or the workflow or the script changed, everything runs. Of the pull request
  runs measured, about half didn't touch `web/`, and about a quarter didn't touch the stack.
- **Fewer small jobs.** Each job bills at least a minute: the commit check and the path
  detection are one job, the rules parse is a step of the planner job, and the scenario file
  checks are steps of the fixture job.
- **A newer push cancels a pull request's older run** (CI, acceptance, PR links an issue).
  Runs on main always finish.
- **Caches:** pip (planner, acceptance), npm, and Playwright's browser per version. Docker
  layers: the self-hosted runner keeps its own build cache; on GitHub's runners the image
  builds take under half a minute, so they don't use a cache.
- **Not done: e2e on every core.** Four Playwright workers instead of two took the suite from
  8.6 to 6.7 min on a local 4 vCPU machine, but on GitHub's runner only from 13.1 to 11.9 min,
  and one a11y test that relies on a 3 s request ("a long request and a planner problem")
  failed under the load. Left at Playwright's default.
- **A smaller e2e suite on pull requests (#462).** A pull request runs the desktop project
  without `a11y.spec.ts`: 174 of the 428 tests, 3.4 min instead of about 8.5 on a local 4 vCPU
  machine, so about 5 instead of 13 min on GitHub's runner. Pushes to main, the nightly CI run
  (02:23 UTC) and a manual run run everything: desktop, phone (360 × 740) and the axe and
  reflow checks, so a phone or a11y failure shows on main within the day. Locally,
  `npm run test:e2e:pr` runs the pull request set and `npm run test:e2e` all of it. A web change
  that touches the layout or a new control is worth one full local run before review.
- **Staging nightly only when main changed** since the last green run on main. A manual run
  always goes ahead.

Expected per day at the same pace: Web about 100 runs × 9 min (900), the light jobs about 210 + 150 +
160 (changes, planner, compose), acceptance about 210, PR links an issue under 263: about 1,900 of the 3,290 that
pull requests and pushes to main used, about 40 % less. The rest of the target needs a shorter e2e suite (the
Web job is still half of what is left); see #446. Staging runs started by hand are not
counted: they follow QA's gates, not pull requests. Measure again with the Actions API a day
after this merges (runs, jobs, `completed_at - started_at` rounded up per job).

## TripleTrail upgrades

The planner works around four TripleTrail 0.3.4 issues that are fixed upstream but not
released yet (tracker #36). Two of them change the queries the planner sends, each behind a
setting that keeps today's behaviour (`planner/rinf_routing/tt_compat.py`, #433):

| Setting | Default | Issue | With the setting on |
|---|---|---|---|
| `RR_TT_SPLIT_VALUES_UNION` | 1 | tripletrail#987 | The Reporter reads each rule chain in its own query (one with every chain took 1.7 s on PROD, one per chain 5 ms). |
| `RR_TT_SPLIT_GRAPH_UNION` | 1 | tripletrail#970 | An operational point's elements come from one GRAPH block per branch, with VALUES (the plain shape ran over 10 min on PROD). |

The other two need no setting. tripletrail#949 (vehicle filter skipped with named graphs) does
not reach the planner, which routes on `net-{env}`'s default graph by design (ADR 0013).
tripletrail#932 (text search in tiles, features and facets) concerns the map API, which the
planner never sends a text search to.

The **TripleTrail edge** workflow (`.github/workflows/tripletrail-edge.yml`, Mondays and by hand
with a branch or tag) builds TripleTrail from source and runs the planner's TripleTrail tests
with each setting off in turn. Its summary lists which runs pass. It never blocks a PR, and it
checks results, not speed.

**To upgrade TripleTrail:**

1. Bump the image tag in `docker-compose.yml` (staging, acceptance and the demo all use it, or
   Atlas's, for the demo) and read the release notes for changed flags.
2. For each fix the release ships, set its setting to `0` in `docker-compose.yml`'s planner
   environment. The last TripleTrail edge run should show that setting's run passing.
3. Run staging (the Staging workflow): the M1 to M4 gate, and the timings of
   `docs/qa` RINF-01 and RINF-02, against the last green run. A slow query shows there, not in
   the edge job.
4. When it holds, remove the workaround's code and its setting, and file the swap in #36.

## Dependency scanning

`.github/workflows/security.yml` (#432) runs [Trivy](https://trivy.dev) on:

- **the lock files**: `planner/uv.lock` and `web/package-lock.json` without dev dependencies
  (the bundle nginx serves);
- **the images**: the planner and web images built from the PR, which hold what really runs (the
  planner image installs from `pyproject.toml`, so its Python packages may be newer than
  `uv.lock`; the web image holds nginx and Alpine).

It runs on PRs that change `pyproject.toml`, `uv.lock`, `package.json`, `package-lock.json`, a
Dockerfile, the allowlist or the workflow, every Monday at 05:17 UTC on main, and by hand. A
**HIGH or CRITICAL finding with a fixed version fails the job**. Every finding, of any severity,
is listed in the job summary. The images job also keeps CycloneDX SBOMs of the images it built
as the artifact `sbom` (30 days).

Both images upgrade their base image's OS packages when built (`apt-get upgrade`,
`apk upgrade`), and the planner image drops pip after installing, since the libraries pip
vendors (urllib3, msgpack) are flagged on their own and pip is not needed at run time.

**A finding that can't be fixed yet** (the fix breaks something, or the vulnerable code is not
reachable) goes in `.trivyignore.yaml` with its id, the package, a statement with the reason and
issue number, and `expired_at`, the review date, at most three months ahead. After that date
the finding fails the job again, and someone decides again.

**Releases.** A `v*` tag waits for its published images (`publish.yml`, #417) and its release,
then attaches `rinf-routing-planner-X.Y.Z.cdx.json` and `rinf-routing-web-X.Y.Z.cdx.json` to the
release. For a release tagged before this workflow (v0.4.0), run "Security" by hand with input
`tag`.

**Dependabot** (`.github/dependabot.yml`) proposes updates every Monday, grouped per ecosystem
(pip, npm, Docker base images, GitHub Actions; minor and patch together, majors one by one), and
security updates as soon as GitHub knows them.

Trivy runs through `aquasecurity/trivy-action` pinned to a commit, not a tag: in March 2026
that action's tags 0.0.1 to 0.34.2 were hijacked (CVE-2026-33634). Dependabot keeps the pin up to
date.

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
| The app is framed, or a script injected into it runs | Content-Security-Policy with `frame-ancestors 'none'`, only this origin's scripts plus the hashed inline one, and `X-Content-Type-Options: nosniff` (#393). |
| One address floods the API or the map API | nginx's rate limits per address (`RR_NGINX_API_RATE`, `RR_NGINX_TILE_RATE`), before the planner's own (#393). |
| An uploaded ERATV file is trusted | Uploads are marked `source: upload` and never answer a lookup (eratv.py). |
| Memory grows with what clients send | The Reporter's label cache is capped (50,000 concepts). |
| A dependency or base image has a known vulnerability | The Security workflow scans the lock files and both images on every PR that changes them and weekly on main; a HIGH or CRITICAL finding with a fix fails it. Dependabot proposes updates weekly. Each release carries a CycloneDX SBOM per image (see Dependency scanning, #432). |

**Known risk, until tripletrail#942.** Each distinct train writes a small profile node into
`net-{env}` (`engine/stopgap/profiles.py`), and the write drops TripleTrail's cached filters for
that dataset. A client that varies its train values on every request therefore adds triples and
slows routing until the next network build clears them. On a public instance the rate limit
bounds this. tripletrail#942 (vehicle values in the query) removes the write.
