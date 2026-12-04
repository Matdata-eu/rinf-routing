# Changelog

All notable changes, newest first. Format: [Keep a Changelog](https://keepachangelog.com).

## Unreleased

### Added
- Web: app shell with Plan, Plans, Network, Trains and Drivers screens (placeholders for now),
  a MapLibre map with OpenStreetMap and OpenRailwayMap layers, and a PROD / UAT switch filled
  from `/api/meta`, labelled with the data version, kept in the link and sent with every
  planner request. A clear message, with a retry, when the planner cannot be reached.
- Project skeleton: planner (FastAPI) with the journey contract and outcome levels, web shell
  (Vite, MapLibre), rules file and `rr:` vocabulary, compose stack, CI, architecture document
  and decision records 0001 to 0010.
