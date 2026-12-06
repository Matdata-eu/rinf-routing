# The public demo

RINF Routing's public demo is for evaluation only, not production use (#361, #420). It runs on
the demo host next to RINF Atlas and shares Atlas's TripleTrail and worker:

| | Who runs it |
|---|---|
| TripleTrail, with ERA's `prod` and `uat` | RINF Atlas's compose project (`rinf-atlas-2`), plus `atlas-tripletrail.override.yml` from here |
| The worker that fills `prod` and `uat` from ERA | RINF Atlas, unchanged |
| `net-prod` and `routing`, the routing network and the app's state | RINF Routing's planner writes them into Atlas's TripleTrail |
| planner and web | `docker-compose.yml` here, from published images (docs/operations.md, Releases) |
| TLS and the public host name | the host's existing reverse proxy |

The demo host is any Docker host that runs RINF Atlas's compose project: Mathias's home server
today, maybe a rented server later. Nothing here names it. Ports, Atlas's network and token, and
the sister apps' links are settings in `.env`; the public host name lives only in the reverse
proxy.

## Once

1. **Images.** The repository is private, so its images are too. On the demo host, log in once with a
   token that can only read packages (a classic token with `read:packages`, or a fine-grained one
   with Packages: read):
   `echo <token> | docker login ghcr.io -u <github user> --password-stdin`.
2. **Atlas's TripleTrail.** Copy `atlas-tripletrail.override.yml` into RINF Atlas's folder as
   `docker-compose.override.yml`, and `../tripletrail-limits.json` next to it. Then run
   `docker compose up -d tripletrail` there. This adds the datasets `net-prod` and `routing` and
   the timeout limits (#340), and leaves Atlas's datasets as they are. TripleTrail restarts, so
   Atlas's map is down for the minute it takes to open PROD.
3. **Settings.** Run `cp .env.example .env`, then set `RR_VERSION` and `ATLAS_TRIPLETRAIL_TOKEN`
   (Atlas's value). The limits default to what #361 proposes: 2 handovers, 2 trains in a
   comparison, no driver analysis and no downloads. Each is one setting.
4. **Start.** Run `docker compose pull && docker compose up -d --wait` in this folder. The planner
   then builds `net-prod` from Atlas's `prod`. `GET http://127.0.0.1:8010/readyz?fresh=true`
   says `up_to_date` when it is done (about 10 min on staging's 8 vCPUs, longer on the demo host). Until
   then, journeys answer 503.
5. **Reverse proxy.** Pass the demo's host name to `http://127.0.0.1:8091`. For nginx:

   ```nginx
   location / {
       proxy_pass http://127.0.0.1:8091;
       proxy_set_header Host $host;
       proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
       proxy_set_header X-Forwarded-Proto https;
       proxy_read_timeout 130s;
       client_max_body_size 16m;
   }
   ```

   The web container's nginx takes the visitor's address from `X-Forwarded-For` only when the
   request comes from Docker's private range (`RR_NGINX_TRUSTED_PROXY`). Its rate limits then
   count visitors, not the proxy. It sends HSTS once `X-Forwarded-Proto` says `https`.
6. **Check.** `../check-hardening.sh https://<demo host>` checks the headers, the refused paths
   and the public `timeout` argument, the body limit and the rate limit.

## Updating and rolling back

Set `RR_VERSION` in `.env` and run `docker compose pull && docker compose up -d --wait` again,
as in docs/operations.md, Releases. A release that raises `SCHEMA_VERSION` rebuilds `net-prod`
after the update. Atlas keeps working during the rebuild.

## Sharing one TripleTrail with Atlas

- **Datasets.** RINF Routing adds only `net-prod` and `routing`. Neither name is one of Atlas's
  (`prod`, `uat`, `atlas`). The planner also reads `atlas`, for ERATV lookups through Atlas's
  worker queue, and it reads `prod`.
- **Caches.** Each dataset has its own store, its own routing networks (`<dataset>.networks` in
  the volume) and its own result and filter caches. A write invalidates only its own dataset's:
  a network rebuild (a write to `net-prod`) leaves Atlas's `prod` caches warm, and the worker's
  graph loads into `prod` don't drop the planner's vehicle filters on `net-prod`. Checked in
  TripleTrail 0.3.4: `open()` makes one engine per dataset in `tripletrail-server/src/main.rs`,
  `Engine::invalidate` drops only that engine's caches, and `NetworkCache` belongs to the engine.
  Each engine's network cache has its own 2 GiB budget, so two apps' networks can take up to
  twice that.
- **Rebuilds.** The planner rebuilds `net-prod` when the worker has synced new ERA data, or when
  a release changes the build. The build is several SPARQL steps of up to a few minutes each on
  TripleTrail. Atlas's requests run beside it and get slower; nothing queues behind it. On
  staging (8 vCPUs, 16 GB) a PROD build took 9 to 10 minutes. TripleTrail peaked at 9.7 GB and
  the planner at 3.5 GB.
- **Measure on the demo host before going public:** free memory with both apps idle and during a
  rebuild (`docker stats`), disk (`docker system df -v`, the TripleTrail volume grows by about
  the size of `prod` for `net-prod`), the rebuild time (`build_seconds` in `/readyz`), and Atlas's
  map response times during a rebuild. If a rebuild starves Atlas, set `RR_NETWORK_WATCH_S=0` and
  rebuild at night by hand with
  `docker compose exec planner python -m rinf_routing.network build --env prod`.

## Monitoring

On the demo host itself, never public:
- `curl -fsS http://127.0.0.1:8010/readyz?fresh=true` returns 200 when the planner and
  TripleTrail answer and `net-prod` is built. Run it every few minutes from cron or the host's
  monitoring, and alert after three failures in a row.
- `http://127.0.0.1:8010/metrics` is the Prometheus endpoint. The alerts in docs/operations.md,
  Alerts to set, apply as written, with one exception: on the demo host, a rebuild that takes longer
  than 30 min means the demo host is short of memory or CPU, not that ERA published much.
- `docker compose ps` shows each container's health check.
