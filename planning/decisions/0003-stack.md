# 0003. Planner in Python and FastAPI, web in TypeScript, Vite and MapLibre without a framework

**Status:** Accepted (2026-12-04)

## Context
RINF Atlas's evaluator (`api/app2/compat2.py`), train combination and ERATV conversion are
Python; its web modules (train editor, vehicles, ERATV, URL state, tour, What's new, datasets
dialog, line profile) are framework-free TypeScript on MapLibre. Routebook's routing is
TypeScript in the browser.

## Decision
- Planner: Python 3.14 (3.13 minimum), FastAPI, pydantic v2, httpx, rdflib. Ruff for lint and
  format, pytest with pytest-asyncio.
- Web: TypeScript (strict), Vite, MapLibre GL JS, no UI framework, so Atlas modules port as
  they are. Playwright for browser tests.
- The routing itself is TripleTrail's; Routebook's TypeScript router is not ported.

## Consequences
Ported code keeps its structure; reviewers compare against the Atlas original. A UI framework
can be reconsidered by a new ADR if the screens outgrow plain modules.

## Alternatives
TypeScript planner (Node): would mean rewriting the evaluator and ERATV code for no gain.
