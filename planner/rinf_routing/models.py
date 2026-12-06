"""The planner's HTTP contract.

These pydantic models are the single source of truth for the API (ADR 0008). The OpenAPI
document is generated from them, and web/src/api/types.ts is generated from the same schemas
by tsgen.py (`npm run gen:api` in web/). Change a model here, regenerate, and commit both in the same PR.

Naming follows the plan's vocabulary (docs/architecture.md, "Glossary"). Additive changes are
free; renaming or removing a field is a breaking change and needs an ADR.
"""

from __future__ import annotations

from datetime import date as date_type
from enum import StrEnum
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, PrivateAttr, field_validator

# Request bounds (#289): every list and string a client sends has a ceiling, so one request cannot
# make the planner build an unbounded query or hold an unbounded body; above it is a 422.
Short = Annotated[str, Field(max_length=200)]  # ids, labels, keys, codes
Iri = Annotated[str, Field(max_length=2000)]
Value = Annotated[str, Field(max_length=2000)]
MAX_VIA = 10
MAX_AVOID = 50
MAX_FACILITIES = 100
MAX_VEHICLES = 50  # vehicle types in one train
MAX_GROUPS = 100  # groups in one train, front to back
MAX_VALUES = 300  # values of one vehicle or train
MAX_LIST = 100  # items of one list value
MAX_DRIVERS = 200


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)


# --- Rule results and outcome levels (ADR 0004) --------------------------------------------


class RuleResult(StrEnum):
    """What one rule returns for one infrastructure element and one train."""

    PASS = "pass"  # both sides have a value and the constraint holds
    FAIL = "fail"  # both sides have a value and it does not hold (or "absent means fail")
    UNKNOWN = "unknown"  # the infrastructure has no value
    NOT_CHECKED = "not_checked"  # the train has no value
    NOT_APPLICABLE = "not_applicable"  # the rule does not concern this train (ADR 0004); never lowers a level


class RuleCategory(StrEnum):
    TECHNICAL = "technical"
    OPERATIONAL = "operational"


class Mitigation(StrEnum):
    OTHER_ROUTE = "other_route"
    SPECIAL_PERMISSION = "special_permission"  # a planning limit the IM may lift (rinf-atlas#161)
    TRACTION_CHANGE = "traction_change"
    TRANSLOADING = "transloading"
    EXCEPTIONAL_TRANSPORT = "exceptional_transport"
    REPLAN_TRAIN = "replan_train"  # shorter, slower, other stop
    COMPLETE_DATA = "complete_data"
    SPECIFIC_CHECK = "specific_check"  # values match, the IM asks for a specific check (rinf-atlas#162)


class Level(StrEnum):
    """The five outcome levels, best first. Computed, never assigned (levels.py)."""

    A = "A"  # compatible
    B = "B"  # no incompatibility found, data missing
    C = "C"  # technically compatible, operational rules not respected
    D = "D"  # not technically compatible, exceptional transport may be possible
    E = "E"  # not compatible


class NetworkLevel(StrEnum):
    MICRO = "micro"
    SECTION_OF_LINE = "sol"
    BORDER_LINK = "border"
    CONNECTOR = "connector"


# --- Trains -----------------------------------------------------------------------------


class VehicleRole(StrEnum):
    LEADING_CAB = "leading_cab"
    PANTOGRAPH_RAISED = "pantograph_raised"


class GroupKind(StrEnum):
    TRACTION = "traction"
    LOAD = "load"


class Vehicle(_Model):
    """One vehicle type: an era:VehicleType as JSON. `values` maps a rule characteristic key
    (the rr:key of a rule, e.g. "wheelSetGauge") to the vehicle's value(s)."""

    id: Short = Field(description="Client id, stable within a request")
    label: Short
    eratv: Short | None = Field(default=None, description="ERATV type id when loaded from ERATV")
    values: dict[
        Short,
        Value
        | float
        | int
        | bool
        | Annotated[list[Value], Field(max_length=MAX_LIST)]
        | Annotated[list[float], Field(max_length=MAX_LIST)],
    ] = Field(default_factory=dict, max_length=MAX_VALUES)


class VehicleGroup(_Model):
    vehicle: Short = Field(description="Vehicle.id")
    count: Annotated[int, Field(ge=1, le=200)] = 1
    kind: GroupKind = GroupKind.LOAD
    roles: list[VehicleRole] = Field(default_factory=list, max_length=10)


class Train(_Model):
    id: Short
    label: Short
    vehicles: list[Vehicle] = Field(max_length=MAX_VEHICLES)
    groups: list[VehicleGroup] = Field(max_length=MAX_GROUPS, description="Front to back")
    values: dict[Short, Value | float | int | bool] = Field(
        default_factory=dict, max_length=MAX_VALUES, description="Train-level values (e.g. maximum speed planned)"
    )


class CombinedValue(_Model):
    key: str
    value: str | float | int | bool | list[str] | list[float] | None
    set_by: list[str] = Field(default_factory=list, description="Vehicle ids that set the value")
    applicable: bool = Field(
        True, description="False when the rule's scope selects no vehicle of the train: the rule is not_applicable"
    )


class CombinedTrain(_Model):
    train: str
    values: list[CombinedValue]


# --- Places and requests ---------------------------------------------------------------


class Place(_Model):
    iri: str
    label: str
    uopid: str | None = None
    country: str | None = None
    lon: float | None = None
    lat: float | None = None


class PlaceRef(_Model):
    """An endpoint or via point: an operational point IRI, or a map position."""

    iri: Iri | None = None
    lon: float | None = Field(default=None, ge=-180, le=180)
    lat: float | None = Field(default=None, ge=-90, le=90)


class FacilityKind(StrEnum):
    TRANSLOADING = "transloading"
    TRACTION_CHANGE = "traction_change"
    GAUGE_CHANGE = "gauge_change"


class Facility(_Model):
    """A place where a handover can happen (ADR 0015): curated, or the user's own."""

    iri: Iri | None = Field(default=None, description="rr:Facility IRI; empty for a user facility")
    label: Short
    uopid: Short | None = Field(default=None, description="Primary location code of its operational point")
    place: PlaceRef | None = Field(default=None, description="The operational point, when known")
    kinds: list[FacilityKind] = Field(min_length=1, max_length=3)
    gauges: list[Iri] = Field(default_factory=list, max_length=20, description="Track gauge concept IRIs it serves")
    source: Literal["curated", "user"] = "user"


class JourneyOptions(_Model):
    accept_missing_data: bool = True
    accept_operational: bool = False
    accept_exceptional_transport: bool = False
    allow_traction_change: bool = False
    allow_transloading: bool = False
    max_handovers: Annotated[int, Field(ge=0, le=4)] = 2
    handover_at_stations: bool = Field(
        default=True, description="Allow a traction change at any station, freight terminal or border point (ADR 0015)"
    )
    max_plans: Annotated[int, Field(ge=1, le=8)] = 5


# The most trains one journey request may carry (#260): past RR_MAX_TRAINS_FULL_SEARCH they are only
# reported along the main train's routes, and above this the request is refused with a 422.
MAX_TRAINS = 8


class JourneyRequest(_Model):
    env: Literal["prod", "uat"] = Field(default="prod", description="RINF environment (ADR 0011)")
    origin: PlaceRef
    destination: PlaceRef
    via: list[PlaceRef] = Field(default_factory=list, max_length=MAX_VIA)
    avoid: list[PlaceRef] = Field(default_factory=list, max_length=MAX_AVOID)
    date: str | None = Field(
        default=None,
        pattern=r"^\d{4}-\d{2}-\d{2}$",
        description="ISO date (YYYY-MM-DD) the journey runs on, past or future; empty means today (ADR 0011)",
    )

    @field_validator("date")
    @classmethod
    def _real_date(cls, v: str | None) -> str | None:
        if v is not None:
            date_type.fromisoformat(v)  # 2026-02-30 is a ValueError: a 422
        return v

    trains: list[Train] = Field(
        min_length=1,
        max_length=MAX_TRAINS,
        description=f"trains[0] is the main train; others are alternatives. At most {MAX_TRAINS} (#260)",
    )
    options: JourneyOptions = Field(default_factory=JourneyOptions)
    facilities: list[Facility] = Field(
        default_factory=list, max_length=MAX_FACILITIES, description="The user's own facilities (ADR 0015)"
    )


# --- Plans ------------------------------------------------------------------------------


class PassCondition(_Model):
    """What a train value must be to pass the track a rule failed on (issue #138)."""

    constraint: Literal["one_of", "all_of", "at_most", "below", "at_least", "above", "equipped", "speed_at_most"] = (
        Field(
            description="one_of: any of values; all_of: every one of values; at_most/below/at_least/above: "
            "the number in values (track units); equipped: the equipment the track requires; speed_at_most: the "
            "train passes when it runs at most this speed in km/h (a load capability only at a lower speed)"
        )
    )
    values: list[str] = Field(default_factory=list, description="IRIs, choice IRIs or a number, as strings")


class Finding(_Model):
    """One rule's result on one segment. Also expressible as a sh:ValidationResult."""

    rule: str = Field(description="Rule IRI")
    key: str = Field(description="Rule characteristic key, e.g. wheelSetGauge")
    result: RuleResult
    category: RuleCategory
    derogable: bool
    mitigation: list[Mitigation] = Field(default_factory=list)
    message: str = Field(description="Plain sentence, e.g. 'The track is not electrified and ...'")
    infra_value: str | None = None
    train_value: str | None = None
    set_by: list[str] = Field(default_factory=list, description="Vehicle ids that set the train value")
    elements: list[str] = Field(default_factory=list, description="IRIs of the tracks or sections concerned")
    dataset: str | None = None
    passes_with: PassCondition | None = Field(
        default=None, description="On a fail: the train values that would pass, when the rule can say"
    )


class Suggestion(_Model):
    """A change that would raise a segment's level (issue #138, ADR 0004)."""

    rule: str = Field(description="Rule IRI")
    key: str = Field(description="The rule's key, also the vehicle parameter's (RuleInfo.vehicle)")
    kind: Literal["vehicle", "derogation", "data"] = Field(
        description="vehicle: a vehicle value that passes (passes_with), or one to enter where the train has "
        "none; derogation: a derogable technical rule; data: RINF lacks the track's value"
    )
    passes_with: PassCondition | None = None
    level: Level = Field(description="The segment's level with this finding resolved, the others unchanged")


class Segment(_Model):
    """Consecutive route elements with the same findings."""

    index: int
    from_km: float
    to_km: float
    level: Level
    network_level: NetworkLevel
    from_place: str | None = None
    from_place_label: str | None = Field(default=None, description="The operational point's name (era:opName)")
    to_place: str | None = None
    to_place_label: str | None = Field(default=None, description="The operational point's name (era:opName)")
    from_place_uopid: str | None = Field(default=None, description="The operational point's era:uopid, as published")
    to_place_uopid: str | None = Field(default=None, description="The operational point's era:uopid, as published")
    country: str | None = None
    infrastructure_manager: str | None = None
    infrastructure_manager_label: str | None = Field(default=None, description="The infrastructure manager's name")
    sections: list[str] = Field(default_factory=list, description="Section of line IRIs the segment runs over")
    line_ids: list[str] = Field(default_factory=list, description="National line numbers the segment runs over")
    elements: list[str] = Field(default_factory=list)
    findings: list[Finding] = Field(default_factory=list)
    suggestions: list[Suggestion] = Field(default_factory=list, description="Best resulting level first")


class Stop(_Model):
    """An operational point a leg passes, where a driver can change (#385)."""

    place: str = Field(description="IRI of the operational point")
    km: float = Field(description="Where the leg passes it, from the leg's start")
    sections: list[str] = Field(
        default_factory=list, description="Sections of line from the previous stop to this one, in order"
    )
    line_ids: list[str] = Field(
        default_factory=list, description="National line numbers from the previous stop to this one"
    )
    _elements: list[str] = PrivateAttr(default_factory=list)  # read by fill_sections, not sent


class Leg(_Model):
    train: str = Field(description="Train.id used on this leg")
    level: Level
    length_km: float
    est_minutes: float | None = None
    segments: list[Segment]
    places: list[str] = Field(
        default_factory=list, description="IRIs of the operational points the leg passes, in order, first to last"
    )
    stops: list[Stop] = Field(
        default_factory=list,
        description="The operational points of places with their km and the sections of line between them, "
        "so a driver cover can change drivers at any of them (#385)",
    )
    place_uopids: list[str | None] = Field(
        default_factory=list,
        description="era:uopid of each of places, in the same order (null where RINF gives none). "
        "An operational point's IRI does not contain its UOPID in most countries.",
    )
    geometry: dict | None = Field(default=None, description="GeoJSON LineString or MultiLineString")


class HandoverKind(StrEnum):
    TRACTION_CHANGE = "traction_change"
    TRANSLOADING = "transloading"
    CHANGE_OF_TRAINS = "change_of_trains"


class Handover(_Model):
    place: Place
    kind: HandoverKind
    after_leg: int
    from_train: str | None = Field(default=None, description="Train.id before the handover")
    to_train: str | None = Field(default=None, description="Train.id after the handover")
    facility: str | None = Field(default=None, description="Facility IRI or label used, if any")
    cost_km: float | None = Field(default=None, description="Planning weight added by the handover (km-equivalent)")


class LevelCount(_Model):
    level: Level
    count: int


class ConstraintCost(_Model):
    """What the via and avoid places cost a plan (#155): the best route without them."""

    level: Level = Field(description="Level of the best route without via and avoid places")
    length_km: float = Field(description="Its length")
    message: str


class Change(_Model):
    """What differs from today along a plan for another date (#294)."""

    kind: Literal["new", "changed", "closed"] = Field(
        description="new: not valid today in any version; changed: another version is valid today and a rule "
        "reads another value or gives another result; closed: on today's shortest route, not valid on the date"
    )
    element: str = Field(description="The track or section of line on the plan's date (closed: today's)")
    today_element: str | None = Field(default=None, description="changed: the version valid today")
    leg: int | None = Field(default=None, description="Index of the plan's leg; none for closed")
    segment: int | None = Field(default=None, description="Segment.index within the leg; none for closed")
    key: str | None = Field(default=None, description="changed: the rule's key")
    value: str | None = Field(default=None, description="changed: the infrastructure value on the date")
    today_value: str | None = Field(default=None, description="changed: the infrastructure value today")
    result: str | None = Field(default=None, description="changed: the rule's result on the date")
    today_result: str | None = Field(default=None, description="changed: the rule's result today")
    valid_from: str | None = Field(default=None, description="First day the element is valid (inclusive)")
    valid_until: str | None = Field(default=None, description="closed: last day the element is valid (inclusive)")


class Plan(_Model):
    id: str
    rank: int
    level: Level
    is_shortest: bool = Field(description="The unconstrained shortest route, always included as reference")
    tier: int = Field(ge=1, le=5, description="Search tier that found it (ADR 0004)")
    length_km: float
    est_minutes: float | None = None
    countries: list[str] = Field(default_factory=list)
    legs: list[Leg]
    handovers: list[Handover] = Field(default_factory=list)
    finding_counts: list[LevelCount] = Field(default_factory=list)
    network_levels: list[NetworkLevel] = Field(default_factory=list)
    constraint_cost: ConstraintCost | None = Field(
        default=None,
        description="Set when the request's via or avoid places make this plan worse than the best without them",
    )
    changes: list[Change] = Field(
        default_factory=list,
        description="For a date other than today: what along the plan is new or changed since today (#294)",
    )


class DatasetUsed(_Model):
    graph: str
    label: str
    published: str | None = None


class JourneyResponse(_Model):
    request_id: str
    date: str | None = Field(
        default=None, description="The date (YYYY-MM-DD) the plans were computed for: the request's, else today (UTC)"
    )
    plans: list[Plan]
    datasets: list[DatasetUsed] = Field(
        default_factory=list,
        description="The RINF datasets the plans pass through, with ERA's publication date where RINF Atlas records it",
    )
    diagnosis_available: bool = Field(
        default=False, description="True when no plan reaches the requested level; call /api/journeys/diagnose"
    )
    timings_ms: dict[str, float] = Field(default_factory=dict)
    closed_today: list[Change] = Field(
        default_factory=list,
        description="For a date other than today: elements of today's shortest route that are not valid on the "
        "date (#294)",
    )
    trains_not_searched: list[str] = Field(
        default_factory=list,
        description="Ids of the trains past the cap on full searches (RR_MAX_TRAINS_FULL_SEARCH, #260): their "
        "plans are the main train's candidate routes reported for them, not routes of their own",
    )


# --- Vehicle alternatives (POST /api/journeys/compare, #160) ------------------------------


class CompareRequest(JourneyRequest):
    trains: list[Train] = Field(min_length=1, max_length=5, description="The trains to compare, up to 5")

    @field_validator("trains")
    @classmethod
    def _distinct_ids(cls, v: list[Train]) -> list[Train]:
        if len({t.id for t in v}) != len(v):
            raise ValueError("each train needs its own id")
        return v


class CompareTrain(_Model):
    train: str = Field(description="Train.id")
    level: Level | None = Field(description="The best plan's level; null when no route was found")
    plan: Plan | None = Field(default=None, description="The train's best plan (rank 1 of its search)")
    diagnosis_available: bool = Field(
        default=False, description="True when no plan reaches the accepted level; diagnose with this train first"
    )


class CompareRule(_Model):
    rule: str = Field(description="Rule IRI")
    key: str = Field(description="Rule characteristic key; the web names it from RuleInfo")
    results: dict[str, RuleResult] = Field(
        description="Per Train.id, the rule's worst result on that train's best plan (pass when it found nothing)"
    )


class CompareResponse(_Model):
    request_id: str
    trains: list[CompareTrain] = Field(description="In the order of the request")
    rules: list[CompareRule] = Field(
        description="Only the rules whose result differs between the trains, in rules order of first appearance"
    )
    timings_ms: dict[str, float] = Field(default_factory=dict)


# --- Diagnosis (POST /api/journeys/diagnose, ADR 0014; stopgap until tripletrail#945) ------


class DiagnosisKind(StrEnum):
    CONNECTED = "connected"  # a route reaches the accepted level: nothing to explain
    NOT_CONNECTED = "not-connected"  # no track joins the two places at all, whatever the train
    CUT_BY_RULE = "cut-by-rule"  # the network joins them, but rules leave out the joining edges
    CUT_BY_AVOID = "cut-by-avoid"  # the avoided places or tracks leave no way (#155)
    CUT_BY_VIA = "cut-by-via"  # no way through the via points, but one without them (#155)


class Cut(_Model):
    """One rule cutting the network at one or more places."""

    rule: str = Field(description="Rule IRI")
    key: str
    result: RuleResult
    category: RuleCategory
    derogable: bool
    message: str = Field(description="The rule's sentence for the first cut edge, with both values")
    places: list[Place] = Field(description="Operational points on the origin's side of the cut edges")
    elements: list[str] = Field(default_factory=list, description="Tracks or sections the rule leaves out")
    edges: int = Field(description="How many cut edges this rule leaves out")
    geometry: dict | None = Field(
        default=None, description="GeoJSON LineString or MultiLineString of the cut edges (rr:geom)"
    )


class Diagnosis(_Model):
    kind: DiagnosisKind
    tier: int = Field(ge=1, le=5, description="Search tier diagnosed: the one the options accept (ADR 0004)")
    message: str
    rule: str | None = Field(default=None, description="Key of the rule that leaves out the most cut edges")
    frontier: list[Place] = Field(
        default_factory=list, description="Where the origin's network ends: the points of every cut"
    )
    cuts: list[Cut] = Field(default_factory=list, description="Grouped by rule, most cut edges first")
    datasets: list[DatasetUsed] = Field(
        default_factory=list, description="not-connected: the datasets of the origin and of the destination"
    )
    origin_area: dict | None = Field(
        default=None,
        description="cut-by-rule and not-connected: GeoJSON outline (concave hull on a 5 km grid, "
        "usually a Polygon) of the network the origin reaches under the tier's rules (any train when not "
        "connected)",
    )
    destination_area: dict | None = Field(
        default=None, description="The same outline for the network joined to the destination"
    )
    leg: int = Field(default=0, description="With via points: the leg (from 0) that is cut")
    timings_ms: dict[str, float] = Field(default_factory=dict)


# --- ERATV (ported from RINF Atlas; field names kept in Atlas's camelCase) ----------------


class EratvInfo(_Model):
    lookup: bool = Field(description="Whether types can be looked up in ERATV here (else upload the XML export)")
    stored: int = Field(description="Types stored from ERATV (uploads not counted)")
    ready: bool = Field(description="The worker has loaded the ERATV vocabulary")
    source: str


class EratvTypeItem(_Model):
    typeId: str
    name: str | None = None
    category: str | None = None
    manufacturer: str | None = None
    fetchedAt: str | None = None


class EratvType(_Model):
    typeId: str
    summary: dict[str, Any] = Field(default_factory=dict, description="The type's values, converted for the editor")
    unmapped: list[Any] = Field(default_factory=list, description="ERATV values that were not converted")
    coverage: float | None = None
    ttl: str | None = Field(default=None, description="The type as Turtle (ERA ontology)")
    fetchedAt: str | None = None
    convertedAt: str | None = None
    source: str | None = Field(default=None, description="eratv, or upload (a file a user sent: not trusted)")
    url: str


class EratvRequest(_Model):
    id: str | None = Field(description="Lookup id; null when the type was already stored")
    typeId: str | None = None
    status: str | None = Field(default=None, description="queued, running, done or failed")
    reason: str | None = None
    message: str | None = None
    requestedAt: str | None = None
    finishedAt: str | None = None


# --- Datasets ---------------------------------------------------------------------------


class DatasetRouting(_Model):
    """Whether routing works on a dataset, from the last network build (ADR 0009)."""

    micro_published: bool = Field(
        description="The dataset publishes micro topology (linear elements and net relations)"
    )
    level: NetworkLevel | None = Field(default=None, description="The level the dataset is routed on: micro or sol")
    routable: bool
    reason: str | None = Field(
        default=None, description="Why the dataset is not routable, or why it falls back to sections of line"
    )
    placed_points: int | None = Field(
        default=None, description="Quality gate: operational points placed on micro topology"
    )
    micro_share: float | None = Field(
        default=None, description="Quality gate: share of sample pairs routable on micro topology"
    )
    sol_share: float | None = Field(default=None, description="Quality gate: share routable on sections of line")


class DatasetInfo(_Model):
    graph: str
    title: str | None = None
    provider: str | None = Field(default=None, description="Infrastructure manager publishing the dataset")
    country: str | None = None
    published: str | None = Field(default=None, description="ERA's modification date of the dataset")
    status: str | None = Field(
        default=None, description="RINF Atlas's processing status: loaded, loading, pending, failed"
    )
    triples: int | None = None
    sections_of_line: int = 0
    sections_with_tracks: int = 0
    operational_points: int = 0
    routing: DatasetRouting


class NetworkLevelsRequest(_Model):
    """The Network view (#158): the routed network in a bounding box, coloured by a train's level."""

    env: Literal["prod", "uat"] = Field(default="prod", description="RINF environment (ADR 0011)")
    date: str | None = Field(
        default=None,
        pattern=r"^\d{4}-\d{2}-\d{2}$",
        description="ISO date (YYYY-MM-DD) of the network; empty means today",
    )

    @field_validator("date")
    @classmethod
    def _real_date(cls, v: str | None) -> str | None:
        if v is not None:
            date_type.fromisoformat(v)
        return v

    bbox: list[float] = Field(min_length=4, max_length=4, description="[west, south, east, north] in degrees (WGS 84)")

    @field_validator("bbox")
    @classmethod
    def _real_bbox(cls, v: list[float]) -> list[float]:
        w, s, e, n = v
        if not (-180 <= w < e <= 180 and -90 <= s < n <= 90):
            raise ValueError("bbox must be [west, south, east, north] with west < east and south < north, in degrees")
        return v

    train: Train | None = Field(default=None, description="The train the levels are for; without one, no levels")
    limit: int = Field(default=20_000, ge=1, le=20_000, description="Most edges returned; more sets truncated")


class EdgeGeometry(_Model):
    type: Literal["LineString"] = "LineString"
    coordinates: list[list[float]] = Field(description="[longitude, latitude] pairs")


class EdgeProperties(_Model):
    track: str | None = Field(
        default=None, description="The RINF track behind the edge; none for a section of line without running tracks"
    )
    network: str = Field(description="micro or sol: the topology the edge belongs to (ADR 0009)")
    level: Level | None = Field(
        default=None,
        description="The train's level on the track as the search tiers see it; none without a track or a train",
    )


class EdgeFeature(_Model):
    type: Literal["Feature"] = "Feature"
    id: str = Field(description="rr:edgeId")
    geometry: EdgeGeometry
    properties: EdgeProperties


class NetworkLevels(_Model):
    """GeoJSON FeatureCollection, worst level first so the best track of a section draws on top."""

    type: Literal["FeatureCollection"] = "FeatureCollection"
    env: str
    date: str
    truncated: bool = Field(description="More edges meet the bbox than limit: zoom in")
    levels: dict[str, int] = Field(description="Features per level A to E, and none")
    features: list[EdgeFeature]


class ChangeDate(_Model):
    date: str = Field(description="YYYY-MM-DD: the first day the change applies")
    starts: int = Field(description="RINF entities (tracks, points, elements, ...) valid from that day")
    ends: int = Field(description="RINF entities no longer valid from that day (their last day was the day before)")


class ChangeDates(_Model):
    env: str
    from_date: str = Field(alias="from", description="First date covered (default today, UTC)")
    until: str = Field(description="Last date covered")
    dates: list[ChangeDate]


class NetworkEdgeRequest(_Model):
    """One edge of the Network view, explained for a train (#222)."""

    env: Literal["prod", "uat"] = Field(default="prod", description="RINF environment (ADR 0011)")
    date: str | None = Field(
        default=None,
        pattern=r"^\d{4}-\d{2}-\d{2}$",
        description="ISO date (YYYY-MM-DD) of the network; empty means today",
    )

    @field_validator("date")
    @classmethod
    def _real_date(cls, v: str | None) -> str | None:
        if v is not None:
            date_type.fromisoformat(v)
        return v

    id: str = Field(
        min_length=1, max_length=500, description="The edge's id: EdgeFeature.id from POST /api/network/levels"
    )
    train: Train


class NetworkEdge(_Model):
    id: str
    level: Level | None = Field(description="The level of a plan's segment over this edge alone; none without a track")
    track: str | None = Field(default=None, description="The RINF track behind the edge")
    findings: list[Finding] = Field(
        description="The issues, as a plan's segment shows them (fail, unknown, not checked)"
    )


class DatasetList(_Model):
    env: str
    network_built_at: str | None = None
    network_data_version: str | None = None
    datasets: list[DatasetInfo]


# --- Meta -------------------------------------------------------------------------------


class ParamValue(_Model):
    """One value a vehicle parameter can take (a concept of the ERA code list)."""

    iri: str
    label: str
    none: bool = Field(default=False, description="The rule's compat:noneValue: 'runs where the track has none'")
    without: bool = Field(default=False, description="The 'without' choice (no ETCS installed)")
    without_label: str | None = None


class VehicleParam(_Model):
    """One field of the vehicle editor: a value a rule reads from the vehicle."""

    key: str = Field(description="Key in Vehicle.values (the rule's rr:key)")
    path: str = Field(description="The ERA vehicle property the value comes from (last step of compat:vehiclePath)")
    label: str
    datatype: Literal["concept", "decimal", "integer", "boolean", "string"]
    unit: str | None = Field(default=None, description="Display symbol, e.g. m, t, A")
    era_factor: float | None = Field(
        default=None,
        description="Multiply the ERA property's value (ERATV) by this to get the value in `unit` "
        "(axle load: kg to t, 0.001); none when the units are the same (compat:factor, #143)",
    )
    multiple: bool = Field(description="The vehicle may list several values")
    values: list[ParamValue] = Field(default_factory=list, description="For concepts: the code list, English labels")
    comment: str | None = Field(default=None, description="The ERA property's rdfs:comment")
    group: str = Field(description="Editor section, e.g. Gauge and dimensions, Energy, Signalling")
    scope: str | None = Field(
        default=None, description="Meta.inputs only: the vehicles whose values make the train's (rr:scope)"
    )
    order: int | None = Field(default=None, description="Meta.inputs only: rr:order, lowest first")
    combine_by: Literal["sum", "max", "min", "intersection", "union", "all", "spacing"] = Field(
        description="How the vehicles' values make the train's (rr:combineBy, else what the constraint "
        "implies): also which of several values one vehicle states counts, e.g. max for the "
        "largest of an ERATV record's nested values"
    )


class RuleInfo(_Model):
    iri: str
    key: str
    label: str
    category: RuleCategory
    derogable: bool
    scope: str | None = None
    mitigation: list[Mitigation] = Field(default_factory=list)
    help: str | None = None
    order: int | None = Field(default=None, description="rr:order: position in the vehicle editor, lowest first")
    vehicle: list[VehicleParam] = Field(
        default_factory=list, description="The vehicle values the rule reads; empty: no vehicle input"
    )
    estimate_without: str | None = Field(
        default=None,
        description="rr:estimateWithout: the key of another rule the vehicle needs a value for too, else this "
        "rule's result is an estimate (axle load without mass per metre); the editor warns with estimate_note",
    )
    estimate_note: str | None = None


class Environment(_Model):
    id: str
    label: str
    data_version: str | None = None
    rebuilding: bool = Field(
        default=False,
        description="The routing network is not built yet, or not from the data TripleTrail holds now: a rebuild is "
        "due or running (#299), so answers may be slow or from the previous data for a while (#411)",
    )
    describe_url: str | None = Field(
        default=None,
        description="RINF Describe's base URL for this environment, to link an element's page; none when not configured",
    )
    routebook_url: str | None = Field(
        default=None,
        description="RINF Routebook's base URL (RR_ROUTEBOOK_URL), for the plan detail's \"Open in Routebook\" link; "
        "none when not configured, and the link is hidden",
    )


class Limits(_Model):
    """What this instance offers (#361): a demo sets less than the full service."""

    max_handovers: int = Field(description="The most handovers a journey may ask for (options.max_handovers)")
    compare_trains: int = Field(description="The most trains /api/journeys/compare takes")
    drivers: bool = Field(description="Whether /api/drivers/cover answers")
    exports: bool = Field(description="Whether the web app offers its downloads (plans, reports)")


class Meta(_Model):
    version: str = Field(description="The planner's release version")
    api_version: str = Field(
        description="The version of this API's contract (docs/api.md, Stability): stable endpoints change "
        "only additively within a major version"
    )
    limits: Limits | None = Field(None, description="What this instance offers (#361)")
    demo: bool = Field(default=False, description="A public demo instance on public RINF data (RR_DEMO, #411)")
    environments: list[Environment]
    rules: list[RuleInfo]
    inputs: list[VehicleParam] = Field(
        default_factory=list,
        description="Train inputs (rr:Input) that no rule's vehicle list holds, in rr:order: braked mass, "
        "braked mass percentage, brake position, service (#349). A choice lists its rr:option values.",
    )


class ErrorBody(_Model):
    """An error answer. ``reason`` is set on the errors a client should tell apart (docs/api.md, Errors)."""

    detail: str
    reason: Literal["busy", "tripletrail", "not_built", "rate_limited"] | None = None


class Health(_Model):
    status: Literal["ok", "degraded"]
    tripletrail: bool


class RejectedBuild(_Model):
    """A network build the build guard rejected as clearly worse than the network in use (#431)."""

    data_version: str
    schema_version: int | None = None
    started_at: str | None = None
    reasons: list[str] = Field(default_factory=list, description="Why it was rejected")
    latest: bool = Field(
        description="Rejected after the network in use was built: the network is older than the "
        "data (rr_network_build_rejected is 1)"
    )


class NetworkReady(_Model):
    env: str
    built: bool = Field(description="A routing network is built for this environment")
    data_version: str | None = None
    schema_version: int | None = Field(None, description="The build's SCHEMA_VERSION")
    current_schema: bool = Field(False, description="Built by this planner's SCHEMA_VERSION; else a rebuild is due")
    built_at: str | None = None
    build_seconds: float | None = None
    up_to_date: bool | None = Field(
        None,
        description="Only with ?fresh=true: built by this planner's SCHEMA_VERSION from the data "
        "TripleTrail holds now; false while a rebuild is due or running",
    )
    last_rejected: RejectedBuild | None = Field(
        None, description="The last build the build guard rejected, if any (#431); the network in use is the one above"
    )


class Ready(_Model):
    """GET /readyz (#288): ready when TripleTrail answers and every environment has a network."""

    status: Literal["ready", "not_ready"]
    version: str
    tripletrail: bool
    networks: list[NetworkReady] = Field(default_factory=list)


# --- Drivers (ADR 0016) -----------------------------------------------------------------
# Personal data: browser only, sent for one analysis, never stored, logged or linked.


class VehicleCompetence(_Model):
    vehicle: Short | None = Field(default=None, description="Vehicle.id from the user's vehicles")
    eratv: Short | None = Field(default=None, description="ERATV type id")
    series: Short | None = Field(default=None, description="Free text, matched against Vehicle.label")
    valid_until: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")


class RouteKnowledge(_Model):
    kind: Literal["section", "line", "between"]
    section: Iri | None = Field(default=None, description="sectionOfLine IRI (kind section)")
    line_id: Short | None = Field(default=None, description="National line number (kind line)")
    country: Short | None = Field(default=None, description="ISO 3166 alpha-2 (kind line)")
    from_op: Iri | None = Field(default=None, description="Operational point IRI (kind between)")
    to_op: Iri | None = Field(default=None, description="Operational point IRI (kind between)")
    valid_until: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")


class SystemCompetence(_Model):
    system: Iri = Field(description="Train protection or signalling system IRI (an option of the rule's values)")
    valid_until: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")


class LanguageSkill(_Model):
    lang: Short = Field(description="ISO 639-1")
    level: Literal["A1", "A2", "B1", "B2", "C1", "C2", "native"]


class Driver(_Model):
    id: Short
    code: Short
    name: Short | None = None
    category: Literal["A", "B"] = "B"
    pool: Short | None = None
    vehicles: list[VehicleCompetence] = Field(default_factory=list, max_length=200)
    routes: list[RouteKnowledge] = Field(default_factory=list, max_length=2000)
    systems: list[SystemCompetence] = Field(default_factory=list, max_length=50)
    languages: list[LanguageSkill] = Field(default_factory=list, max_length=20)


class CoverRequest(_Model):
    env: Literal["prod", "uat"] = "prod"
    date: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    plan: Plan
    trains: list[Train] = Field(min_length=1, max_length=MAX_TRAINS)
    drivers: list[Driver] = Field(max_length=MAX_DRIVERS)
    detail: Literal["stretches", "runs"] = Field(
        "stretches",
        description="stretches: every driver's coverage per stretch (parts) and every gap stretch (gaps), as "
        "before; runs: only the grouped runs and gap_runs, a fraction of the size with many drivers (#428)",
    )


class Stretch(_Model):
    from_place: str
    to_place: str
    length_km: float
    sections: list[str] = Field(default_factory=list)
    line_ids: list[str] = Field(default_factory=list)
    im: str | None = None
    language: str | None = None


DriverReason = Literal["route_knowledge", "vehicle", "system", "language", "category", "expired"]


class StretchCoverage(_Model):
    stretch: int
    ok: bool
    reasons: list[DriverReason] = Field(default_factory=list)


class CoverageRun(_Model):
    """Consecutive stretches with the same answer for one driver (#428)."""

    from_stretch: int = Field(description="Index of the first stretch in the leg's stretches")
    to_stretch: int = Field(description="Index of the last stretch, inclusive")
    ok: bool
    reasons: list[DriverReason] = Field(default_factory=list)


class DriverCoverage(_Model):
    driver: str
    parts: list[StretchCoverage] = Field(description="Per stretch; empty when the request asked for detail=runs")
    runs: list[CoverageRun] = Field(
        default_factory=list, description="parts grouped where ok and reasons stay the same"
    )


class CoverPart(_Model):
    driver: str
    from_place: str
    to_place: str


class GapRun(_Model):
    """Consecutive stretches nobody can take (#428): one gap from a point to a point."""

    from_stretch: int
    to_stretch: int = Field(description="Inclusive")
    from_place: str
    to_place: str
    length_km: float


class LegCover(_Model):
    leg: int
    required_vehicle: str | None = None
    stretches: list[Stretch]
    coverage: list[DriverCoverage]
    cover: list[CoverPart]
    gaps: list[Stretch] = Field(
        default_factory=list, description="Every stretch nobody can take; empty when the request asked for detail=runs"
    )
    gap_runs: list[GapRun] = Field(default_factory=list, description="gaps grouped where they follow each other")


class CoverResponse(_Model):
    legs: list[LegCover]
