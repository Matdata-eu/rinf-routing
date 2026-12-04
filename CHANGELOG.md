# Changelog

All notable changes, newest first. Format: [Keep a Changelog](https://keepachangelog.com).

## Unreleased

### Added
- Web: dark mode. A theme switch in the top bar cycles system, light and dark, and the browser
  remembers the choice; a forced theme applies before the first paint. Dark palette from RINF
  Atlas, level badges with dark tints, a dimmed basemap and map controls that follow the theme.
- Web: RINF Atlas look. Atlas's colour variables, its signal-amber bar under the top bar,
  self-hosted IBM Plex fonts (no request to a font service), and the RINF family icon.
- Web: Plans screen. One card per plan with its outcome level, length, estimated time,
  handovers, countries, infrastructure managers, findings by level and class, and the network
  levels used; routes on the map coloured per segment, with a dashed line for B and the level's
  icon on every segment that is not A. A legend explains each level. Loading, no-plan and error
  states; example plans, clearly marked, while the planner cannot compute journeys yet.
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
