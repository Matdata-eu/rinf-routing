# RINF Routing

[![CI](https://github.com/Matdata-eu/rinf-routing/actions/workflows/ci.yml/badge.svg)](https://github.com/Matdata-eu/rinf-routing/actions/workflows/ci.yml)

**How do I move this cargo or these passengers from A to B by rail?** RINF Routing finds routes
across the European rail network for a given vehicle or train, checks each route against the
infrastructure in ERA's Register of Infrastructure (RINF), and explains every finding in a
plain sentence. When the first answer is "no", it offers what would make it "yes": another
route, another locomotive, a traction change or a transloading point.

> **Status:** phase 0 (foundations). Nothing to run for users yet. Releases are in
> [planning/roadmap.md](planning/roadmap.md); work is tracked on the
> [RINF apps board](https://github.com/orgs/Matdata-eu/projects/4).

## What it will do

- **Journey first:** origin, destination and a train in; three to five ranked plans out, each
  with its route on the map and an outcome level.
- **Five outcome levels**, computed from classified rules, never set by hand:

  | Level | Meaning |
  |---|---|
  | A | Compatible with the infrastructure and its operational rules |
  | B | No incompatibility found, but data is missing (infrastructure or vehicle) |
  | C | Technically compatible, but not all operational rules are respected |
  | D | Not technically compatible; exceptional transport may be possible |
  | E | Not compatible |

- **Explanations:** "The track is not electrified and the vehicle expects 25 kV AC."
- **When nothing connects:** which rule cuts the network, and where.
- **Staged journeys:** traction change and transloading points (phase 3).
- **Driver analysis:** which of your drivers can take which part of a plan (phase 4).
- **Network view:** every section of line in the EU coloured for your train.
- Kept from RINF Atlas: ERATV vehicle lookup, import and export, shareable links, tour,
  What's new, dataset information.

It supports, and does not replace, the route compatibility check a railway undertaking is
responsible for under Article 23 of Directive (EU) 2016/797.

## Quick start

You need Docker, and Node.js 26 for the web app on its own.

```sh
cp .env.example .env          # set RR_TRIPLETRAIL_TOKEN
docker compose up -d --build  # TripleTrail, worker, planner and web app
```

It runs on its own: the worker is RINF Atlas's, pinned to a release (`RR_ATLAS_VERSION`), and
needs no Atlas database or other Atlas service. If the worker logs `database not ready (failed to
resolve host 'db')`, Docker is running an old Atlas 1.x image: `docker compose pull worker`.

Open http://localhost:8090. The bar at the top switches between RINF **PROD** and **UAT** data
and shows the data version of each (click it for the datasets and whether routing can use them); the choice is part of the link, so a shared link opens on
the same data.

To work on the web app alone: `cd web && npm ci && npm run dev`, then open the address Vite
prints. It sends `/api` to a planner on port 8000. `npm run test:e2e` runs the browser tests,
which need no planner. Set `VITE_DESCRIBE_URL` at build time to link findings to a RINF
Describe deployment, for example `https://describe.example/describe?uri={iri}&env={env}`;
without it, element links go to the RINF IRI itself.

## How it is built

[TripleTrail](https://github.com/Matdata-eu/tripletrail) holds the RINF data, runs every route
search and rule filter, and serves the map. A small Python planner orchestrates TripleTrail
queries into journey plans; a TypeScript and MapLibre web app shows them. Vehicles, trains and
drivers stay in your browser.

- [Architecture](docs/architecture.md) and [decision records](planning/decisions/README.md)
- [Planner API](docs/api.md), [shareable links](docs/urls.md)
- [Rules](rules/README.md)
- [Contributing](CONTRIBUTING.md) and the agent roles in [planning/agents/](planning/agents/)

## Related tools

| Tool | Job |
|---|---|
| [RINF Atlas](https://github.com/Matdata-eu/rinf-atlas) | Explore the whole network |
| [RINF Describe](https://github.com/Matdata-eu/rinf-describe) | Explain one element |
| [Routebook](https://github.com/Matdata-eu/rinf-routebook) | What a driver meets along a route |
| **RINF Routing** | Which route and which train |

## Licence

Proprietary: Copyright Matdata, all rights reserved ([LICENSE](LICENSE)). The public demo is for
evaluation only. Third-party software in the images keeps its own licence
(`THIRD_PARTY_LICENSES.txt` in each image).

RINF data © the infrastructure managers, published by the European Union Agency for
Railways.
