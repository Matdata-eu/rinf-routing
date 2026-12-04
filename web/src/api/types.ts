// Generated from the planner's pydantic models (planner/rinf_routing/models.py).
// Do not edit: run `npm run gen:api` in web/ (ADR 0008).

export interface DatasetUsed {
  graph: string;
  label: string;
  published?: string | null;
}

export interface Environment {
  id: string;
  label: string;
  data_version?: string | null;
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

/** One rule's result on one segment. Also expressible as a sh:ValidationResult. */
export interface Finding {
  /** Rule IRI */
  rule: string;
  /** Rule characteristic key, e.g. trackGauge */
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
}

export type GroupKind = "traction" | "load";

export interface HTTPValidationError {
  detail?: ValidationError[];
}

export interface Handover {
  place: Place;
  kind: HandoverKind;
  after_leg: number;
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
  max_plans?: number;
}

export interface JourneyRequest {
  /** RINF environment (ADR 0011) */
  env?: "prod" | "uat";
  origin: PlaceRef;
  destination: PlaceRef;
  via?: PlaceRef[];
  avoid?: PlaceRef[];
  /** ISO date the journey runs on, past or future; empty means today (ADR 0011) */
  date?: string | null;
  /** trains[0] is the main train; others are alternatives */
  trains: Train[];
  options?: JourneyOptions;
}

export interface JourneyResponse {
  request_id: string;
  plans: Plan[];
  datasets?: DatasetUsed[];
  /** True when no plan reaches the requested level; call /api/journeys/diagnose */
  diagnosis_available?: boolean;
  timings_ms?: Record<string, number>;
}

export interface Leg {
  /** Train.id used on this leg */
  train: string;
  level: Level;
  length_km: number;
  est_minutes?: number | null;
  segments: Segment[];
  /** GeoJSON LineString or MultiLineString */
  geometry?: Record<string, unknown> | null;
}

/** The five outcome levels, best first. Computed, never assigned (levels.py). */
export type Level = "A" | "B" | "C" | "D" | "E";

export interface LevelCount {
  level: Level;
  count: number;
}

export interface Meta {
  version: string;
  environments: Environment[];
  rules: RuleInfo[];
}

export type Mitigation = "other_route" | "traction_change" | "transloading" | "exceptional_transport" | "replan_train" | "complete_data";

export type NetworkLevel = "micro" | "sol" | "border" | "connector";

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
  to_place?: string | null;
  country?: string | null;
  infrastructure_manager?: string | null;
  elements?: string[];
  findings?: Finding[];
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

export interface VehicleGroup {
  /** Vehicle.id */
  vehicle: string;
  count?: number;
  kind?: GroupKind;
  roles?: VehicleRole[];
}

export type VehicleRole = "leading_cab" | "pantograph_raised";
