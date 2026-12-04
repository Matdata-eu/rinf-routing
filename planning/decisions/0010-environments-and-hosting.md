# 0010. CI on samples, a Hetzner staging server with full PROD data

**Status:** Accepted (2026-12-04, Mathias). Mathias chose servers on request over a permanent one. Setup in `deploy/staging/`.

## Context
The phase 0 spikes and QA's nightly acceptance need full PROD data (about 41 M triples, about
6 GB in TripleTrail) and a running stack. GitHub-hosted runners can build and test on samples
but cannot hold a full sync each night. RINF Atlas's demo runs on a home server. Mathias offered
a Hetzner server.

## Decision
- **CI (every PR):** GitHub-hosted runners. Unit tests, contract check, web build, compose build,
  and QA's fixture scenarios on a small synthetic network plus the Luxembourg (0082) sample.
- **Staging (Hetzner, on request):** no permanent server. `.github/workflows/staging.yml` rents a
  Hetzner Cloud server for each run (nightly and by hand), starts this compose file from the
  commit under test with PROD and UAT data on a persistent Hetzner volume, waits for the sync,
  runs QA's real-data scenarios through an SSH tunnel, and deletes the server. The same pattern
  as tripletrail-bench's benchmark servers. Phase 0 measurements use the same workflow with
  `keep_minutes`. Details in `deploy/staging/README.md`.
- **Public demo:** later (phase 5), next to RINF Atlas, sharing one TripleTrail (ADR 0002).
- One secret, `HCLOUD_TOKEN`. TripleTrail tokens and SSH keys are generated per run and never
  leave it.

## Consequences
Until staging exists, spikes run on samples and their numbers are provisional.

## Alternatives
Point at RINF Atlas's home-server TripleTrail: no setup, but shared load and no control over its
version. Self-hosted runner on the staging box: possible later for the e2e job.
