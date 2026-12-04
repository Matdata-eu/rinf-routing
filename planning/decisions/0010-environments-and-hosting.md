# 0010. CI on samples, a Hetzner staging server with full PROD data

**Status:** Accepted (2026-12-04, Mathias). Setup in `deploy/staging/`.

## Context
The phase 0 spikes and QA's nightly acceptance need full PROD data (about 41 M triples, about
6 GB in TripleTrail) and a running stack. GitHub-hosted runners can build and test on samples
but cannot hold a full sync each night. RINF Atlas's demo runs on a home server. Mathias offered
a Hetzner server.

## Decision
- **CI (every PR):** GitHub-hosted runners. Unit tests, contract check, web build, compose build,
  and QA's fixture scenarios on a small synthetic network plus the Luxembourg (0082) sample.
- **Staging (Hetzner):** one dedicated or large cloud server (16 GB RAM or more, 100 GB disk)
  running this compose file with PROD and UAT synced by the worker, behind Caddy (HTTPS, basic
  auth), redeployed by a systemd timer within 15 minutes of each merge to `main` (pull-based, so
  GitHub holds no server credentials). Phase 0 spikes measure on it; QA's nightly run targets it.
- **Public demo:** later (phase 5), next to RINF Atlas, sharing one TripleTrail (ADR 0002).
- Secrets (TripleTrail token, deploy key) live in GitHub environment secrets, never in the repo.

## Consequences
Until staging exists, spikes run on samples and their numbers are provisional.

## Alternatives
Point at RINF Atlas's home-server TripleTrail: no setup, but shared load and no control over its
version. Self-hosted runner on the staging box: possible later for the e2e job.
