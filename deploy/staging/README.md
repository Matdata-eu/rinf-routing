# Staging server

Full PROD and UAT data, deployed from `main`, for the phase 0 measurements and QA's nightly
real-data scenarios (ADR 0010). Not public: HTTPS with basic auth.

## Server

Hetzner Cloud, Ubuntu 24.04, at least 16 GB RAM, 4 vCPU and 160 GB disk (for example CPX41 or
CCX23), with a DNS A record for the host name pointing at it. Ports 80 and 443 open (Caddy gets
a Let's Encrypt certificate), 22 for administration only.

## Setup (once, as root)

```sh
curl -fsSL https://raw.githubusercontent.com/Matdata-eu/rinf-routing/main/deploy/staging/setup.sh \
  | bash -s -- routing-staging.example.eu
```

It installs Docker, clones the repository to `/opt/rinf-routing`, writes `.env` with a random
TripleTrail token and basic-auth password, prints the password once, and starts a systemd timer
that redeploys within 15 minutes of each merge to `main`. Put the printed
`https://qa:<password>@<host>` in the repository secret `RR_STAGING_URL`; QA's nightly
workflow then runs the real-data scenarios against it.

## Operations

| What | How |
|---|---|
| Deploy now | `rinf-routing-update /opt/rinf-routing --force` |
| Logs of deploys | `journalctl -u rinf-routing-update` |
| Logs of a service | `cd /opt/rinf-routing && docker compose -f docker-compose.yml -f deploy/staging/docker-compose.staging.yml logs -f planner` |
| Sync state | the worker's log; the first full sync takes hours |
| Disk | `docker system df`; TripleTrail holds about 6 GB per environment plus the `net-*` copies |
