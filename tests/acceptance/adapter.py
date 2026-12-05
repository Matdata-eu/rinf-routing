"""Translate acceptance scenarios into planner requests, and planner answers into plain facts.

This is the only file that knows the shape of the planner API (planner/rinf_routing/models.py,
ADR 0008). When the models change, change this file and nothing else.

Scenarios name Fixtureland places by uopid (FXA, FXU2, ...) and real places by name; trains
by their id in trains.yaml.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

FX = "http://example.org/fixtureland/"
FIXTURE_VEHICLES = Path(__file__).resolve().parents[1] / "fixtures" / "fixtureland" / "vehicles.json"

# Scenario option names -> JourneyOptions fields.
OPTIONS = {
    "allowTransloading": "allow_transloading",
    "allowTractionChange": "allow_traction_change",
    "maxHandovers": "max_handovers",
    "acceptMissingData": "accept_missing_data",
    "acceptOperational": "accept_operational",
    "acceptExceptionalTransport": "accept_exceptional_transport",
}


@dataclass
class Finding:
    rule: str  # the rule's rr:key
    result: str  # pass | fail | unknown | not_checked | not_applicable
    message: str
    category: str | None = None  # technical | operational
    derogable: bool | None = None
    at: tuple[str, str] | None = None  # (from, to) of the segment, as uopid or label
    element: str | None = None
    dataset: str | None = None
    mitigation: list[str] = field(default_factory=list)
    passes_with: dict | None = None  # {constraint, values}: the train values that would pass


@dataclass
class Suggestion:
    """A change that would raise a segment's level (segment.suggestions, #138)."""

    rule: str  # the rule's rr:key
    kind: str  # vehicle | derogation | data
    level: str  # the segment's level with this finding resolved
    at: tuple[str, str] | None = None
    passes_with: dict | None = None


@dataclass
class Plan:
    level: str
    reference: bool  # the unconstrained shortest route
    length_km: float
    route: list[str]  # places passed, in order (FX uopids for Fixtureland)
    legs: list[dict] = field(default_factory=list)  # {train, route, length_km}
    handovers: list[dict] = field(default_factory=list)  # {at, kind}
    findings: list[Finding] = field(default_factory=list)
    network_levels: set[str] = field(default_factory=set)
    countries: set[str] = field(default_factory=set)
    suggestions: list[str] = field(default_factory=list)  # the findings' mitigations
    segment_suggestions: list[Suggestion] = field(default_factory=list)


@dataclass
class Answer:
    plans: list[Plan]
    diagnosis: dict | None
    raw: dict
    cover: dict | None = None  # /api/drivers/cover for the best plan (ADR 0016)
    privacy: dict = field(default_factory=dict)  # {"errors": [response texts], "logs": text or None}
    other: dict = field(default_factory=dict)  # answers to variants of the request, by check name


def fx_iri(code: str) -> str:
    return f"{FX}op-{code[2:]}"


def short(place: str | dict | None) -> str | None:
    """A place IRI or Place as the scenarios write it: FXA for Fixtureland, else the label."""
    if place is None:
        return None
    if isinstance(place, dict):
        if place.get("iri", "").startswith(FX + "op-"):
            return "FX" + place["iri"][len(FX) + 3 :]
        return place.get("label") or place.get("uopid") or place.get("iri")
    if place.startswith(FX + "op-"):
        return "FX" + place[len(FX) + 3 :]
    return place


# Inline vehicle values in trains.yaml, by short name, as the planner's Vehicle.values (rule keys,
# ERA concept IRIs). Energy codes as RINF and ERATV publish them (#125).
CONCEPTS = "http://data.europa.eu/949/concepts/"
INLINE = {
    "gauge": ("wheelSetGauge", {"1435": "nominal-track-gauges/30", "1520": "nominal-track-gauges/40"}),
    "energy": (
        "energySupplySystem",
        {"AC25": "energy-supply-systems/AC10", "AC15": "energy-supply-systems/AC20",
         "DC30": "energy-supply-systems/DC30", "DC15": "energy-supply-systems/DC40",
         "none": "contact-line-systems/40"},
    ),
    "gauging": ("gaugingProfile", {"GA": "gaugings/10", "GB": "gaugings/20", "GC": "gaugings/30"}),
}


def inline_values(ref: dict) -> dict:
    """trains.yaml's short inline values (gauge: "1435", energy: [AC15, ...], length: 19) as
    Vehicle.values; any other key is passed as it is."""
    out = {}
    for k, v in ref.items():
        if k == "label":
            continue
        if k == "length":
            out["trainLength"] = float(v)
        elif k in INLINE:
            key, codes = INLINE[k]
            out[key] = [CONCEPTS + codes[str(x)] for x in (v if isinstance(v, list) else [v])]
        else:
            out[k] = v
    return out


def vehicle(ref, data: str, n: int) -> dict:
    if isinstance(ref, str):
        if data == "fixture":
            return json.loads(FIXTURE_VEHICLES.read_text())[ref]
        return {"id": ref, "label": ref, "eratv": ref}
    return {"id": f"v{n}", "label": ref.get("label", f"v{n}"), "values": inline_values(ref)}


def train(train_id: str, trains: dict, data: str) -> dict:
    vehicles, groups = {}, []
    for n, g in enumerate(trains[train_id]["groups"]):
        v = vehicle(g["vehicle"], data, n)
        vehicles[v["id"]] = v
        groups.append(
            {
                "vehicle": v["id"],
                "count": g.get("count", 1),
                "kind": g.get("role", "load"),
                "roles": (["leading_cab"] if g.get("cab") else [])
                + (["pantograph_raised"] if g.get("pantograph") else []),
            }
        )
    return {
        "id": train_id,
        "label": train_id,
        "vehicles": list(vehicles.values()),
        "groups": groups,
        # Whole-train values the user enters (ERA has no vehicle type property for them).
        "values": dict(trains[train_id].get("values", {})),
    }


def drivers(entries: list[dict], resolve=None) -> list[dict]:
    """Scenario drivers in the planner's Driver shape (ADR 0016). Short form:
    ``{code, name?, category?, vehicles: [vehicle ids], routes: [[from, to], ...],
    systems: [train protection IRIs], languages: [lang or "lang:level"]}``; a route is known
    between two places of the leg."""

    def iri(value: str) -> str:
        return fx_iri(value) if value.startswith("FX") else (resolve(value) if resolve else value)

    out = []
    for d in entries:
        out.append(
            {
                "id": d["code"],
                "code": d["code"],
                **({"name": d["name"]} if d.get("name") else {}),
                "category": d.get("category", "B"),
                "vehicles": [{"vehicle": v} for v in d.get("vehicles", [])],
                "routes": [{"kind": "between", "from_op": iri(a), "to_op": iri(b)} for a, b in d.get("routes", [])],
                "systems": [{"system": x} for x in d.get("systems", [])],
                "languages": [
                    {"lang": x.split(":")[0], "level": x.split(":")[1] if ":" in x else "native"}
                    for x in d.get("languages", [])
                ],
            }
        )
    return out


def cover_request(body: dict, plan: dict, driver_list: list[dict]) -> dict:
    """The /api/drivers/cover body for one plan of a journey request."""
    out = {"plan": plan, "trains": body["trains"], "drivers": driver_list}
    for k in ("env", "date"):
        if body.get(k):
            out[k] = body[k]
    return out


def endpoint(req: dict) -> str:
    """Where a scenario's request goes: ``mode: matrix`` compares its trains (#160, #306)."""
    return "/api/journeys/compare" if req.get("mode") == "matrix" else "/api/journeys"


def to_request(req: dict, trains: dict, data: str, resolve=None) -> dict:
    """resolve(name) -> IRI, for real places; Fixtureland places need none."""

    def place(value: str) -> dict:
        if value.startswith("FX"):
            return {"iri": fx_iri(value)}
        return {"iri": resolve(value) if resolve else value}

    ids = req.get("trains") or [req["train"], *req.get("alternatives", [])]
    body = {
        "origin": place(req["origin"]),
        "destination": place(req["destination"]),
        "via": [place(v) for v in req.get("via", [])],
        "trains": [train(i, trains, data) for i in ids],
        "options": {OPTIONS.get(k, k): v for k, v in req.get("options", {}).items()},
    }
    if req.get("date"):
        body["date"] = req["date"]
    if data == "rinf-uat":
        body["env"] = "uat"
    return body


def from_response(body: dict, diagnosis: dict | None = None) -> Answer:
    plans = []
    for p in body.get("plans", []):
        route: list[str] = []
        findings: list[Finding] = []
        seg_suggestions: list[Suggestion] = []
        legs = []
        for leg in p.get("legs", []):
            leg_route: list[str] = []
            for seg in leg.get("segments", []):
                a, b = short(seg.get("from_place")), short(seg.get("to_place"))
                for x in (a, b):
                    if x and (not leg_route or leg_route[-1] != x):
                        leg_route.append(x)
                for f in seg.get("findings", []):
                    findings.append(
                        Finding(
                            rule=f.get("key") or f["rule"].rsplit("#", 1)[-1],
                            result=f["result"],
                            message=f.get("message", ""),
                            category=f.get("category"),
                            derogable=f.get("derogable"),
                            at=(a, b) if a and b else None,
                            element=(f.get("elements") or [None])[0],
                            dataset=f.get("dataset"),
                            mitigation=f.get("mitigation", []),
                            passes_with=f.get("passes_with"),
                        )
                    )
                for g in seg.get("suggestions", []):
                    seg_suggestions.append(
                        Suggestion(
                            rule=g.get("key") or g["rule"].rsplit("#", 1)[-1],
                            kind=g["kind"],
                            level=g["level"],
                            at=(a, b) if a and b else None,
                            passes_with=g.get("passes_with"),
                        )
                    )
            if leg.get("places"):  # the points the leg passes, segments merged or not
                leg_route = [short(x) for x in leg["places"]]
            legs.append({"train": leg.get("train"), "route": leg_route, "length_km": leg.get("length_km", 0)})
            for x in leg_route:
                if not route or route[-1] != x:
                    route.append(x)
        plans.append(
            Plan(
                level=p["level"],
                reference=bool(p.get("is_shortest")),
                length_km=p.get("length_km", 0),
                route=route,
                legs=legs,
                handovers=[{"at": short(h["place"]), "kind": h.get("kind")} for h in p.get("handovers", [])],
                findings=findings,
                network_levels=set(p.get("network_levels", [])),
                countries=set(p.get("countries", [])),
                suggestions=sorted({m for f in findings for m in f.mitigation}),
                segment_suggestions=seg_suggestions,
            )
        )
    if "rules" in body and isinstance(body.get("trains"), list):  # a CompareResponse
        body = {**body, "matrix": {t["train"]: t["level"] for t in body["trains"]}}
    return Answer(plans=plans, diagnosis=diagnosis, raw=body)
