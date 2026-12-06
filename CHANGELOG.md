# Changelog

All notable changes, newest first. Format: [Keep a Changelog](https://keepachangelog.com).

## Unreleased

### Changed
- CI on a pull request runs the web e2e suite on the desktop project without the a11y specs
  (about 5 instead of 13 min); main, a nightly run and a manual run still run phone and a11y
  (#462).
- The rules, the rr: vocabulary, its shapes, the rule cases and the authoring guide now live in
  the public repository Matdata-eu/rinf-routing-rules (CC BY 4.0). This repository vendors a
  tagged version (`scripts/sync-rules.sh`, pinned in `rules/PIN`), and CI fails when the copy
  differs from the pin (#440).

### Added
- Web follows the instance limits in `/api/meta` (#361): handovers and compared trains stop at
  the limit, and driver analysis, printing and downloads leave the app when they are off. Each
  says in one line that the full version has it. Without `limits` everything is offered.
- Web in German, French and Dutch (#448): the language picker in the top bar (in Help on a phone)
  and the browser's language choose it. A first machine draft that waits for a native railway
  reviewer; legal text stays in English. docs/i18n.md has a glossary of the railway terms, and a
  parity test fails CI on a missing or extra key, parameter or markup in any language.
- Driver cover on Plan detail asks for the grouped answer (#428): each gap reads from a point to
  a point with the reasons that stop the drivers there, and opens into its stretches; the table
  shows one cell per run of stretches with the same answer.
- Network builds on a TripleTrail shared with RINF Atlas can wait for a build window
  (`RR_BUILD_WINDOW`, `RR_BUILD_TZ`) and pause between stages, backing off while TripleTrail
  answers slowly (`RR_BUILD_PAUSE_S`) (#436).
- Acceptance: RINF-03 (M3, #218) starts at the LHS's km 0 (1520 mm only) and checks the
  transload plan, Sławków among the plans and the 1520 train alone without transloading; a
  second case from Hrubieszów runs the 1435 train the whole way. New runner checks
  `first_leg_km`, `handover_among_plans` and `without_transloading`.
- Security workflow: Trivy scans the lock files and both images on PRs that change dependencies
  and weekly; a HIGH or CRITICAL finding with a fix fails it, accepted findings go in
  `.trivyignore.yaml` with a reason and review date. Releases carry a CycloneDX SBOM per image,
  and Dependabot runs weekly (#432).
- Build guard: a network build with clearly fewer edges or links, a lost RINF graph or micro
  topology, or fewer connected sample pairs than the last accepted build is rejected before it
  changes anything; the network in use stays. `/readyz` shows the last rejected build, the
  metric `rr_network_build_rejected` drives an alert, and `RR_BUILD_FORCE=1` accepts a build
  anyway (#431).
- Service levels for the public demo (available 99 %, journeys without a server error 98 %,
  journeys within 5 s 95 %), with Prometheus recording rules and multi-window burn-rate alerts
  in `deploy/monitoring/` (checked and unit-tested in CI), and an outside probe of health, place
  search and one journey through the public URL (#434).
- TripleTrail upgrades become a version bump: the two query workarounds for TripleTrail 0.3.4
  (tripletrail#970, #987) each sit behind a setting, a weekly "TripleTrail edge" workflow runs
  the planner's TripleTrail tests against TripleTrail's main with each one off, and
  docs/operations.md has the upgrade checklist (#433).
- Acceptance: RINF-07, the M2 scenario on PROD (#382): a train too long for RINF with its length
  and derogation suggestions, the electric and diesel train compared on Oslo S to Bergen, and a
  journey through Germany on a 2027 date, and the one German track whose gauging changes in 2027.
- Acceptance: RINF-09 (driver change at Hønefoss) and RINF-10 (driver changes at three borders,
  Antwerp to Milan), M4 on PROD, from Builder 4's pre-flight (#403).
- Driver cover: `runs` per driver and `gap_runs` per leg group consecutive stretches with the same
  answer, and `"detail": "runs"` leaves out the per-stretch lists: 200 drivers on Antwerp to
  Milan answer with 0.24 MB instead of 4.4 MB, in under a second (#428).
- API for a public demo (#411): `/api/meta` says `demo` (`RR_DEMO`) and, per environment,
  `rebuilding` while its network is not built or not up to date. 429 and 503 answers carry a
  `reason` (`rate_limited`, `busy`, `tripletrail`, `not_built`); a journey before the first
  network build is now 503 `not_built` instead of a 404 for the place.
- CI can run on a self-hosted runner (#422): repository variables `RR_RUNNER`, `RR_RUNNER_STAGING`
  and `RR_RUNNER_LIGHT` choose the runner (unset: `ubuntu-latest`); jobs clean up their compose
  stacks, images and packages, and heavy jobs queue one at a time. docs/operations.md, CI runners.
- API contract 1.0.0: `/api/meta` reports `api_version`, the OpenAPI document carries it and
  marks each endpoint stable, experimental or internal (`x-stability-level`), docs/api.md states
  the stability promise and deprecation rules, and CI fails on a breaking change to a stable
  endpoint without a major version bump (#404).
- Acceptance: driver cover in the scenario runner (FX-13, M4): the drivers go to
  /api/drivers/cover for the best plan; checks for the cover, unqualified drivers and privacy (no
  driver data in errors or in the planner log, `RR_LOG_CMD`) (#237). RINF-08 does the same on
  PROD (Oslo S to Bergen), with the staging planner log.

### Fixed
- Plans and Plan detail show operational points and infrastructure managers by the names the
  planner sends with their IRIs (`from_place_label`, `infrastructure_manager_label`): on PROD
  plans were titled "Via 773be1c894 and 800e369b78". The staging web smoke test reads the
  plan cards only and accepts RINF's alpha-3 country codes.
- The performance budget gives each language's messages their own limit (25 kB gzipped): the
  German, French and Dutch catalogues (21-22 kB) failed the 15 kB limit for a screen, and every
  Web job since #448.
- Journeys: a request that passed the reporter's findings bound could answer 500 (KeyError) for
  tracks whose findings the dropped cache held; they are evaluated again (#450). Staging's
  failure step prints the planner's error-level lines.
- Local stack: docker-compose.yml pins the RINF Atlas worker to 2.1.0 (RR_ATLAS_VERSION) instead
  of `latest`, so a cached Atlas 1.x image no longer waits for a Postgres host `db`; RR_ENVS
  accepts spaces ("prod, uat"). The worker skips Atlas's SHACL quality pass, which rinf-routing
  doesn't use (RR_ATLAS_QUALITY=1 turns it back on).
- Driver cover: where the driver changes, a border link or a run inside a station just before
  the change goes to the next driver, so the change is at the border point of the first driver's
  network (Gouvy-Frontière, not Troisvierges across the border) (#237).
- A journey on a later date through a country RINF republishes under new IRIs (Germany 2027)
  found no route when a place was picked today: the planner now takes the point's version valid
  on the journey date (#403).
- Planner problems read in plain words with what to do: a network still loading after an RINF
  update, the RINF data store unreachable, ERATV refusing a lookup, too many place searches. The
  example journeys find their places in the planner by code, so they work on real data (#411).
- The example trains carry ERA concept values (gauge, power supply, gauging) and the planner's
  `trainLength` key: before, their plain values ("1435", "AC 15kV-16.7Hz") matched nothing in
  real RINF data. New example: a diesel multiple unit, which the worked example uses; the
  electric EMU stays as "why a route can fail" (#411).
- Staged journeys: two trains whose vehicles share client ids ("v0", "v1") but differ were
  taken as the same train, so no handover was planned. Vehicles now compare by ERATV type or
  id together with their values (#403).
- Place search finds the curated points RINF lacks, such as "Hrubieszów LHS" (#225), which
  were only in the routing network (#403).
- Network view: a section's findings can be opened without a mouse. "Sections in view" lists the
  sections on the map, lowest level first, and opens the same findings (#397).
- Findings on speed-dependent records (load capabilities, raised pantographs) name only the
  records at the train's speed, not the slower ones the check skipped (#383).
- A 422 no longer echoes the invalid values (`input`, `ctx`): only where and why, so no
  driver data comes back in an error (ADR 0007, 0016; #381).

### Added
- Deploy files for the public demo (#361, deploy/demo): planner and web from published
  images next to RINF Atlas, on Atlas's TripleTrail with two more datasets (`net-prod`, `routing`)
  and the timeout limits. The web image takes the client's address from a trusted reverse proxy
  (`RR_NGINX_TRUSTED_PROXY`).
- What an instance offers, as settings (#361): `RR_LIMIT_MAX_HANDOVERS`, `RR_LIMIT_COMPARE_TRAINS`,
  `RR_DRIVERS` and `RR_EXPORTS`, listed in `/api/meta` under `limits`; past them, 403.
- A first visit's Plan screen offers a worked example: one click plans Oslo S to Bergen with an
  example diesel train and shows the result, and the electric one shows why a route can fail (#411).
- Curated LHS: the line's km 0 at the Ukrainian border, "Most na Bugu LHS" (PL-LHS-BUG), on
  1520 mm only, so a grain journey can start where only broad gauge runs (#218).
- Every rule is not applicable where the track or its contact line states `era:notApplicable`
  for the property the rule reads; the network build copies those statements (ADR 0004).
- Rule `contactForce` (`rr:checkOnly`): RINF's permitted contact force is text, so a value that
  is not a placeholder asks for a specific check; the rule never fails (rinf-atlas#212).
- Rule `standstillCurrent`: the contact line's maximum current at standstill per pantograph
  (RINF 1.1.1.2.2.3) against the highest of the train's raised pantographs (ERATV 4.10.4)
  (rinf-atlas#212).
- A demo instance (`RR_DEMO`) says so in a dismissible notice: public RINF data, no accounts,
  data stays in the browser, with a link to About. While new RINF data is loaded into an
  environment's network, a line under the top bar says answers may be slow or from the previous
  data, and goes once the network is rebuilt (#411).
- Rule `hotAxleBox`: the train's axle bearing monitoring (ERATV 4.9.2) against the track's
  hot axle box detectors (RINF 1.1.1.1.7.4/5). It never fails: a detector that is not TSI
  compliant, or a specific case where there is a detector, asks for a check. New
  `rr:checkWhere` and `rr:noCheck`. The network build writes booleans in canonical form
  (Austria's "0"/"1") (rinf-atlas#214).
- Rule `snowIceHail`: a track with severe snow, ice and hail conditions (RINF 1.1.1.1.2.8)
  needs vehicles designed for severe conditions (ERATV 4.3.3); S1 to S3 count as nominal.
  `rr:matches` may now be a boolean (rinf-atlas#213).
- Axle load is not applicable on a track where the line category rule gives pass or fail
  ("The train's line category is checked instead"); where the line category is unknown, axle
  load still applies. New `rr:notApplicableWhen [ rr:rule … ]`. G2 still matches only itself
  (rinf-atlas#166).

### Changed
- CI uses about 40 % fewer runner minutes per pull request (#446): jobs run only for the parts a
  change touches (scripts/ci-changes.sh), small jobs merged, older pull request runs cancelled,
  Playwright browsers cached, staging nightly only when main changed.
- Help and About open as dialogs over the screen, from icons at the top right, as in RINF Atlas;
  they are no longer in the screen navigation. Their links still work.
- Trains and Drivers use the whole width of the window, with the map hidden.
- The map's TripleTrail credit links to https://tripletrail.eu.
- RINF Routing is proprietary (#421, #420): LICENSE replaces MIT with an all-rights-reserved notice,
  the package metadata and the OpenAPI document say so, and CONTRIBUTING.md takes no outside
  contributions. Each image carries `THIRD_PARTY_LICENSES.txt` with the licences of the
  packages it ships (`/app` in the planner, `/THIRD_PARTY_LICENSES.txt` in the web app).
- Planner: each worker plans the journeys in `data/warmup.json` before it takes requests, and
  again after a network build, so the first user after a restart gets steady-state times. Bounded
  by `RR_WARMUP_TIMEOUT_S`. Staging reports the first requests after a restart (#394).
- About says RINF Routing is offered for evaluation only, not for production use, and no longer
  links to the source repository. The accessibility statement is a Help topic, linked from
  About (#421).
- The web app shows its panel before the map library has loaded: the first page loads 60 kB
  of JavaScript instead of 352 kB, and on a throttled phone the first screen appears in about
  1.1 s instead of 2.7 s. The map follows when it is ready (#400).
- Load rules: when no load capability applies at the train's speed but a slower one allows the
  train, the fail is Operational (level C), "Compatible up to X km/h", with `passes_with`
  `speed_at_most` (#383). A train detection system `.../train-detection/N` counts as no value.

### Security
- The web container sends a Content-Security-Policy, `X-Content-Type-Options`,
  `Referrer-Policy`, `Permissions-Policy` and, behind TLS, HSTS; it hides its version, limits
  bodies to 1 MiB (16 MiB for a driver cover) and rate-limits each address on the API and the
  map API (`RR_NGINX_API_RATE`, `RR_NGINX_TILE_RATE`). Every service has a health check.
  `deploy/check-hardening.sh` checks a running stack; docs/operations.md covers the public
  instance and backups (#393).

## [0.4.0] - 2026-12-05

The first release: journeys from A to B with explanations and comparisons, staged journeys,
and driver analysis (roadmap 0.1.0 to 0.4.0). Verified on PROD data for milestone M1 only
(Oslo S to Bergen, Antwerp to Milan, #34). M2 (explain and compare), M3 (staged journeys, #218)
and M4 (driver analysis, #237) pass on the Fixtureland test network but are not yet verified on
real data; that is part of 1.0.0.

### Added
- Performance: the budget in CI now also limits what a first-time visitor downloads per screen
  (680 kB; 618 to 630 kB today). The fonts of the first screen are preloaded, and nginx serves
  `index.html` with `no-cache` so a new release is picked up at once (#396).
- Accessibility: a screen opened from inside the side panel (Find routes, a plan, Back) now puts
  keyboard focus on its title instead of losing it. Every screen, staged plans and the print sheet
  are checked with axe in both themes, and every Tab stop for a focus ring and a name.
  docs/accessibility.md says what was checked, the known limits and how to report a problem; About
  links to it (#395).
- Plan detail: "Open in Routebook" opens the plan's route in RINF Routebook, by UOPID with the
  plan's via points, in a new tab. Only the route and the environment go along. Shown when
  `RR_ROUTEBOOK_URL` is set; `/api/meta` gives it as `routebook_url` per environment. Part of
  rinf-routebook#55.
- Journeys: legs give `place_uopids` next to `places`, and segments `from_place_uopid` and
  `to_place_uopid`, so the plan can link to RINF Routebook by UOPID (rinf-routebook#55).
- Load test: a Locust script for the planner on PROD (place search, tiles, journeys, a compare
  and a staged journey) at 1, 5, 10 and 25 users, also in the staging workflow on request
  (`load_test`). See docs/operations.md (#323).
  The first staging run sets the defaults: at most 2 heavy requests per worker
  (`RR_MAX_HEAVY_REQUESTS`, was 4), and `docker-compose.yml` limits each client to 30 API
  requests a minute (`RR_RATE_LIMIT_PER_MIN`; off on staging).

### Changed
- The Reporter keeps what it has read and evaluated until the network is rebuilt: each track's
  rule data is read from TripleTrail once, and evaluated once per train. A repeated Antwerp to
  Milan takes 1.0 s instead of 3.7 s locally, with the same answer (#365).
- The planner's number of uvicorn workers is a setting, `RR_WORKERS` (default 2). Staging runs 4,
  since its load test left six of eight vCPU idle (#366).

### Fixed
- Driver cover: stretches split at the operational points a leg passes (`Leg.stops`, with
  km and sections of line), so drivers can change inside a merged segment (#385).
- Fixtureland: an overhead contact line type on every electrified track and the electric
  locomotive, so the contact line type rule (#334) passes and plain journeys reach level A again.
- Acceptance: the fixture stack runs without the per-client rate limit, which the scenarios and
  their warm-ups exceeded (429).
- Acceptance: warm-ups go on new connections and staging sends six, so every planner worker's
  cache is warm before the timed request (#365).
- Acceptance: on staging the time budget gates on the time measured on the server, not through
  the runner's SSH tunnel (#371); the tunnel time stays in the timings table.
- Acceptance: two untimed warm-up requests before each timed one (`RR_WARMUPS`).
- Acceptance: timed scenarios report the planner's own time and the answer's size next to the
  wall time, and warm up on the same endpoint they time.
- Staging: "Create the server" waits up to 10 minutes for a cancelled run to free the data
  volume and retries a failed create; "Keep the server for a look" runs only when a server
  was created.
- Web: without WebGL, printing a plan no longer waits for a map picture, and the stand-in map
  is not a thenable; the print sheet says "Check needed" on a segment whose only open findings
  ask for a specific check; the estimate note describes its vehicle field (review follow-ups
  of PRs 332, 335, 336).
- nginx refuses a `timeout` argument on the public TripleTrail paths, so outside callers can't raise TripleTrail's timeout (#342).
- Network build: TripleTrail cut every request at 120 s, so a PROD rebuild on staging failed at
  its final MOVE (about 7M triples, minutes long) and started again, for ever. Each planner call
  now asks TripleTrail for its own timeout (API requests `RR_TIMEOUT_S`, the build 900 s), which
  `deploy/tripletrail-limits.json` allows up to 1800 s; the map API keeps 120 s. The build logs
  each stage with its duration (#340).

### Added
- Braking distance: the operator can enter the train's stopping distance from their own brake
  calculation with the speed it is from (`stoppingDistance`, `stoppingDistanceSpeed`); it comes
  before the declared distance and counts only where the train runs at that speed or slower (#349).
- /api/meta: each vehicle parameter carries `combine_by`, how vehicles' values combine (for
  the web's nested ERATV values).
- Web: the train editor takes the stopping distance from the operator's own brake calculation
  and the speed it is from, as a pair. Until they are entered, the fields show the emergency
  stopping distance declared for the vehicle types (ERATV 4.7.5) and the train's maximum speed,
  and say so. This replaces the braked mass, λ and brake position inputs of #353 (#349).
  Trains and vehicles stored, linked or imported with those old inputs drop them on read.
- Braking distance: a train's declared emergency stopping distance (ERATV 4.7.5, new input
  `emergencyStoppingDistance`, `rr:declaredFrom`) comes before the mean deceleration. It counts
  only when every vehicle declares one, and the finding says which of the two it used (#316).
- Web: a vehicle added from ERATV gets its declared emergency stopping distance (ERATV 4.7.5),
  the longest of its type's braking profiles, so the braking check can use it (#348).
- Web: an About page (what the app is, who makes it, data sources and the loaded data versions,
  links, a licence placeholder) with What's new from CHANGELOG.md, and a dot on About after an
  update. A disclaimer to acknowledge on the first visit says the plans do not replace an RU's
  route compatibility check (#338).
- Web: the vehicle editor marks a value as an estimate while the value it needs as well is
  missing (axle load without mass per metre), with the rule's note from `/api/meta` (#330).
- Web: the train editor has a brake response time (s) for the whole train, used by the braking
  distance estimate; empty means the planner's 2 s (#315).
- Rules: an axle load given without a mass per metre is called an estimate in the finding, and
  `/api/meta` names the pair (`estimate_without`, `estimate_note`) so the vehicle editor can warn
  (EN 15528, rinf-atlas#166).
- Rules: the contact line type (overhead line, third rail, fourth rail) is compared with the
  types the vehicle collects current from, so a 750 V DC overhead vehicle no longer matches a
  750 V DC third rail (rinf-atlas#155). The vehicle's value is `rr:contactLineSystemType`: ERA
  defines the property only for the track's contact line. Network schema 19.

### Changed
- Web: phone layout (#339). On a touch screen every control is at least 44 × 44 px; at 720 px
  and less the top bar is tighter, the map's layer list starts folded, the attribution stays its
  "i" button and there is no compass. The whole e2e suite also runs on a 360 × 740 phone, and
  e2e/phone.spec.ts checks every screen for sideways scrolling and small touch targets.

- Web: the performance budget counts the best of up to three Lighthouse runs per screen
  instead of the median, and stops once a run is within budget, so runner noise no longer fails
  unrelated PRs (#329).

### Fixed
- Web: in a browser without WebGL the app no longer stops before it starts. The map area says the
  map needs WebGL; planning, plans, trains, drivers and help work without it, and the network
  view says it needs the map (#328).
- Rules: a track that says its energy supply system or contact line does not apply
  (`era:notApplicable`), or a contact line that says its type does not apply, counts as not
  electrified. A contact line type without a voltage stays unknown (rinf-atlas#155).

### Fixed
- Web on phones: the page no longer jumps while it loads (layout shift 0.18 to 0.44 down to
  under 0.02): the side panel has a fixed height, and the top bar keeps room for the environment
  switch and data version (#279). The UAT notice no longer repeats the data version.
- Web: Compare, Network, Trains, Drivers and Plan detail load when first shown, and nginx caches
  the hashed assets for a year (#279).
- Rules: the train length rule is what RINF's value is, the freight train length without special
  permission (rinf-atlas#161). A passenger train (new whole-train input `service`) is not
  concerned, a track without the value publishes no limit (not applicable, not unknown), and a
  longer freight train needs a special permission (new mitigation `special_permission`, level C).
  Network schema 14.
- Rules: the braking distance adds the distance run during the brake response time (new input
  `brakeResponseTime`, 2 s when empty) and lowers the deceleration on the track's steepest
  gradient (RINF gradient profile). A pass says "compatible on this estimate" with the distance;
  a failure names the speed at which the train would meet it (rinf-atlas#164). Network schema 13.
- Rules: a track that asks for a specific check no longer passes plainly (rinf-atlas#162). Gauging
  check locations and transversal documents, a train detection system's specific check or French
  limitation, and structure check locations turn a pass into unknown (level B) with the new
  mitigation `specific_check` and a "Specific check needed" message (`rr:checkPath`, replacing the
  braking rule's `rr:caveatPath`). Network schema 16.
- Rules: current limitation is not applicable to a train with own traction on a track without
  a contact line, like the other contact line rules, and a maximum train current of 0 A counts
  as no value (rinf-atlas#159). Network schema 11.
- Rules: four rules read the ERA vehicle property ERATV defines for them (rinf-atlas#157):
  minimum wheel diameter `era:minInServiceWheelDiameter` (4.8.2), maximum deceleration
  `era:maximumAverageDeceleration` (4.7.1), current limitation `era:hasCurrentLimitation`
  (4.10.14). The braking distance no longer takes ERATV's peak deceleration as its mean
  deceleration (`rr:meanBrakingDeceleration`, entered). Values a train already has keep their
  keys. Network schema 10.
- Fixtureland: passing values for the curve radius, temperature range, ETCS system compatibility,
  GSM-R voice and data, class B radio and automatic dropping device rules, so a plain track and a
  complete train reach level A again. New versioned track Quebec - Romeo with scenarios FX-22 and
  FX-23 for `changed` on a future date (#298).
- Rules: the magnetic, eddy current and regenerative brake rules take whether the vehicles can
  switch the brake off (new inputs `...BrakePrevention`, ERATV 4.7.4.x.2). A fitted vehicle that
  cannot makes a failure technical (level E); one that can keeps it operational (C); without the
  value the finding says brake isolation is not stated (rinf-atlas#156). Network schema 12.
- Diagnosis: a staged request (alternatives, transloading allowed) cut by a gauge break says
  when no transloading or gauge change facility is listed at the break (#307, ADR 0015).
- Journeys: a section of line takes only the tracks valid on the plan's date. Another version
  of the same section (Germany publishes 2026 and 2027 in full) no longer counts as a parallel
  track whose values can make the section pass (#303).
- Rules: a track whose ETCS is level N, 0, 1 or NTC, or that declares ETCS not applicable, no
  longer leaves train integrity and safe consist length unknown: only ETCS level 2 or 3 can
  require them (rinf-atlas#158). Network schema 9.
- Acceptance: timed scenarios send one untimed warm-up request first; the time budget is
  steady state and the cold time is reported as information.
- Staging: the real-data scenarios wait until the planner has rebuilt the routing network with
  the deployed code from the synced data (`GET /readyz?fresh=true`, new `up_to_date`). Run
  47510394132 tested while net-prod was still the schema 7 build: Oslo S to Bergen took 54 s or
  timed out and Antwerp to Milan missed the Swiss border links (#299, #269).
- Web: Enter in a place field right after typing, before the suggestions arrive, now waits for
  them and takes the first match (or says there is none) instead of doing nothing.
- Journeys: the Reporter parses TripleTrail's rule data with its own N-Triples reader into a
  SimpleMemory graph instead of rdflib's parser. Antwerp to Milan on PROD: about 3.6 s to 2.7 s (#285).
- Journeys: of two routes that pass the same points, the stricter tier's is kept, not the shorter.
  A looser tier often runs a few metres shorter through a station track the train cannot use, and
  the better route was dropped (Voss to Arna, electric: level E instead of B; #276).
- Journeys: the Reporter reads and evaluates each track once for all the plans of a search, reads
  the curated graph alone, and parses repeated rule data once. Antwerp to Milan on PROD: report
  6.8 s to about 3.2 s. Finding datasets are read in batches, side by side with the datasets used,
  and fail soft (#275).
- Web: the CSV and GeoJSON exports keep stable codes and English column names whatever the
  language of the screens (network `micro`/`sol`/`border`/`connector`, `yes`/`no`); the compare
  CSV's first rows are `best_plan_level` and `best_plan_length_km` (#278; docs/exports.md).
- Network: Switzerland is linked to France, Germany and Italy. A border point that the other
  side did not type as one now links to the nearest operational point of another graph within
  300 m (`border-op`); Switzerland types none of its points at those borders as border points,
  so it was reachable only from Austria (#269).
- Journeys: each finding names the RINF dataset (graph) that publishes its track or section, or
  the curated graph for curated data; it was always empty.
- Places: a name whose last word is short ("Oslo S") is found again: the search also matches the
  whole words, not only the last one as a prefix, and an exact name ranks first (#268).
- A border link or connector in a plan no longer gets the rules' findings as if it were a track
  (all unknown, level B): its edge id can look like an IRI (`urn:rr:link:prod:5#0`).
- Web: a long request's seconds counter is no longer read out every second by screen readers,
  only what is being done and the slow note; cancelling a journey on one screen no longer fails it
  for another screen waiting on the same journey (#261 review).
- Journeys: a TripleTrail error or timeout in the staged search no longer fails
  `POST /api/journeys`; the single-train plans are returned and `timings_ms` has `staged_failed`.
- Web: buttons in the compare matrix are named starting with what they show, so speech input can
  say them (WCAG 2.5.3); the accessibility checks now cover compare, the date choices and the
  drivers screen (#195).
- A plan no longer fails when TripleTrail cannot list the datasets it passes: the list is empty.
- Web, checked against a real Fixtureland journey: place search asks the planner
  (`/api/places`) instead of the example list; places and infrastructure managers that the
  planner sends as IRIs show as names; a finding that lacks a value only suggests completing it.
### Changed
- Web: a finding that is B because the infrastructure manager asks for a specific check reads
  "B · Check needed", not "Data missing", and the plan's data tab lists these checks apart from
  missing data; the level B legend and Help say so (PR 322).
- Rules: safe consist length on the vehicle uses ERA's safe-consist-length codes on
  `era:safeConsistLengthInformationNecessary`, as ERATV 4.13.1.10 states them, instead of
  `rr:SafeConsistLength*` choices, so an ERATV import fills it. Trains stored in the browser, links
  and files are migrated (network `SCHEMA_VERSION` 15, #308).
- Web: trains and vehicles kept in this browser, shared in a link or imported from a file move
  to the new fire category values (ERA's rolling-stock-fire concepts, PR 193) when read.
- Rules: on a track stated as not electrified, pantograph head, contact wire heights, maximum
  train current and regenerative brake are not applicable with the reason "No contact line",
  instead of a pass or unknown; they stay unknown where the data is missing (#142).
- Rules, aligned with RINF Atlas (rinf-atlas#176): the brake, fire category and braking
  deceleration rules read ERA's vehicle type properties (`era:hasMagneticBrake`,
  `era:fireSafetyCategory`, `era:maximumAverageDeceleration`, ...); fire category options are
  ERATV's concepts, so a saved train with `rr:FireCategoryA/B/None` needs its value mapped;
  options carry `rr:pathValue`. Load capabilities and raised pantographs are selected at the
  lower of the train's and the track's maximum speed (`rr:capPath`, evaluator only). The brakes
  are grouped under "Brakes" and the automatic dropping device under "Energy". A Turtle train
  file exported before this change names these values by the old rr: paths and does not import
  them; JSON files and stored trains are mapped by the web.

### Added
- Web: the train editor has a Service field, passenger or freight, for the whole train. It
  starts as freight for a train with load groups and says so; trains stored without it keep
  working, and every rule then applies (#320).
- Web: a performance budget checked in CI (#279; docs/performance.md): bundle sizes and mobile
  Lighthouse (score, LCP, TBT, CLS) on Plan, Plans, Plan detail and Network against
  `web/perf/budget.json`.
- Web: a plan for another date lists what differs from today along it (new elements, and values
  that change with today's and the date's value and result), each with Show on the map, and the
  sections of today's shortest route that are gone on that date, dashed red on the map (#297).
- Rules: contact strip material (TSI OPE Appendix D1, rinf-atlas#162). The contact line must permit
  a material every vehicle with a raised pantograph may be fitted with (RINF 1.1.1.2.3.4, ERATV
  4.10.10); clear ERATV free-text materials are aliased to RINF's codes. Technical, not
  derogable; not applicable without a contact line. Network schema 15.
- Web: the journey form takes at most 8 trains, the planner's limit: after the main train and 7
  others the rest can't be ticked, and a note says why. Plans of a train the planner only checked
  along the main train's routes (`trains_not_searched`) say so on the Plans and plan screens (#287).
- Journeys: a plan for a date other than today lists what along it differs from today (#294).
  `new` covers elements not valid today. `changed` covers a version valid today on which a rule
  reads another value, with both values. The response's `closed_today` lists the elements of
  today's shortest route that are gone on the date. Versions are matched by `era:canonicalURI`,
  so Germany's yearly republication counts as unchanged. FX-15 checks the new section.
- Limits (#289, docs/operations.md): request bodies over 1 MB answer 413 (16 MB for the driver
  cover), every request field has a bound (8 trains, 10 vias, 50 avoided places, 300 values a
  vehicle, ...; 422), optional per-client rate limiting answers 429 with Retry-After
  (`RR_RATE_LIMIT_PER_MIN`, off by default), at most 4 heavy requests run at once per worker
  (503 after 10 s waiting), and TripleTrail calls have a connect timeout and a connection cap.
  The Reporter's label cache is bounded. docs/operations.md has a threat model.
- Operations (#288, docs/operations.md): `/healthz` (liveness), `/readyz` (TripleTrail and each
  environment's network, with its versions; 503 when not ready) and Prometheus `/metrics`
  (requests and latency per route, search stages including the Reporter, TripleTrail request
  time, network build time and age), summed over both uvicorn workers. Logs are JSON lines with a
  request id (`X-Request-ID`, `RR_LOG_FORMAT`, `RR_LOG_LEVEL`); access lines name the route
  template, never the path, query or body, and a test checks that no train or vehicle field is
  logged or used as a metric label.
- Journeys: at most `RR_MAX_TRAINS_FULL_SEARCH` trains (default 3) get their own full tiered
  search; further trains are reported along the main train's candidate routes, and the response
  names them in `trains_not_searched`. A request with more than 8 trains is refused with a 422
  (#260).
- Curated LHS (#225): RINF PROD does not publish the LHS broad-gauge line (1520 mm,
  Hrubieszów to Sławków), so `data/curated/lhs.ttl` adds its three sections of line from public
  sources (kilometre posts, gauge, not electrified; drawn as straight lines between the points),
  with transfer links to the PKP PLK stations of the same places. Each network build loads it
  into `net-{env}` only (graph `…/graph/curated`, `RR_CURATED_PATH`); every curated track carries
  the finding "Not in RINF: curated from public sources". **Release note for 0.3.0: the grain
  journey runs on RINF data plus this curated LHS segment, because RINF lacks the LHS.**
- Web: every text of the interface comes from a message catalogue with English as the source, so
  other languages can be added without code changes (#259; docs/i18n.md), including the map's own
  controls. The language follows the browser when it is offered and falls back to English; Help
  has a language picker. Numbers and dates are formatted for the language. A test fails on text
  written into the code, and every screen is checked in a pseudo-language. What the planner and
  RINF say (rule labels, findings, place and manager names) stays as they send it.
- Web: Help (#257): the five outcome levels, how routes are found, staged journeys, drivers,
  where the data comes from and what stays in this browser; a "?" at the top opens the part about
  the screen in view (`#screen=help&topic=…`). A three-step guide shows on the first visit and
  can be opened again from Help.
- Web: error, empty and loading states (#258, `docs/states.md`). Every screen words planner
  problems the same way: offline, not reachable, rate limited (429, with the wait the planner
  asks), busy (503), not built yet (501), too slow, failed, or refused, with "Try again" where it
  helps and never the raw error or the request. Finding routes, comparing trains and checking the
  network show how long they take and can be cancelled. A note at the top says when the browser is
  offline and what still works.
- Staged journeys on `POST /api/journeys` (#203, ADR 0015): with two trains or more, plans that
  change traction, transload or change trains at a facility or station near the route, ranked
  with each train's own plans; every train now gets its own tiered search.
- Web: the Network view (#159). Every section in the map view coloured by the level a chosen
  train reaches on it on a chosen date (`POST /api/network/levels`), with a filter and a count
  per level, and a note when the planner sends only part of the view. Clicking a section shows its
  findings, worst first (`POST /api/network/edge`), and says why its level can be lower than the
  map's; two clicks on empty map start a journey
  between them on the Plan screen. Light and dark.
- Web: driver cover on Plan detail (#236). A Drivers tab sends my drivers (or one pool), without
  their names, to `POST /api/drivers/cover` when asked, and shows per leg the proposed cover
  with its driver changes, the stretches no driver can take with the reasons, and a table of
  who can drive each stretch, to scale. Light and dark.
- `GET /api/facilities?env=` (#207): the curated facilities matched to the environment, with
  their kinds, gauges and operational point, for the map layer and the journey form.
- Web: staged plans (#215, ADR 0015). A plan that changes trains shows its legs in the plan
  card: a bar to scale, then each leg with its train, length, time and level, and each handover
  between them ("Traction change at Bettembourg (Bettembourg marshalling yard): … takes over").
  On the map the selected plan's legs get a band in the leg's colour under the level colours,
  and each handover a marker with its kind's letter (T, L, P). Until the planner computes
  staged journeys, a request that may hand over gets a staged example plan first.
- Web: handover places on the map (#216, ADR 0015): the environment's curated facilities
  (`GET /api/facilities`, none while the planner has no list) as filled squares and the
  user's own as outlined ones, under "Handover places" in the Layers control. A click names the
  place and what can happen there. While a handover place is being added on the Plan screen, a
  map click takes the nearest operational point (`GET /api/places/nearest`). The user's places
  now keep their position.
- Web: "Change trains on the way" on the Plan screen (#214, ADR 0015): other trains the journey
  may use, traction change and transloading, handover at any station, and at most 0 to 4
  handovers. The user's own handover places (name, place, what can happen there) are kept in
  this browser (`rr.facilities`) and sent with a journey that may hand over. The link carries
  the choices as `alt` and `hnd`.
- Web: accessibility checks (#195). axe checks every screen and the datasets dialog against WCAG
  2.1 AA in light and dark, and two reflow checks cover 200 % and 400 % zoom. They run with the
  browser tests in CI. On short, narrow screens (200 % zoom and more) the page now scrolls as a
  whole instead of squeezing the map under the panel, and the Plans list no longer runs wider than
  the screen.
- Facilities for staged journeys (#205, ADR 0015): the `rr:Facility` vocabulary (`rr:kind`
  transloading, traction change or gauge change, `rr:uopid`, `rr:handlesGauge`) and
  `data/facilities.ttl`, curated from public sources (Zamość Bortatycze, Biłgoraj and Sławków on
  the LHS, and the ports of Koper, Rijeka, Bakar and Trieste). Each network build matches them by
  UOPID into `net-{env}` (`RR_FACILITIES_PATH`); all seven match on PROD.
- Web: derive trains in the train builder (#213). The same load with each of my other
  locomotives, each a new saved train that keeps the load and the traction's count and roles,
  for staged journeys with a traction change (ADR 0015). Traction groups are drawn darker, the
  group's kind is labelled Kind, and a vehicle used as traction in one of my trains is offered
  as traction when added.
- Web: the Drivers screen (#196). It keeps a table of drivers in this browser, in the Driver
  shape of ADR 0016: code, optional name, licence category, pool, the vehicles they may drive
  (own vehicles, ERATV types or series names), route knowledge (sections of line typed or picked
  on the map, national lines, or every section between two places), the train protection and
  signalling systems they are trained on, and languages with their level. Drivers can be
  filtered by pool, removed with undo, and exported and imported as JSON. They are never put in
  a link.
- Plans: segments carry their sections of line and national line numbers; a staged plan
  reports each leg with its own train and takes the worst leg's level (#211).
- Operating languages of the infrastructure managers (#234, ADR 0016): `data/im-languages.ttl`
  per country (an entry per IM wins), any one language at CEFR B1, cited to Directive (EU)
  2016/882, read by `rinf_routing.im_languages` for the driver cover (`RR_IM_LANGUAGES_PATH`).
  Entries are not yet checked against each IM's Network Statement (`rr:checked false`).
- Operating languages checked against the Network Statements of AT, BE, DE, DK, IT, LT, NL and SE
  (#242): `rr:checked true`, the statement as `dct:source`, its section as
  `dct:bibliographicCitation`, and border or regional exceptions in `rdfs:comment`.
- Rules: `rr:alsoFits` on a rule says that a vehicle value implies others (a GA vehicle also
  fits GB and GC); the planner adds them before combining the train. The gauging rule nests
  G1, GA, GB and GC, so a GC locomotive with GA wagons is a GC train, not one without a common
  profile (#229).
- `POST /api/network/edge` (#222): one edge of the Network view with its level and findings for
  a train, as a plan's segment over it shows them.
- `POST /api/network/levels` (#158): the routed network in a bounding box as GeoJSON, each
  edge with the train's level (A to E) on its track, for the Network view.
- Trains: `train.classify` names the handover between two trains from their groups (traction
  change, transloading, change of trains); consecutive groups of the same vehicle count as one
  load, so 10 + 10 wagons are the same load as 20 (#210).
- `POST /api/drivers/cover`: for a chosen plan and a pool of drivers, the stretches of each
  leg, who can take each one and why not, a cover with the fewest drivers, and the gaps.
  Driver data is never logged or stored (#233, ADR 0016).
- `GET /api/datasets/{env}/change-dates` (part of #94): the dates up to 2032 on which the
  network changes, with how many RINF entities start and end that day, for the date picker.
- Findings: a fail set only by traction groups lists the traction change first, one set only by
  load groups transloading, for staged search (#212).
- Web: when no plan reaches the levels the user accepts, the Plans screen says why
  (`/api/journeys/diagnose`): "These networks don't touch" with the datasets, or one card per
  rule that cuts the network, with its sentence, the places, how many tracks it leaves out and
  what would help. The cut places are marked on the map (#157).
- Web: compare up to five trains on one journey (`POST /api/journeys/compare`): trains as
  columns, the rules whose result differs as rows, worst first, with each train's best plan
  level; a cell opens that train's plan. The compared trains go into the link (`cmp`), and the
  matrix downloads as CSV (#181).
- Web: the journey's date: today by default, any past or future date, and the days the RINF
  data changes as one-click choices (`GET /api/datasets/{env}/change-dates`, hidden until the
  planner has it). The date goes into the request, the link and the journey's title; Plan
  detail says which date the plan was computed for (#94).
- Rules from RINF Atlas, towards one rule file for both apps (rinf-atlas#176): minimum
  horizontal curve radius, temperature range (T1, T2, T3, TRX) and automatic dropping device.
  `rr:unknownValue` drops a track value that says nothing (a radius of 0); the network build does
  not copy it, so TripleTrail never excludes a siding for it.
- `POST /api/journeys/compare`: one journey for up to five trains, each with its best plan and
  level, and the rules whose result differs between them; places are snapped and the unfiltered
  tier routed once for all (#160).
- Web: plan exports on Plan detail: a print view for A4 that saves to PDF from the browser (map,
  route by level, findings by segment, train, date and dataset versions, always light), a CSV
  of segments and findings, one row per finding, and the route as GeoJSON with the level per
  segment. No driver data in any of them. See docs/exports.md.
- Web: adding a vehicle from ERATV fills the values the rules read from the type's Turtle, per
  configuration (as RINF Atlas). Filled values are marked ERATV in the editor until changed.
- Web: vehicle editor on the Trains screen, as RINF Atlas's vehicle form. One card per value the
  rules read, grouped by meaning (from `RuleInfo.vehicle` in `/api/meta`), with ERA's description,
  "How is this checked?" from the rule, validation per field, code lists with a filter, and how
  many rules can check the vehicle. An empty value is not checked.
- Web: via and avoid in the journey form: via points in order, moved with buttons, Alt+arrow
  keys or by dragging; places to avoid, typed or clicked on the map and shown with their own
  pin. Both go into the request, the link and the journey's title (also in the print view). A
  plan says what they cost it when the planner sends `constraint_cost` (#156).
- Diagnose gives geometry for a map (#173): each cut's line (`Cut.geometry`) and, for
  `cut-by-rule` and `not-connected`, the outline of what the origin reaches and of what is
  joined to the destination (`origin_area`, `destination_area`).
- Via and avoid places on `POST /api/journeys` (#155): every tier routes through the via points
  and away from avoided points, sections of line, lines or tracks; a plan worse than the best
  route without them says so (`constraint_cost`), and diagnose answers `cut-by-avoid` or
  `cut-by-via` when they are what leaves no route.
- Web: strip along the route under the map on Plan detail: the plan's segments to scale,
  coloured by level with the route outline, places and countries; pointing at or focusing a
  segment marks it on the map and shows its findings, what changes there and what would help
  (from the findings' mitigations). Arrow keys move, Enter zooms. Light and dark.
- Web: shareable journeys. A planned journey goes into the link (places, options, date and the
  whole train, compressed in the fragment; never drivers; docs/urls.md), so a link opens the same
  plans in another browser, with a shared train that can be saved. **Copy link** on the Plans
  screen.
- Web: trains and vehicles as files on the Trains screen. Export and import JSON (also RINF
  Atlas's vehicles), and vehicles as Turtle (`era:VehicleType`); docs/files.md.
- `GET /api/meta`: the braking distance rule lists the maximum speed as a vehicle parameter too,
  since it takes the train's own maximum speed when lower than the line speed (#124).
- API: a journey's plans state the date they were computed for and the RINF datasets they pass,
  with their publication dates; `/api/places` and `/api/places/nearest` take `date` and return
  only the points valid that day (#93).
- `POST /api/journeys/diagnose`: when no plan reaches the accepted level, says whether the two
  places are not connected at all that day (naming their datasets) or which rules cut the network
  and where, grouped by rule with the points on the origin's side (#63).
- Rules: a "No ETCS installed" choice for the ETCS level (`rr:withoutValue`, ported from RINF
  Atlas): the vehicle runs where the track has level N, 0 or NTC. A track that declares ETCS
  not applicable counts as level N (#110).
- Report: suggestions per segment, the change that would resolve each finding (a vehicle value
  that passes, a derogation, or RINF data) and the level the segment would then reach; a failed
  finding says which train values would pass (`passes_with`) (#138).
- `GET /api/meta`: `VehicleParam.era_factor` converts an ERATV value to the rule's unit (axle
  load: kg to t), for the vehicle editor's ERATV import (#143).
- `GET /api/meta`: a rule that reads an input lists it as a vehicle parameter too, so the vehicle
  editor asks for the maximum speed (km/h) of the load capability rules (#124).
- Rules: ETCS or class B train protection as alternatives (`rr:anyOf`, from RINF Atlas): a train
  with both runs where the track has either, in the findings and in the route search. A train
  without ETCS runs on its class B system under an ETCS overlay; class B "None" (`/00`) is no
  system (#110).
- Rules: fire safety category against the track's tunnels (TSI SRT), ported from RINF Atlas
  with `rr:linked`: a track without a tunnel passes, a tunnel that declares the parameter not
  applicable requires no category.
- Rules: pantograph head, contact wire heights and maximum train current pass a bi-mode train on
  a track stated as not electrified (`rr:noneFrom rule:energySupplySystem`, as in RINF Atlas),
  instead of unknown.
- Web: train builder on the Trains screen. Compose a train from your vehicles or an example:
  a scale drawing (cab, raised pantograph, long runs folded), groups with count, role, leading
  cab and pantograph, reordered by dragging, buttons or Alt+Up/Down, and Reverse. The planner's
  combined value per rule shows with the vehicles that set it. Saved trains appear on the Plan
  screen.

### Fixed
- Network and places: edges are drawn along their section or element on PROD (section edges
  with a geometry 13,540 → 128,990), and places have a position: a point's position is read from
  its net reference when it has none of its own, as most RINF points do (#170).
- Network: a deploy that changes what the network build writes rebuilds the network at the next
  refresh, also when the RINF data did not change (`SCHEMA_VERSION`, #171).
- Journeys: a rule that does not apply to the train is no longer a finding of the segment, so the
  Plans card never shows "does not apply" as a plan's reason (#172).
- Journeys: segments name their operational points and infrastructure manager
  (`from_place_label`, `to_place_label`, `infrastructure_manager_label`), and finding sentences
  name the vehicles by label; `set_by` keeps the ids (#153).
- Rules: a train with one raised pantograph and no count is checked as raising one
  (`rr:vehicleDefault`), instead of not checked, so an electric train can reach level A (#154).
- Network: the PROD network build no longer runs out of memory. It copied every parameter each
  track declares not applicable (6.5 M triples) where the rules look for a few, and held all the
  rule data at once; it now copies only those and streams the rest to TripleTrail (#136).
- Findings name a concept by its English label ("1435 mm", "GC") instead of its code ("40"),
  read from the environment's ERA vocabulary and kept between requests (#120).
- Routing: an electric-only train is no longer routed over track RINF states as not electrified
  (contact line type `contact-line-systems/40`), and a track that declares red tail lights or
  ETCS not applicable is read as such by the route search too. The network build writes these
  implied values where RINF states none, and keeps a copy in the named graph
  `http://w3id.org/rinf-routing/graph/derived`.
- Planner: the stopgap Reporter is about 3 to 10 times faster on long routes. It evaluates the
  tracks that carry the same rule data once, remembers its rules-graph lookups, and reads the
  batches of tracks side by side (#25's under-2 s target).
- Rules: the power supply cases name the systems as RINF tracks and ERATV vehicle types both
  publish them (`energy-supply-systems/AC10`, `DC30`), not an invented `rinf/AC25000` form (#125).
- Rules: a rule whose scope selects no vehicle of the train (the contact line rules for a train
  without a raised pantograph) is not applicable, not "not checked" (#115, ADR 0004). The
  combined train says so with `CombinedValue.applicable`; the train builder shows it.
- Web: a saved vehicle's note no longer goes along when it is put in a train; the planner
  refused such a train (its `Vehicle` takes no other fields).
- Rules: the power supply rule sees "not electrified" as RINF publishes it, the contact line's
  type `contact-line-systems/40` without an energy supply system: an electric-only train now
  fails there (level E) instead of unknown.
- Rules: a diesel or bi-mode train (its power supply values include "not electrified") is no
  longer failed by the power supply rule: the rule is not applicable to it, also on a track
  stated as not electrified, where a bi-mode train used to fail (#103).
- Routing network and place search: hold only the version of each RINF element valid today.
  Germany publishes its network twice (until 2026-12-31 and from 2027-01-01), and both versions
  were routed and found. Edges carry `rr:validFrom` / `rr:validUntil`, and routing uses the
  network of the journey date's validity window (one per window, no rebuild per date).
- Train combination: axle load (a number) and line categories, the rules over load capability
  records, now combine (their kind comes from the record's field); numbers are accepted for
  rules matching one of several values (track gauge).

### Added
- Rules: braking distance, ported from RINF Atlas: the distance at the train's mean braking
  deceleration from the line speed (or its maximum speed, if lower) against the track's
  maximum braking distance (`rr:brakingDistance`, evaluated by the planner only).
- Rules: raised pantographs, ported from RINF Atlas: the track's table of raised pantographs
  and their spacing per speed against the train's number of raised pantographs and the new
  pantograph spacing input, at the train's maximum speed.
- Rules: the train's maximum speed (an `rr:Input`) picks the load capabilities that apply for line
  category, axle load and the new mass per metre rule, ported from RINF Atlas.
- Planner: the candidate report: a route's findings grouped into segments with an outcome level,
  sections of line judged by their best running track (ADR 0014). Search tier 1 now also fails
  record fields with a missing value (a load capability without a line category).
- `GET /api/meta` lists the rules with the vehicle parameters each reads (type, unit, editor
  section, ERA code list with English labels), for the vehicle editor; served with an ETag.
- Rules: options the vehicle picks instead of track values (`rr:option`, ported from RINF
  Atlas): safe consist length information and the magnetic, eddy current and regenerative
  brakes, where "allowed under conditions" is unknown; `rr:noneFrom` lets a bi-mode train's
  regenerative brake pass on a track that is not electrified.
- Rules: equipment the track may require, ported from RINF Atlas: train integrity on board,
  current limitation, steady red tail lights and quiet vehicle (`rr:requires`, with
  `rr:impliedValue` for a track that declares red lights not applicable), with their cases.
  The network build copies `rr:impliedValue` paths into `net-{env}` too.
- Web: route lines have a 2 px outline in a darker shade of their level's colour over a white
  halo on the light map, so levels C and D stand out against the basemap (#68). The level
  colours are unchanged; the legend shows the outline too.
- Web: Datasets dialog, opened from the data version in the top bar. Every dataset of the
  environment as in RINF Atlas, with a routing column: micro topology published or not, routed on
  micro topology or sections of line, the quality gate's numbers, and why a dataset is not
  routable or falls back. Sort, filter, and a short explanation of how routing uses a dataset.
- Web: Trains screen, first part. Look a vehicle type up in ERATV by Type ID or link, pick one
  loaded before, or upload ERATV's XML export (RINF Atlas's lookup, following the queued
  request); each configuration becomes a vehicle kept in this browser. Parameter values follow
  once `/api/meta` describes each rule's vehicle parameter.
- Web: Plan detail. Why a plan has its level: findings as sentences grouped by segment, worst
  first, with both values, the vehicle that sets the train's value, what you can do, and links
  to the element in RINF Describe and to the rule; opening a finding marks its segment on the
  map. A Data and coverage tab lists the datasets with publication dates, the network levels
  used, sections of line, and missing data. Plans and detail share one planner answer.
- Planner: the rules evaluator ported from RINF Atlas, as the Reporter until TripleTrail's
  compatibility report: pass, fail, unknown or not checked per rule and track, with both values,
  the vehicles that set the train's value and the rule's sentence. Runs every rule test case.
- Planner: RINF Atlas's ERATV endpoints (`/api/eratv/...`): stored vehicle types, lookups at
  ERATV and XML uploads queued for Atlas's worker. See `docs/api.md`.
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
- Planner: `GET /api/datasets?env=` lists an environment's datasets with a routing column: whether
  micro topology is published, the level the dataset is routed on, the micro quality gate's
  numbers, and why a dataset is not routable or falls back to sections of line.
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
- Place search by name or code (`GET /api/places`), map clicks to the nearest operational point
  (`GET /api/places/nearest`), and snapping to micro topology or sections of line (#18).
- Router for one search tier on TripleTrail: K alternatives, via points, a rules graph per tier
  (A to E), the train as a stored profile, and the route's edges and geometry (#19).
- `POST /api/journeys`: the five search tiers at once, routes with the same operational points
  merged, plans ranked by level, handovers and length, the shortest route always shown, and
  `leg.places` with the points a leg passes (#25).
