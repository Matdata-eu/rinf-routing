# Architecture decision records

One file per decision: `NNNN-<slug>.md` with **Status**, **Context**, **Decision**,
**Consequences** and **Alternatives**. Status is *Proposed* (waits for Mathias), *Accepted*,
or *Superseded by NNNN*. A decision that changes user-facing behaviour, the licence, hosting
or cost is *Proposed* until Mathias agrees. Never edit an accepted record's decision: write a
new one that supersedes it.

| # | Decision | Status |
|---|---|---|
| [0001](0001-record-decisions.md) | Record decisions as ADRs in this repository | Accepted |
| [0002](0002-services-and-layout.md) | Four services, TripleTrail as the only backend, repository layout | Accepted |
| [0003](0003-stack.md) | Planner in Python and FastAPI, web in TypeScript, Vite and MapLibre without a framework | Accepted |
| [0004](0004-outcome-levels.md) | Four rule results, five outcome levels, five search tiers | Accepted |
| [0005](0005-rules-as-data.md) | One rule file in compat: with rr: annotations; planner evaluator only as a stopgap | Accepted |
| [0006](0006-engine-seam.md) | TripleTrail first, behind an engine seam in the planner | Accepted |
| [0007](0007-user-data-in-browser.md) | User data stays in the browser; drivers never leave it except in an export | Accepted |
| [0008](0008-api-contract.md) | Pydantic models are the API contract; OpenAPI and web types are generated | Accepted |
| [0009](0009-hybrid-network.md) | Hybrid micro and section-of-line network with derived border links | Proposed (phase 0 spike) |
| [0010](0010-environments-and-hosting.md) | CI on samples, a Hetzner staging server with full PROD data | Accepted |
| [0011](0011-future-state-and-environments.md) | Plan on any date including future infrastructure; switch PROD and UAT | Accepted |
| [0012](0012-track-behind-micro-edge.md) | The track behind a micro edge: the track whose net reference lists the element | Proposed (phase 0 spike 2) |
| [0013](0013-routing-datasets.md) | Route on a materialised network in `net-{env}` datasets; cache vehicle profiles by content | Accepted |
| [0014](0014-tiered-search-and-report.md) | Tiered search with generated rule graphs; segments from per-edge findings | Accepted |
| [0015](0015-staged-journeys.md) | Staged journeys: the user's trains as configurations, curated facilities, layered handover search | Proposed |
| [0016](0016-driver-records-and-cover.md) | Driver record shape and the driver cover analysis, browser-only data | Proposed |
| [0017](0017-closed-source-and-open-rules.md) | Closed source product; rules and rr: vocabulary in a small public repository (or all closed) | Proposed |
