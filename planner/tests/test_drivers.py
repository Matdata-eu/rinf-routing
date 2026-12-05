"""Driver cover (ADR 0016, issue #233): stretches, reasons, the greedy cover, privacy."""

from __future__ import annotations

import logging
from datetime import date
from pathlib import Path

from fastapi.testclient import TestClient

from rinf_routing import drivers, im_languages
from rinf_routing.im_languages import Required
from rinf_routing.models import CoverRequest, Level, NetworkLevel, Plan

ROOT = Path(__file__).resolve().parents[2]
OP = "http://x/op-"
SOL = "http://x/sol-"
IM = "http://x/im"
E25 = "http://data.europa.eu/949/concepts/etcs-levels/20"
TODAY = date(2026, 12, 5)
_BY_IM = {IM: Required(("en",))}
_BY_COUNTRY = {"DEU": Required(("de",)), "BEL": Required(("de", "fr", "nl"))}


def LANGS(im: str | None, country: str | None) -> Required | None:
    return _BY_IM.get(im or "") or _BY_COUNTRY.get(country or "")


def segment(i: int, a: str, b: str, km0: float, km1: float, line: str, **kw) -> dict:
    return {
        "index": i,
        "from_km": km0,
        "to_km": km1,
        "level": "A",
        "network_level": "micro",
        "from_place": OP + a,
        "to_place": OP + b,
        "country": kw.get("country", "XXX"),
        "infrastructure_manager": kw.get("im", IM),
        "sections": [SOL + a + b],
        "line_ids": [line],
    }


def plan(*segs: dict, places: list[str]) -> dict:
    return {
        "id": "p",
        "rank": 1,
        "level": "A",
        "is_shortest": False,
        "tier": 2,
        "length_km": segs[-1]["to_km"],
        "legs": [
            {"train": "t", "level": "A", "length_km": segs[-1]["to_km"], "segments": list(segs), "places": places}
        ],
    }


TRAIN = {
    "id": "t",
    "label": "Freight",
    "vehicles": [
        {"id": "loco-e25", "label": "Electric locomotive 25 kV", "values": {"etcsLevel": [E25]}},
        {"id": "wagon", "label": "Wagon"},
    ],
    "groups": [
        {"vehicle": "loco-e25", "kind": "traction", "roles": ["leading_cab"]},
        {"vehicle": "wagon", "count": 10},
    ],
}


def driver(id: str, **kw) -> dict:
    return {
        "id": id,
        "code": id.upper(),
        "vehicles": kw.get("vehicles", [{"vehicle": "loco-e25"}]),
        "routes": kw.get("routes", []),
        "systems": kw.get("systems", [{"system": E25}]),
        "languages": kw.get("languages", [{"lang": "en", "level": "B2"}]),
        **({"category": kw["category"]} if "category" in kw else {}),
    }


def between(a: str, b: str, until: str | None = None) -> dict:
    return {"kind": "between", "from_op": OP + a, "to_op": OP + b, "valid_until": until}


FX13 = plan(
    segment(0, "A", "B", 0, 10, "1"),
    segment(1, "B", "G", 10, 25, "1"),
    segment(2, "G", "F", 25, 40, "2"),
    places=[OP + x for x in "ABGF"],
)


def request(*ds: dict, p: dict = FX13, day: str | None = None) -> CoverRequest:
    return CoverRequest.model_validate({"plan": p, "trains": [TRAIN], "drivers": list(ds), "date": day})


def test_route_knowledge_ends_where_the_cover_changes_driver():
    """FX-13: Ann knows A to G, Bo G to F, Cy knows both but not the electric locomotive."""
    req = request(
        driver("ann", routes=[between("A", "G")]),
        driver("bo", routes=[between("G", "F")]),
        driver("cy", vehicles=[{"vehicle": "loco-diesel"}], routes=[between("A", "G"), between("G", "F")]),
    )
    (leg,) = drivers.cover(req, LANGS, TODAY).legs
    assert leg.required_vehicle == "loco-e25"
    # the first two segments are on different sections, so three stretches
    assert [(s.from_place[-1], s.to_place[-1], s.length_km) for s in leg.stretches] == [
        ("A", "B", 10),
        ("B", "G", 15),
        ("G", "F", 15),
    ]
    assert [(c.driver, c.from_place[-1], c.to_place[-1]) for c in leg.cover] == [("ann", "A", "G"), ("bo", "G", "F")]
    assert leg.gaps == []
    cy = next(c for c in leg.coverage if c.driver == "cy")
    assert all(not p.ok and p.reasons == ["vehicle"] for p in cy.parts)
    bo = next(c for c in leg.coverage if c.driver == "bo")
    assert [p.reasons for p in bo.parts] == [["route_knowledge"], ["route_knowledge"], []]


def test_knowledge_by_section_and_by_national_line_in_its_country():
    sections = {"kind": "section", "section": SOL + "AB"}
    lines = {"kind": "line", "line_id": "1", "country": "DE"}
    p = plan(
        segment(0, "A", "B", 0, 10, "1", country="DEU", im="http://x/db"),
        segment(1, "B", "G", 10, 25, "1", country="DEU", im="http://x/db"),
        places=[OP + x for x in "ABG"],
    )
    req = request(
        driver("s", routes=[sections], languages=[{"lang": "de", "level": "B1"}]),
        driver("l", routes=[lines], languages=[{"lang": "de", "level": "native"}]),
        driver(
            "fr", routes=[{"kind": "line", "line_id": "1", "country": "FR"}], languages=[{"lang": "de", "level": "C1"}]
        ),
        driver("en", routes=[lines]),
        p=p,
    )
    (leg,) = drivers.cover(req, LANGS, TODAY).legs
    assert [s.language for s in leg.stretches] == ["de", "de"]  # Germany's default
    ok = {c.driver: [p.ok for p in c.parts] for c in leg.coverage}
    assert ok == {"s": [True, False], "l": [True, True], "fr": [False, False], "en": [False, False]}
    reasons = {c.driver: c.parts[0].reasons for c in leg.coverage}
    assert reasons["fr"] == ["route_knowledge"] and reasons["en"] == ["language"]
    assert [c.driver for c in leg.cover] == ["l"]


def test_expired_competences_category_systems_and_language_level():
    late = "2026-01-31"
    req = request(
        driver("old-route", routes=[between("A", "F", late)]),
        driver("old-loco", vehicles=[{"vehicle": "loco-e25", "valid_until": late}], routes=[between("A", "F")]),
        driver("shunter", category="A", routes=[between("A", "F")]),
        driver("no-etcs", systems=[], routes=[between("A", "F")]),
        driver("a2", languages=[{"lang": "en", "level": "A2"}], routes=[between("A", "F")]),
        driver("series", vehicles=[{"series": "electric LOCOMOTIVE"}], routes=[between("A", "F")]),
    )
    (leg,) = drivers.cover(req, LANGS, TODAY).legs
    first = {c.driver: c.parts[0].reasons for c in leg.coverage}
    assert first == {
        "old-route": ["expired"],
        "old-loco": ["expired"],
        "shunter": ["category"],
        "no-etcs": ["system"],
        "a2": ["language"],
        "series": [],
    }
    assert [c.driver for c in leg.cover] == ["series"]
    # on an earlier date the expired competences still hold
    again = drivers.cover(request(*req.model_dump()["drivers"][:2], day="2026-01-01"), LANGS, TODAY)
    assert all(p.ok for c in again.legs[0].coverage for p in c.parts)


def test_a_stretch_nobody_can_take_is_a_gap_and_the_cover_resumes_after_it():
    req = request(
        driver("ann", routes=[between("A", "B")]),
        driver("bo", routes=[between("G", "F")]),
    )
    (leg,) = drivers.cover(req, LANGS, TODAY).legs
    assert [(g.from_place[-1], g.to_place[-1]) for g in leg.gaps] == [("B", "G")]
    assert [(c.driver, c.from_place[-1], c.to_place[-1]) for c in leg.cover] == [("ann", "A", "B"), ("bo", "G", "F")]


def test_segments_on_the_same_section_merge_into_one_stretch():
    p = plan(
        segment(0, "A", "B", 0, 10, "1"),
        {**segment(1, "B", "G", 10, 25, "1"), "sections": [SOL + "AB"]},
        places=[OP + x for x in "ABG"],
    )
    (leg,) = drivers.cover(request(p=p), LANGS, TODAY).legs
    assert [(s.from_place[-1], s.to_place[-1], s.length_km) for s in leg.stretches] == [("A", "G", 25)]


def test_any_one_of_the_operating_languages_will_do():
    """An entry with several languages (by region) accepts any one at the level (#234's table)."""
    assert drivers.cover.__defaults__[0] is im_languages.required
    p = plan(segment(0, "A", "G", 0, 10, "1", country="BEL", im="http://x/infrabel"), places=[OP + "A", OP + "G"])
    req = request(
        driver("nl", routes=[between("A", "G")], languages=[{"lang": "nl", "level": "B1"}]),
        driver("it", routes=[between("A", "G")], languages=[{"lang": "it", "level": "C2"}]),
        p=p,
    )
    (leg,) = drivers.cover(req, LANGS, TODAY).legs
    assert leg.stretches[0].language == "de/fr/nl"
    assert [c.parts[0].reasons for c in leg.coverage] == [[], ["language"]]


def test_the_endpoint_never_logs_a_driver(caplog, monkeypatch):
    from rinf_routing import main

    monkeypatch.setenv("RR_RULES_PATH", str(ROOT / "rules" / "rules.ttl"))

    body = request(driver("ann", routes=[between("A", "G")]), driver("bo", routes=[between("G", "F")]))
    caplog.set_level(logging.DEBUG)
    with TestClient(main.app) as c:
        r = c.post("/api/drivers/cover", json=body.model_dump(mode="json"))
    assert r.status_code == 200, r.text
    assert [x["driver"] for x in r.json()["legs"][0]["cover"]] == ["ann", "bo"]
    logged = "\n".join(rec.getMessage() for rec in caplog.records)
    assert "ANN" not in logged and "ann" not in logged and "BO" not in logged
    # an invalid request answers without echoing driver fields
    bad = body.model_dump(mode="json")
    bad["drivers"][0]["category"] = "Zorro-category"
    bad["drivers"][0]["name"] = "Annemarie " * 30  # over 200 characters
    bad["drivers"][0]["routes"][0]["valid_until"] = "31/12/2027"
    with TestClient(main.app) as c:
        r = c.post("/api/drivers/cover", json=bad)
    assert r.status_code == 422
    # #381: where and why, never the value (ADR 0007, 0016)
    assert all(set(e) <= {"type", "loc", "msg"} for e in r.json()["detail"])
    assert "Zorro" not in r.text and "Annemarie" not in r.text and "31/12/2027" not in r.text
    assert {e["loc"][-1] for e in r.json()["detail"]} >= {"category", "name", "valid_until"}


def test_drivers_change_at_a_point_inside_a_merged_segment():
    """#385: one merged segment A to F, passing G where a section of line ends; drivers who know
    A to G and G to F together cover it, with a change at G."""
    merged = segment(0, "A", "F", 0, 40, "1")
    merged["sections"] = [SOL + "AG", SOL + "GF"]
    p = plan(merged, places=[OP + x for x in "AGF"])
    p["legs"][0]["stops"] = [
        {"place": OP + "A", "km": 0},
        {"place": OP + "G", "km": 25, "sections": [SOL + "AG"], "line_ids": ["1"]},
        {"place": OP + "F", "km": 40, "sections": [SOL + "GF"], "line_ids": ["1"]},
    ]
    req = request(driver("ann", routes=[between("A", "G")]), driver("bo", routes=[between("G", "F")]), p=p)
    (leg,) = drivers.cover(req, LANGS, TODAY).legs
    assert [(s.from_place, s.to_place, s.length_km) for s in leg.stretches] == [
        (OP + "A", OP + "G", 25),
        (OP + "G", OP + "F", 15),
    ]
    assert [(c.driver, c.from_place, c.to_place) for c in leg.cover] == [
        ("ann", OP + "A", OP + "G"),
        ("bo", OP + "G", OP + "F"),
    ]
    # without stops (a plan stored before them) the segment is one stretch, as before
    p["legs"][0]["stops"] = []
    (old,) = drivers.cover(request(driver("ann", routes=[between("A", "G")]), p=p), LANGS, TODAY).legs
    assert len(old.stretches) == 1


def test_plan_shape_is_the_journey_plan():
    assert Plan.model_validate(FX13).legs[0].segments[0].network_level is NetworkLevel.MICRO
    assert Plan.model_validate(FX13).level is Level.A


def test_consecutive_gaps_and_equal_parts_are_grouped_into_runs():
    """#428: Ann knows A to B only, nobody else knows anything: B to G and G to F are one gap."""
    req = request(driver("ann", routes=[between("A", "B")]), driver("cy", vehicles=[{"vehicle": "loco-diesel"}]))
    (leg,) = drivers.cover(req, LANGS, TODAY).legs
    assert len(leg.gaps) == 2
    assert [(g.from_stretch, g.to_stretch, g.from_place[-1], g.to_place[-1], g.length_km) for g in leg.gap_runs] == [
        (1, 2, "B", "F", 30)
    ]
    ann, cy = leg.coverage
    assert [(r.from_stretch, r.to_stretch, r.ok, r.reasons) for r in ann.runs] == [
        (0, 0, True, []),
        (1, 2, False, ["route_knowledge"]),
    ]
    assert [(r.from_stretch, r.to_stretch, r.ok) for r in cy.runs] == [(0, 2, False)]
    assert len(ann.parts) == 3  # the per-stretch detail stays by default


def test_detail_runs_leaves_out_the_per_stretch_lists():
    req = request(driver("ann", routes=[between("A", "B")]))
    req.detail = "runs"
    (leg,) = drivers.cover(req, LANGS, TODAY).legs
    assert leg.gaps == [] and [c.parts for c in leg.coverage] == [[]]
    assert leg.gap_runs and leg.coverage[0].runs and len(leg.stretches) == 3


def test_the_driver_changes_where_knowledge_ends_not_across_a_border_link():
    """#237 on PROD: a border link (nothing to know) after the last stretch the first driver
    knows goes to the next driver, so the change is at the first driver's border point."""
    from types import SimpleNamespace

    from rinf_routing.models import DriverCoverage, StretchCoverage

    def st(a, b, sections):
        return SimpleNamespace(model=SimpleNamespace(from_place=a, to_place=b, sections=sections, line_ids=[]))

    strs = [st("A", "B", ["ab"]), st("B", "Bx", []), st("Bx", "C", ["bc"])]  # B and Bx: twin border points

    def cov(name, oks):
        return DriverCoverage(driver=name, parts=[StretchCoverage(stretch=i, ok=o) for i, o in enumerate(oks)])

    parts, gaps = drivers.greedy_cover(strs, [cov("be", [True, True, False]), cov("lu", [False, True, True])])
    assert [(p.driver, p.from_place, p.to_place) for p in parts] == [("be", "A", "B"), ("lu", "B", "C")]
    assert gaps == []
    # nobody else can take the link: the first driver keeps it, and no gap appears
    parts, gaps = drivers.greedy_cover(strs, [cov("be", [True, True, False]), cov("lu", [False, False, True])])
    assert [(p.driver, p.from_place, p.to_place) for p in parts] == [("be", "A", "Bx"), ("lu", "Bx", "C")]
    assert gaps == []
