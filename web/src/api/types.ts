// Generated from the planner's pydantic models (planner/rinf_routing/models.py).
// Do not edit: run `npm run gen:api` in web/ (ADR 0008).

/** What differs from today along a plan for another date (#294). */
export interface Change {
  /** new: not valid today in any version; changed: another version is valid today and a rule reads another value or gives another result; closed: on today's shortest route, not valid on the date */
  kind: "new" | "changed" | "closed";
  /** The track or section of line on the plan's date (closed: today's) */
  element: string;
  /** changed: the version valid today */
  today_element?: string | null;
  /** Index of the plan's leg; none for closed */
  leg?: number | null;
  /** Segment.index within the leg; none for closed */
  segment?: number | null;
  /** changed: the rule's key */
  key?: string | null;
  /** changed: the infrastructure value on the date */
  value?: string | null;
  /** changed: the infrastructure value today */
  today_value?: string | null;
  /** changed: the rule's result on the date */
  result?: string | null;
  /** changed: the rule's result today */
  today_result?: string | null;
  /** First day the element is valid (inclusive) */
  valid_from?: string | null;
  /** closed: last day the element is valid (inclusive) */
  valid_until?: string | null;
}

export interface ChangeDate {
  /** YYYY-MM-DD: the first day the change applies */
  date: string;
  /** RINF entities (tracks, points, elements, ...) valid from that day */
  starts: number;
  /** RINF entities no longer valid from that day (their last day was the day before) */
  ends: number;
}

export interface ChangeDates {
  env: string;
  /** First date covered (default today, UTC) */
  from: string;
  /** Last date covered */
  until: string;
  dates: ChangeDate[];
}

export interface CombinedTrain {
  train: string;
  values: CombinedValue[];
}

export interface CombinedValue {
  key: string;
  value: string | number | boolean | string[] | number[] | null;
  /** Vehicle ids that set the value */
  set_by?: string[];
  /** False when the rule's scope selects no vehicle of the train: the rule is not_applicable */
  applicable?: boolean;
}

export interface CompareRequest {
  /** RINF environment (ADR 0011) */
  env?: "prod" | "uat";
  origin: PlaceRef;
  destination: PlaceRef;
  via?: PlaceRef[];
  avoid?: PlaceRef[];
  /** ISO date (YYYY-MM-DD) the journey runs on, past or future; empty means today (ADR 0011) */
  date?: string | null;
  /** The trains to compare, up to 5 */
  trains: Train[];
  options?: JourneyOptions;
  /** The user's own facilities (ADR 0015) */
  facilities?: Facility[];
}

export interface CompareResponse {
  request_id: string;
  /** In the order of the request */
  trains: CompareTrain[];
  /** Only the rules whose result differs between the trains, in rules order of first appearance */
  rules: CompareRule[];
  timings_ms?: Record<string, number>;
}

export interface CompareRule {
  /** Rule IRI */
  rule: string;
  /** Rule characteristic key; the web names it from RuleInfo */
  key: string;
  /** Per Train.id, the rule's worst result on that train's best plan (pass when it found nothing) */
  results: Record<string, RuleResult>;
}

export interface CompareTrain {
  /** Train.id */
  train: string;
  /** The best plan's level; null when no route was found */
  level: Level | null;
  /** The train's best plan (rank 1 of its search) */
  plan?: Plan | null;
  /** True when no plan reaches the accepted level; diagnose with this train first */
  diagnosis_available?: boolean;
}

/** What the via and avoid places cost a plan (#155): the best route without them. */
export interface ConstraintCost {
  /** Level of the best route without via and avoid places */
  level: Level;
  /** Its length */
  length_km: number;
  message: string;
}

export interface CoverPart {
  driver: string;
  from_place: string;
  to_place: string;
}

export interface CoverRequest {
  env?: "prod" | "uat";
  date?: string | null;
  plan: Plan;
  trains: Train[];
  drivers: Driver[];
  /** stretches: every driver's coverage per stretch (parts) and every gap stretch (gaps), as before; runs: only the grouped runs and gap_runs, a fraction of the size with many drivers (#428) */
  detail?: "stretches" | "runs";
}

export interface CoverResponse {
  legs: LegCover[];
}

/** Consecutive stretches with the same answer for one driver (#428). */
export interface CoverageRun {
  /** Index of the first stretch in the leg's stretches */
  from_stretch: number;
  /** Index of the last stretch, inclusive */
  to_stretch: number;
  ok: boolean;
  reasons?: ("route_knowledge" | "vehicle" | "system" | "language" | "category" | "expired")[];
}

/** One rule cutting the network at one or more places. */
export interface Cut {
  /** Rule IRI */
  rule: string;
  key: string;
  result: RuleResult;
  category: RuleCategory;
  derogable: boolean;
  /** The rule's sentence for the first cut edge, with both values */
  message: string;
  /** Operational points on the origin's side of the cut edges */
  places: Place[];
  /** Tracks or sections the rule leaves out */
  elements?: string[];
  /** How many cut edges this rule leaves out */
  edges: number;
  /** GeoJSON LineString or MultiLineString of the cut edges (rr:geom) */
  geometry?: Record<string, unknown> | null;
}

export interface DatasetInfo {
  graph: string;
  title?: string | null;
  /** Infrastructure manager publishing the dataset */
  provider?: string | null;
  country?: string | null;
  /** ERA's modification date of the dataset */
  published?: string | null;
  /** RINF Atlas's processing status: loaded, loading, pending, failed */
  status?: string | null;
  triples?: number | null;
  sections_of_line?: number;
  sections_with_tracks?: number;
  operational_points?: number;
  routing: DatasetRouting;
}

export interface DatasetList {
  env: string;
  network_built_at?: string | null;
  network_data_version?: string | null;
  datasets: DatasetInfo[];
}

/** Whether routing works on a dataset, from the last network build (ADR 0009). */
export interface DatasetRouting {
  /** The dataset publishes micro topology (linear elements and net relations) */
  micro_published: boolean;
  /** The level the dataset is routed on: micro or sol */
  level?: NetworkLevel | null;
  routable: boolean;
  /** Why the dataset is not routable, or why it falls back to sections of line */
  reason?: string | null;
  /** Quality gate: operational points placed on micro topology */
  placed_points?: number | null;
  /** Quality gate: share of sample pairs routable on micro topology */
  micro_share?: number | null;
  /** Quality gate: share routable on sections of line */
  sol_share?: number | null;
}

export interface DatasetUsed {
  graph: string;
  label: string;
  published?: string | null;
}

export interface Diagnosis {
  kind: DiagnosisKind;
  /** Search tier diagnosed: the one the options accept (ADR 0004) */
  tier: number;
  message: string;
  /** Key of the rule that leaves out the most cut edges */
  rule?: string | null;
  /** Where the origin's network ends: the points of every cut */
  frontier?: Place[];
  /** Grouped by rule, most cut edges first */
  cuts?: Cut[];
  /** not-connected: the datasets of the origin and of the destination */
  datasets?: DatasetUsed[];
  /** cut-by-rule and not-connected: GeoJSON outline (concave hull on a 5 km grid, usually a Polygon) of the network the origin reaches under the tier's rules (any train when not connected) */
  origin_area?: Record<string, unknown> | null;
  /** The same outline for the network joined to the destination */
  destination_area?: Record<string, unknown> | null;
  /** With via points: the leg (from 0) that is cut */
  leg?: number;
  timings_ms?: Record<string, number>;
}

export type DiagnosisKind = "connected" | "not-connected" | "cut-by-rule" | "cut-by-avoid" | "cut-by-via";

export interface Driver {
  id: string;
  code: string;
  name?: string | null;
  category?: "A" | "B";
  pool?: string | null;
  vehicles?: VehicleCompetence[];
  routes?: RouteKnowledge[];
  systems?: SystemCompetence[];
  languages?: LanguageSkill[];
}

export interface DriverCoverage {
  driver: string;
  /** Per stretch; empty when the request asked for detail=runs */
  parts: StretchCoverage[];
  /** parts grouped where ok and reasons stay the same */
  runs?: CoverageRun[];
}

export interface EdgeFeature {
  type?: "Feature";
  /** rr:edgeId */
  id: string;
  geometry: EdgeGeometry;
  properties: EdgeProperties;
}

export interface EdgeGeometry {
  type?: "LineString";
  /** [longitude, latitude] pairs */
  coordinates: number[][];
}

export interface EdgeProperties {
  /** The RINF track behind the edge; none for a section of line without running tracks */
  track?: string | null;
  /** micro or sol: the topology the edge belongs to (ADR 0009) */
  network: string;
  /** The train's level on the track as the search tiers see it; none without a track or a train */
  level?: Level | null;
}

export interface Environment {
  id: string;
  label: string;
  data_version?: string | null;
  /** The routing network is not built yet, or not from the data TripleTrail holds now: a rebuild is due or running (#299), so answers may be slow or from the previous data for a while (#411) */
  rebuilding?: boolean;
  /** RINF Describe's base URL for this environment, to link an element's page; none when not configured */
  describe_url?: string | null;
  /** RINF Routebook's base URL (RR_ROUTEBOOK_URL), for the plan detail's "Open in Routebook" link; none when not configured, and the link is hidden */
  routebook_url?: string | null;
}

export interface EratvInfo {
  /** Whether types can be looked up in ERATV here (else upload the XML export) */
  lookup: boolean;
  /** Types stored from ERATV (uploads not counted) */
  stored: number;
  /** The worker has loaded the ERATV vocabulary */
  ready: boolean;
  source: string;
}

export interface EratvRequest {
  /** Lookup id; null when the type was already stored */
  id: string | null;
  typeId?: string | null;
  /** queued, running, done or failed */
  status?: string | null;
  reason?: string | null;
  message?: string | null;
  requestedAt?: string | null;
  finishedAt?: string | null;
}

export interface EratvType {
  typeId: string;
  /** The type's values, converted for the editor */
  summary?: Record<string, unknown>;
  /** ERATV values that were not converted */
  unmapped?: unknown[];
  coverage?: number | null;
  /** The type as Turtle (ERA ontology) */
  ttl?: string | null;
  fetchedAt?: string | null;
  convertedAt?: string | null;
  /** eratv, or upload (a file a user sent: not trusted) */
  source?: string | null;
  url: string;
}

export interface EratvTypeItem {
  typeId: string;
  name?: string | null;
  category?: string | null;
  manufacturer?: string | null;
  fetchedAt?: string | null;
}

/** An error answer. ``reason`` is set on the errors a client should tell apart (docs/api.md, Errors). */
export interface ErrorBody {
  detail: string;
  reason?: "busy" | "tripletrail" | "not_built" | "rate_limited" | null;
}

/** A place where a handover can happen (ADR 0015): curated, or the user's own. */
export interface Facility {
  /** rr:Facility IRI; empty for a user facility */
  iri?: string | null;
  label: string;
  /** Primary location code of its operational point */
  uopid?: string | null;
  /** The operational point, when known */
  place?: PlaceRef | null;
  kinds: FacilityKind[];
  /** Track gauge concept IRIs it serves */
  gauges?: string[];
  source?: "curated" | "user";
}

export type FacilityKind = "transloading" | "traction_change" | "gauge_change";

/** One rule's result on one segment. Also expressible as a sh:ValidationResult. */
export interface Finding {
  /** Rule IRI */
  rule: string;
  /** Rule characteristic key, e.g. wheelSetGauge */
  key: string;
  result: RuleResult;
  category: RuleCategory;
  derogable: boolean;
  mitigation?: Mitigation[];
  /** Plain sentence, e.g. 'The track is not electrified and ...' */
  message: string;
  infra_value?: string | null;
  train_value?: string | null;
  /** Vehicle ids that set the train value */
  set_by?: string[];
  /** IRIs of the tracks or sections concerned */
  elements?: string[];
  dataset?: string | null;
  /** On a fail: the train values that would pass, when the rule can say */
  passes_with?: PassCondition | null;
}

/** Consecutive stretches nobody can take (#428): one gap from a point to a point. */
export interface GapRun {
  from_stretch: number;
  /** Inclusive */
  to_stretch: number;
  from_place: string;
  to_place: string;
  length_km: number;
}

export type GroupKind = "traction" | "load";

export interface HTTPValidationError {
  detail?: ValidationError[];
}

export interface Handover {
  place: Place;
  kind: HandoverKind;
  after_leg: number;
  /** Train.id before the handover */
  from_train?: string | null;
  /** Train.id after the handover */
  to_train?: string | null;
  /** Facility IRI or label used, if any */
  facility?: string | null;
  /** Planning weight added by the handover (km-equivalent) */
  cost_km?: number | null;
}

export type HandoverKind = "traction_change" | "transloading" | "change_of_trains";

export interface Health {
  status: "ok" | "degraded";
  tripletrail: boolean;
}

export interface JourneyOptions {
  accept_missing_data?: boolean;
  accept_operational?: boolean;
  accept_exceptional_transport?: boolean;
  allow_traction_change?: boolean;
  allow_transloading?: boolean;
  max_handovers?: number;
  /** Allow a traction change at any station, freight terminal or border point (ADR 0015) */
  handover_at_stations?: boolean;
  max_plans?: number;
}

export interface JourneyRequest {
  /** RINF environment (ADR 0011) */
  env?: "prod" | "uat";
  origin: PlaceRef;
  destination: PlaceRef;
  via?: PlaceRef[];
  avoid?: PlaceRef[];
  /** ISO date (YYYY-MM-DD) the journey runs on, past or future; empty means today (ADR 0011) */
  date?: string | null;
  /** trains[0] is the main train; others are alternatives. At most 8 (#260) */
  trains: Train[];
  options?: JourneyOptions;
  /** The user's own facilities (ADR 0015) */
  facilities?: Facility[];
}

export interface JourneyResponse {
  request_id: string;
  /** The date (YYYY-MM-DD) the plans were computed for: the request's, else today (UTC) */
  date?: string | null;
  plans: Plan[];
  /** The RINF datasets the plans pass through, with ERA's publication date where RINF Atlas records it */
  datasets?: DatasetUsed[];
  /** True when no plan reaches the requested level; call /api/journeys/diagnose */
  diagnosis_available?: boolean;
  timings_ms?: Record<string, number>;
  /** For a date other than today: elements of today's shortest route that are not valid on the date (#294) */
  closed_today?: Change[];
  /** Ids of the trains past the cap on full searches (RR_MAX_TRAINS_FULL_SEARCH, #260): their plans are the main train's candidate routes reported for them, not routes of their own */
  trains_not_searched?: string[];
}

export interface LanguageSkill {
  /** ISO 639-1 */
  lang: string;
  level: "A1" | "A2" | "B1" | "B2" | "C1" | "C2" | "native";
}

export interface Leg {
  /** Train.id used on this leg */
  train: string;
  level: Level;
  length_km: number;
  est_minutes?: number | null;
  segments: Segment[];
  /** IRIs of the operational points the leg passes, in order, first to last */
  places?: string[];
  /** The operational points of places with their km and the sections of line between them, so a driver cover can change drivers at any of them (#385) */
  stops?: Stop[];
  /** era:uopid of each of places, in the same order (null where RINF gives none). An operational point's IRI does not contain its UOPID in most countries. */
  place_uopids?: (string | null)[];
  /** GeoJSON LineString or MultiLineString */
  geometry?: Record<string, unknown> | null;
}

export interface LegCover {
  leg: number;
  required_vehicle?: string | null;
  stretches: Stretch[];
  coverage: DriverCoverage[];
  cover: CoverPart[];
  /** Every stretch nobody can take; empty when the request asked for detail=runs */
  gaps?: Stretch[];
  /** gaps grouped where they follow each other */
  gap_runs?: GapRun[];
}

/** The five outcome levels, best first. Computed, never assigned (levels.py). */
export type Level = "A" | "B" | "C" | "D" | "E";

export interface LevelCount {
  level: Level;
  count: number;
}

/** What this instance offers (#361): a demo sets less than the full service. */
export interface Limits {
  /** The most handovers a journey may ask for (options.max_handovers) */
  max_handovers: number;
  /** The most trains /api/journeys/compare takes */
  compare_trains: number;
  /** Whether /api/drivers/cover answers */
  drivers: boolean;
  /** Whether the web app offers its downloads (plans, reports) */
  exports: boolean;
}

export interface Meta {
  /** The planner's release version */
  version: string;
  /** The version of this API's contract (docs/api.md, Stability): stable endpoints change only additively within a major version */
  api_version: string;
  /** What this instance offers (#361) */
  limits?: Limits | null;
  /** A public demo instance on public RINF data (RR_DEMO, #411) */
  demo?: boolean;
  environments: Environment[];
  rules: RuleInfo[];
  /** Train inputs (rr:Input) that no rule's vehicle list holds, in rr:order: braked mass, braked mass percentage, brake position, service (#349). A choice lists its rr:option values. */
  inputs?: VehicleParam[];
}

export type Mitigation = "other_route" | "special_permission" | "traction_change" | "transloading" | "exceptional_transport" | "replan_train" | "complete_data" | "specific_check";

export interface NetworkEdge {
  id: string;
  /** The level of a plan's segment over this edge alone; none without a track */
  level: Level | null;
  /** The RINF track behind the edge */
  track?: string | null;
  /** The issues, as a plan's segment shows them (fail, unknown, not checked) */
  findings: Finding[];
}

/** One edge of the Network view, explained for a train (#222). */
export interface NetworkEdgeRequest {
  /** RINF environment (ADR 0011) */
  env?: "prod" | "uat";
  /** ISO date (YYYY-MM-DD) of the network; empty means today */
  date?: string | null;
  /** The edge's id: EdgeFeature.id from POST /api/network/levels */
  id: string;
  train: Train;
}

export type NetworkLevel = "micro" | "sol" | "border" | "connector";

/** GeoJSON FeatureCollection, worst level first so the best track of a section draws on top. */
export interface NetworkLevels {
  type?: "FeatureCollection";
  env: string;
  date: string;
  /** More edges meet the bbox than limit: zoom in */
  truncated: boolean;
  /** Features per level A to E, and none */
  levels: Record<string, number>;
  features: EdgeFeature[];
}

/** The Network view (#158): the routed network in a bounding box, coloured by a train's level. */
export interface NetworkLevelsRequest {
  /** RINF environment (ADR 0011) */
  env?: "prod" | "uat";
  /** ISO date (YYYY-MM-DD) of the network; empty means today */
  date?: string | null;
  /** [west, south, east, north] in degrees (WGS 84) */
  bbox: number[];
  /** The train the levels are for; without one, no levels */
  train?: Train | null;
  /** Most edges returned; more sets truncated */
  limit?: number;
}

export interface NetworkReady {
  env: string;
  /** A routing network is built for this environment */
  built: boolean;
  data_version?: string | null;
  /** The build's SCHEMA_VERSION */
  schema_version?: number | null;
  /** Built by this planner's SCHEMA_VERSION; else a rebuild is due */
  current_schema?: boolean;
  built_at?: string | null;
  build_seconds?: number | null;
  /** Only with ?fresh=true: built by this planner's SCHEMA_VERSION from the data TripleTrail holds now; false while a rebuild is due or running */
  up_to_date?: boolean | null;
  /** The last build the build guard rejected, if any (#431); the network in use is the one above */
  last_rejected?: RejectedBuild | null;
}

/** One value a vehicle parameter can take (a concept of the ERA code list). */
export interface ParamValue {
  iri: string;
  label: string;
  /** The rule's compat:noneValue: 'runs where the track has none' */
  none?: boolean;
  /** The 'without' choice (no ETCS installed) */
  without?: boolean;
  without_label?: string | null;
}

/** What a train value must be to pass the track a rule failed on (issue #138). */
export interface PassCondition {
  /** one_of: any of values; all_of: every one of values; at_most/below/at_least/above: the number in values (track units); equipped: the equipment the track requires; speed_at_most: the train passes when it runs at most this speed in km/h (a load capability only at a lower speed) */
  constraint: "one_of" | "all_of" | "at_most" | "below" | "at_least" | "above" | "equipped" | "speed_at_most";
  /** IRIs, choice IRIs or a number, as strings */
  values?: string[];
}

export interface Place {
  iri: string;
  label: string;
  uopid?: string | null;
  country?: string | null;
  lon?: number | null;
  lat?: number | null;
}

/** An endpoint or via point: an operational point IRI, or a map position. */
export interface PlaceRef {
  iri?: string | null;
  lon?: number | null;
  lat?: number | null;
}

export interface Plan {
  id: string;
  rank: number;
  level: Level;
  /** The unconstrained shortest route, always included as reference */
  is_shortest: boolean;
  /** Search tier that found it (ADR 0004) */
  tier: number;
  length_km: number;
  est_minutes?: number | null;
  countries?: string[];
  legs: Leg[];
  handovers?: Handover[];
  finding_counts?: LevelCount[];
  network_levels?: NetworkLevel[];
  /** Set when the request's via or avoid places make this plan worse than the best without them */
  constraint_cost?: ConstraintCost | null;
  /** For a date other than today: what along the plan is new or changed since today (#294) */
  changes?: Change[];
}

/** GET /readyz (#288): ready when TripleTrail answers and every environment has a network. */
export interface Ready {
  status: "ready" | "not_ready";
  version: string;
  tripletrail: boolean;
  networks?: NetworkReady[];
}

/** A network build the build guard rejected as clearly worse than the network in use (#431). */
export interface RejectedBuild {
  data_version: string;
  schema_version?: number | null;
  started_at?: string | null;
  /** Why it was rejected */
  reasons?: string[];
  /** Rejected after the network in use was built: the network is older than the data (rr_network_build_rejected is 1) */
  latest: boolean;
}

export interface RouteKnowledge {
  kind: "section" | "line" | "between";
  /** sectionOfLine IRI (kind section) */
  section?: string | null;
  /** National line number (kind line) */
  line_id?: string | null;
  /** ISO 3166 alpha-2 (kind line) */
  country?: string | null;
  /** Operational point IRI (kind between) */
  from_op?: string | null;
  /** Operational point IRI (kind between) */
  to_op?: string | null;
  valid_until?: string | null;
}

export type RuleCategory = "technical" | "operational";

export interface RuleInfo {
  iri: string;
  key: string;
  label: string;
  category: RuleCategory;
  derogable: boolean;
  scope?: string | null;
  mitigation?: Mitigation[];
  help?: string | null;
  /** rr:order: position in the vehicle editor, lowest first */
  order?: number | null;
  /** The vehicle values the rule reads; empty: no vehicle input */
  vehicle?: VehicleParam[];
  /** rr:estimateWithout: the key of another rule the vehicle needs a value for too, else this rule's result is an estimate (axle load without mass per metre); the editor warns with estimate_note */
  estimate_without?: string | null;
  estimate_note?: string | null;
}

/** What one rule returns for one infrastructure element and one train. */
export type RuleResult = "pass" | "fail" | "unknown" | "not_checked" | "not_applicable";

/** Consecutive route elements with the same findings. */
export interface Segment {
  index: number;
  from_km: number;
  to_km: number;
  level: Level;
  network_level: NetworkLevel;
  from_place?: string | null;
  /** The operational point's name (era:opName) */
  from_place_label?: string | null;
  to_place?: string | null;
  /** The operational point's name (era:opName) */
  to_place_label?: string | null;
  /** The operational point's era:uopid, as published */
  from_place_uopid?: string | null;
  /** The operational point's era:uopid, as published */
  to_place_uopid?: string | null;
  country?: string | null;
  infrastructure_manager?: string | null;
  /** The infrastructure manager's name */
  infrastructure_manager_label?: string | null;
  /** Section of line IRIs the segment runs over */
  sections?: string[];
  /** National line numbers the segment runs over */
  line_ids?: string[];
  elements?: string[];
  findings?: Finding[];
  /** Best resulting level first */
  suggestions?: Suggestion[];
}

/** An operational point a leg passes, where a driver can change (#385). */
export interface Stop {
  /** IRI of the operational point */
  place: string;
  /** Where the leg passes it, from the leg's start */
  km: number;
  /** Sections of line from the previous stop to this one, in order */
  sections?: string[];
  /** National line numbers from the previous stop to this one */
  line_ids?: string[];
}

export interface Stretch {
  from_place: string;
  to_place: string;
  length_km: number;
  sections?: string[];
  line_ids?: string[];
  im?: string | null;
  language?: string | null;
}

export interface StretchCoverage {
  stretch: number;
  ok: boolean;
  reasons?: ("route_knowledge" | "vehicle" | "system" | "language" | "category" | "expired")[];
}

/** A change that would raise a segment's level (issue #138, ADR 0004). */
export interface Suggestion {
  /** Rule IRI */
  rule: string;
  /** The rule's key, also the vehicle parameter's (RuleInfo.vehicle) */
  key: string;
  /** vehicle: a vehicle value that passes (passes_with), or one to enter where the train has none; derogation: a derogable technical rule; data: RINF lacks the track's value */
  kind: "vehicle" | "derogation" | "data";
  passes_with?: PassCondition | null;
  /** The segment's level with this finding resolved, the others unchanged */
  level: Level;
}

export interface SystemCompetence {
  /** Train protection or signalling system IRI (an option of the rule's values) */
  system: string;
  valid_until?: string | null;
}

export interface Train {
  id: string;
  label: string;
  vehicles: Vehicle[];
  /** Front to back */
  groups: VehicleGroup[];
  /** Train-level values (e.g. maximum speed planned) */
  values?: Record<string, string | number | boolean>;
}

export interface ValidationError {
  loc: (string | number)[];
  msg: string;
  type: string;
  input?: unknown;
  ctx?: Record<string, unknown>;
}

/** One vehicle type: an era:VehicleType as JSON. `values` maps a rule characteristic key (the rr:key of a rule, e.g. "wheelSetGauge") to the vehicle's value(s). */
export interface Vehicle {
  /** Client id, stable within a request */
  id: string;
  label: string;
  /** ERATV type id when loaded from ERATV */
  eratv?: string | null;
  values?: Record<string, string | number | boolean | string[] | number[]>;
}

export interface VehicleCompetence {
  /** Vehicle.id from the user's vehicles */
  vehicle?: string | null;
  /** ERATV type id */
  eratv?: string | null;
  /** Free text, matched against Vehicle.label */
  series?: string | null;
  valid_until?: string | null;
}

export interface VehicleGroup {
  /** Vehicle.id */
  vehicle: string;
  count?: number;
  kind?: GroupKind;
  roles?: VehicleRole[];
}

/** One field of the vehicle editor: a value a rule reads from the vehicle. */
export interface VehicleParam {
  /** Key in Vehicle.values (the rule's rr:key) */
  key: string;
  /** The ERA vehicle property the value comes from (last step of compat:vehiclePath) */
  path: string;
  label: string;
  datatype: "concept" | "decimal" | "integer" | "boolean" | "string";
  /** Display symbol, e.g. m, t, A */
  unit?: string | null;
  /** Multiply the ERA property's value (ERATV) by this to get the value in `unit` (axle load: kg to t, 0.001); none when the units are the same (compat:factor, #143) */
  era_factor?: number | null;
  /** The vehicle may list several values */
  multiple: boolean;
  /** For concepts: the code list, English labels */
  values?: ParamValue[];
  /** The ERA property's rdfs:comment */
  comment?: string | null;
  /** Editor section, e.g. Gauge and dimensions, Energy, Signalling */
  group: string;
  /** Meta.inputs only: the vehicles whose values make the train's (rr:scope) */
  scope?: string | null;
  /** Meta.inputs only: rr:order, lowest first */
  order?: number | null;
  /** How the vehicles' values make the train's (rr:combineBy, else what the constraint implies): also which of several values one vehicle states counts, e.g. max for the largest of an ERATV record's nested values */
  combine_by: "sum" | "max" | "min" | "intersection" | "union" | "all" | "spacing";
}

export type VehicleRole = "leading_cab" | "pantograph_raised";
