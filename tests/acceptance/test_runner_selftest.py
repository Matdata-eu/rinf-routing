"""The runner's own checks, on hand-written planner answers (no planner needed)."""
from __future__ import annotations

import pytest
from adapter import FX, from_response, to_request
from loader import load_scenarios, load_trains
from test_scenarios import check

FX06 = next(s for s in load_scenarios() if s["id"] == "FX-06")


def seg(i, a, b, findings=()):
    return {"index": i, "from_km": 0, "to_km": 0, "level": "A", "network_level": "sol",
            "from_place": f"{FX}op-{a}", "to_place": f"{FX}op-{b}", "findings": list(findings)}


def plan(rank, level, shortest, km, segments):
    return {"id": f"p{rank}", "rank": rank, "level": level, "is_shortest": shortest, "tier": 1,
            "length_km": km, "legs": [{"train": "e-freight-600", "level": level, "length_km": km,
                                       "segments": segments}]}


GAUGE_FAIL = {"rule": "http://w3id.org/rinf-routing/rules#wheelSetGauge", "key": "wheelSetGauge",
              "result": "fail", "category": "technical", "derogable": False,
              "mitigation": ["other_route", "transloading"],
              "message": "The track gauge is 1520 mm and the train runs on 1435 mm."}
GOOD = {"request_id": "t", "plans": [
    plan(1, "A", False, 40, [seg(0, "A", "G"), seg(1, "G", "F")]),
    plan(2, "E", True, 20, [seg(0, "A", "B"), seg(1, "B", "F", [GAUGE_FAIL])]),
]}


def test_good_answer_passes():
    check(from_response(GOOD), FX06["expect"], elapsed=0.1)


def test_wrong_best_route_fails():
    bad = {"plans": [{**p, "is_shortest": False} for p in reversed(GOOD["plans"])]}
    with pytest.raises(AssertionError, match="level E, expected A"):
        check(from_response(bad), FX06["expect"], elapsed=0.1)


def test_slow_answer_fails():
    with pytest.raises(AssertionError, match="budget"):
        check(from_response(GOOD), FX06["expect"], elapsed=9)


def test_unknown_expectation_is_not_ignored():
    with pytest.raises(AssertionError, match="does not check"):
        check(from_response(GOOD), {"something_new": 1}, elapsed=0)


def test_request_shape():
    body = to_request({"origin": "FXU1", "destination": "FXU3", "train": "grain-1520",
                       "alternatives": ["grain-1435"], "options": {"allowTransloading": True}},
                      load_trains()["fixture"], "fixture")
    assert body["origin"] == {"iri": "http://example.org/fixtureland/op-U1"}
    assert body["options"] == {"allow_transloading": True}
    t = body["trains"][0]
    assert [x["id"] for x in body["trains"]] == ["grain-1520", "grain-1435"]
    assert t["groups"][1] == {"vehicle": "hopper-1520", "count": 32, "kind": "load", "roles": []}
    assert t["groups"][0]["roles"] == ["leading_cab"]
    assert {v["id"] for v in t["vehicles"]} == {"loco-m62-1520", "hopper-1520"}


def test_request_carries_the_date():
    body = to_request({"origin": "FXA", "destination": "FXX", "train": "e-freight-600", "date": "2099-06-01"},
                      load_trains()["fixture"], "fixture")
    assert body["date"] == "2099-06-01"


def test_request_validates_against_the_planner_models():
    models = pytest.importorskip("rinf_routing.models", reason="planner not installed")
    for tid in load_trains()["fixture"]:
        body = to_request({"origin": "FXA", "destination": "FXB", "train": tid}, load_trains()["fixture"], "fixture")
        models.JourneyRequest.model_validate(body)
    models.JourneyResponse.model_validate(GOOD)
