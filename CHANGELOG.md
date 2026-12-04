# Changelog

All notable changes, newest first. Format: [Keep a Changelog](https://keepachangelog.com).

## Unreleased

### Added
- `POST /api/trains/combine`: a train's vehicles combined into one profile per rule, with the
  vehicles that set each value, ported from RINF Atlas.
- Rule vocabulary: scopes, how a train's vehicles combine, mitigations (with display order) and the five outcome levels in
  `ontology/rr.ttl`, SHACL shapes for what every rule carries (`ontology/rr-shapes.ttl`), and the
  rule authoring guide `docs/rules.md`.
- Project skeleton: planner (FastAPI) with the journey contract and outcome levels, web shell
  (Vite, MapLibre), rules file and `rr:` vocabulary, compose stack, CI, architecture document
  and decision records 0001 to 0010.
