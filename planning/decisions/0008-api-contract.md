# 0008. Pydantic models are the API contract; OpenAPI and web types are generated

**Status:** Accepted (2026-12-04)

## Context
Planner and web are built by different builders in parallel. Hand-written types on both sides
drift.

## Decision
- `planner/rinf_routing/models.py` defines every request and response.
- `planner/openapi.json` and `web/src/api/types.ts` are generated from it with
  `npm run gen:api` (in `web/`) and committed. CI fails when they are stale.
- `docs/api.md` describes behaviour; field definitions live in the models' descriptions.
- Additive changes (a new optional field, a new endpoint) are free. Renaming or removing a
  field, or changing its meaning, needs a new ADR and a version note in `docs/api.md`.
- The web builds against the contract with fixture responses in `web/src/api/fixtures/`, so it
  never waits for a planner endpoint.

## Consequences
A PR that changes the contract touches models.py, openapi.json and types.ts together, and the
reviewer sees the whole change.

## Alternatives
openapi-typescript: it does not run with TypeScript 7 (peer dependency on TS 5). The generator
is 80 lines in `planner/rinf_routing/tsgen.py`.
