# Staging runs

Staging is not a permanent server. `.github/workflows/staging.yml` rents a Hetzner Cloud server
for one run, nightly and on request (Actions → Staging → Run workflow), as tripletrail-bench does
for benchmarks (ADR 0010):

1. Create a server (the first available of `cpx42`, `cx43`, `ccx23`, `cx42`; Ubuntu 24.04) with the persistent volume `rinf-routing-staging-data`
   attached. The workflow creates the volume on its first run.
2. `provision.sh`: install Docker, check out the commit under test, start TripleTrail, the
   worker, the planner and the web app with their data on the volume.
3. `wait-for-sync.sh`: wait until the worker's graphs for the tested environments (input `datasets`, default `prod`; the worker syncs PROD first, then UAT) stop changing. The first run
   syncs everything (hours; raise `sync_timeout`, max about 330 minutes per run, and run it
   again if needed: the volume keeps what was loaded). Later runs only load ERA's changes.
4. `wait-for-network.sh`: wait until the planner has built each tested environment's routing
   network with the deployed code from the synced data (`GET /readyz?fresh=true`). A deploy that
   bumps the build's SCHEMA_VERSION or a sync with ERA changes triggers a rebuild (10-15 min for
   PROD); scenarios run before that see the old network on a busy TripleTrail (#299).
5. Run QA's real-data scenarios through an SSH tunnel; results are the run's artifact.
   Then the web smoke tests (`web/e2e/staging/`, #410): Playwright drives the built web app on
   PROD as a visitor would (Oslo S to Bergen electric and diesel, detail and print, compare,
   Antwerp to Milan, the Network screen, a shared link, Open in Routebook when configured).
   They run also when the scenarios failed, log their times and the step's server time in the
   summary, and keep screenshots and traces of failures as the `staging-web-smoke` artifact.
   Input `web_smoke` (default on) turns them off for a run.
6. Delete the server and its one-time SSH key, also after a failure. A `sweep` job deletes any
   staging server older than 8 hours.

`keep_minutes` keeps the server up after the tests for a look by hand; the run log shows its
address, and the SSH key is only in the runner, so use the Hetzner console to reach it.

## Setup

One repository secret: `HCLOUD_TOKEN`, a Hetzner Cloud API token (read and write) of the project
the servers go in. Optional variables: `RR_STAGING_LOCATION` (default `fsn1`),
`RR_STAGING_SERVER_TYPES` (`cpx42 cx43 ccx23 cx42`, tried in order), `RR_STAGING_VOLUME_GB` (`200`).

Cost: the volume is billed all the time (about €10 a month for 200 GB); the server only while
a run lasts.
