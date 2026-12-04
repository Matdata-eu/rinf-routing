# Changelog

All notable changes, newest first. Format: [Keep a Changelog](https://keepachangelog.com).

## Unreleased

### Fixed
- Train combination: axle load (a number) and line categories, the rules over load capability
  records, now combine (their kind comes from the record's field); numbers are accepted for
  rules matching one of several values (track gauge).

### Added
- Planner: the candidate report: a route's findings grouped into segments with an outcome level,
  sections of line judged by their best running track, and the rule graphs of search tiers 1
  to 4 generated from the rule file (ADR 0014).
- Planner: the rules evaluator ported from RINF Atlas, as the Reporter until TripleTrail's
  compatibility report: pass, fail, unknown or not checked per rule and track, with both values,
  the vehicles that set the train's value and the rule's sentence. Runs every rule test case.
- 15 compatibility rules ported from RINF Atlas into `rules/rules.ttl` (gauge, gauging profile,
  wheel diameter, power supply, pantograph head, contact wire heights, train current, ETCS,
  class B, train detection, line category, axle load, train length, deceleration), classified,
  with messages and four test cases each.
- `POST /api/trains/combine`: a train's vehicles combined into one profile per rule, with the
  vehicles that set each value, ported from RINF Atlas.
- Web: Plan screen. From, To and via points by name, code or map click (example places until
  the planner's place search exists), a saved or example train, and which outcome levels to
  accept (missing data, operational findings, exceptional transport). Recent and example
  journeys fill the form; the request goes to the Plans screen.
- Web: app shell with Plan, Plans, Network, Trains and Drivers screens (placeholders for now),
  a MapLibre map with the RINF network (sections of line, operational points) from TripleTrail's
  vector tiles over OpenStreetMap, with OpenRailwayMap as an option, and a PROD / UAT switch filled
  from `/api/meta`, labelled with the data version, kept in the link and sent with every
  planner request. A clear message, with a retry, when the planner cannot be reached.
- Rule vocabulary: scopes, how a train's vehicles combine, mitigations (with display order) and the five outcome levels in
  `ontology/rr.ttl`, SHACL shapes for what every rule carries (`ontology/rr-shapes.ttl`), and the
  rule authoring guide `docs/rules.md`.
- Project skeleton: planner (FastAPI) with the journey contract and outcome levels, web shell
  (Vite, MapLibre), rules file and `rr:` vocabulary, compose stack, CI, architecture document
  and decision records 0001 to 0010.
- Routing network per environment (micro topology where published, sections of line elsewhere)
  with derived border links, track/country/IM/level/speed on every edge, rebuilt after each
  data sync (#17).
