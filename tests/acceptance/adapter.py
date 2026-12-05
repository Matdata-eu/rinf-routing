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


@dataclass
class Plan:
    level: str
    reference: bool  # the unconstrained shortest route
    length_km: float
    route: list[str]  # places passed, in order (FX uopids for Fixtureland)
    legs: list[dict] = field(default_factory=list)  # {train, route}
    handovers: list[dict] = field(default_factory=list)  # {at, kind}
    findings: list[Finding] = field(default_factory=list)
    network_levels: set[str] = field(default_factory=set)
    countries: set[str] = field(default_factory=set)
    suggestions: list[str] = field(default_factory=list)


@dataclass
class Answer:
    plans: list[Plan]
    diagnosis: dict | None
    raw: dict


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


def vehicle(ref, data: str, n: int) -> dict:
    if isinstance(ref, str):
        if data == "fixture":
            return json.loads(FIXTURE_VEHICLES.read_text())[ref]
        return {"id": ref, "label": ref, "eratv": ref}
    values = {k: v for k, v in ref.items() if k != "label"}
    return {"id": f"v{n}", "label": ref.get("label", f"v{n}"), "values": values}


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
                        )
                    )
            if leg.get("places"):  # the points the leg passes, segments merged or not
                leg_route = [short(x) for x in leg["places"]]
            legs.append({"train": leg.get("train"), "route": leg_route})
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
            )
        )
    return Answer(plans=plans, diagnosis=diagnosis, raw=body)
