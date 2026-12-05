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


FX16 = next(s for s in load_scenarios() if s["id"] == "FX-16")
LENGTH_FAIL = {"rule": "http://w3id.org/rinf-routing/rules#trainLength", "key": "trainLength",
               "result": "fail", "category": "operational", "derogable": False,
               "passes_with": {"constraint": "at_most", "values": ["400.0"]},
               "message": "The track allows 400 m and the train is 600 m long."}
LENGTH_SUGGESTION = {"rule": LENGTH_FAIL["rule"], "key": "trainLength", "kind": "vehicle", "level": "A",
                     "passes_with": {"constraint": "at_most", "values": ["400.0"]}}


def fx16_answer(suggestion):
    s = seg(1, "B", "D", [LENGTH_FAIL])
    s["suggestions"] = [suggestion] if suggestion else []
    return {"request_id": "t", "plans": [plan(1, "C", True, 20, [seg(0, "A", "B"), s])]}


def test_segment_suggestion_passes_and_numbers_compare_as_numbers():
    check(from_response(fx16_answer(LENGTH_SUGGESTION)), FX16["expect"], elapsed=0.1)


@pytest.mark.parametrize(
    "suggestion",
    [None, {**LENGTH_SUGGESTION, "level": "B"}, {**LENGTH_SUGGESTION, "kind": "data"},
     {**LENGTH_SUGGESTION, "passes_with": {"constraint": "at_most", "values": ["350"]}}],
    ids=["missing", "wrong-level", "wrong-kind", "wrong-bound"],
)
def test_wrong_segment_suggestion_fails(suggestion):
    with pytest.raises(AssertionError):
        check(from_response(fx16_answer(suggestion)), FX16["expect"], elapsed=0.1)


def test_real_data_trains_use_rule_keys_and_era_concepts():
    """The inline vehicles of the real-data trains reach the planner as rule keys and ERA IRIs;
    a short name the adapter does not map would leave every rule not checked."""
    rinf = load_trains()["rinf"]
    keys = {"wheelSetGauge", "energySupplySystem", "gaugingProfile", "trainLength"}
    for tid in rinf:
        for v in to_request({"origin": "a", "destination": "b", "train": tid}, rinf, "rinf-prod")["trains"][0]["vehicles"]:
            assert set(v["values"]) <= keys, (tid, set(v["values"]) - keys)
            for k in ("wheelSetGauge", "energySupplySystem"):
                vals = v["values"].get(k, [])
                assert all(x.startswith("http://data.europa.eu/949/concepts/") for x in vals), (tid, k)


def test_not_applicable_findings_are_reported():
    na = {**GAUGE_FAIL, "rule": "http://w3id.org/rinf-routing/rules#energySupplySystem",
          "key": "energySupplySystem", "result": "not_applicable"}
    body = {"request_id": "t", "plans": [plan(1, "E", True, 20, [seg(0, "A", "B", [na])])]}
    with pytest.raises(AssertionError):
        check(from_response(body), {"no_not_applicable_findings": True}, elapsed=0.1)
    check(from_response(GOOD), {"no_not_applicable_findings": True}, elapsed=0.1)


def test_handover_cap_is_checked():
    staged = plan(1, "A", False, 40, [seg(0, "A", "G"), seg(1, "G", "F")])
    staged["handovers"] = [{"place": f"{FX}op-G", "kind": "traction_change"}]
    with pytest.raises(AssertionError):
        check(from_response({"request_id": "t", "plans": [staged]}), {"max_handovers_in_any_plan": 0}, 0.1)
    check(from_response(GOOD), {"max_handovers_in_any_plan": 0}, elapsed=0.1)


def test_failed_rules_only():
    e_plan = {"request_id": "t", "plans": [plan(1, "E", True, 20, [seg(0, "A", "B", [GAUGE_FAIL])])]}
    check(from_response(e_plan), {"failed_rules_only": ["wheelSetGauge"]}, elapsed=0.1)
    with pytest.raises(AssertionError):
        check(from_response(e_plan), {"failed_rules_only": ["energySupplySystem"]}, elapsed=0.1)
    with pytest.raises(AssertionError):
        check(from_response(GOOD), {"failed_rules_only": ["wheelSetGauge"]}, elapsed=0.1)


FX22 = next(s for s in load_scenarios() if s["id"] == "FX-22")
CHANGED = {"kind": "changed", "element": f"{FX}track-Q-R-2099", "today_element": f"{FX}track-Q-R",
           "leg": 0, "segment": 0, "key": "trainLength", "value": "400.0", "today_value": "750",
           "result": "fail", "today_result": "pass", "valid_from": "2099-01-01"}


def _with_changes(changes):
    return {"plans": [{**plan(1, "C", True, 10, [seg(0, "Q", "R")]), "changes": changes}]}


def test_changed_entry_is_checked_with_both_values():
    from test_scenarios import _changes

    _changes(from_response(_with_changes([CHANGED])), FX22["expect"]["changes"], 0.1)
    for wrong in ({"today_value": "400"}, {"result": "pass"}, {"today_element": f"{FX}track-C-X"}):
        with pytest.raises(AssertionError, match="no change matches"):
            _changes(from_response(_with_changes([{**CHANGED, **wrong}])), FX22["expect"]["changes"], 0.1)
    with pytest.raises(AssertionError, match="among the changes"):
        _changes(from_response(_with_changes([])), FX22["expect"]["changes"], 0.1)


FX13 = next(s for s in load_scenarios() if s["id"] == "FX-13")


def _covered(parts, coverage):
    ans = from_response({"plans": []})
    ans.cover = {"legs": [{"leg": 0, "cover": parts, "coverage": coverage}]}
    return ans


def test_driver_cover_is_checked():
    from test_scenarios import _cover, _not_qualified

    ok = [{"driver": "D-ANN", "from_place": f"{FX}op-A", "to_place": f"{FX}op-G"},
          {"driver": "D-BO", "from_place": f"{FX}op-G", "to_place": f"{FX}op-F"}]
    cy = [{"driver": "D-CY", "parts": [{"stretch": 0, "ok": False, "reasons": ["vehicle"]}]}]
    _cover(_covered(ok, cy), FX13["expect"]["cover"], 0.1)
    _not_qualified(_covered(ok, cy), FX13["expect"]["not_qualified"], 0.1)
    with pytest.raises(AssertionError, match="lacks"):
        _cover(_covered(ok[:1], cy), FX13["expect"]["cover"], 0.1)
    with pytest.raises(AssertionError, match="can take a stretch"):
        _not_qualified(_covered(ok, [{"driver": "D-CY", "parts": [{"stretch": 0, "ok": True}]}]),
                       FX13["expect"]["not_qualified"], 0.1)


def test_driver_data_in_an_error_or_log_fails_the_privacy_check():
    from test_scenarios import _privacy

    ans = from_response({"plans": []})
    ans.privacy = {"errors": ['{"detail":[{"loc":["body","drivers",0,"name"],"msg":"too long"}]}'], "logs": "GET /x 200"}
    _privacy(ans, FX13["expect"]["privacy"], 0.1)
    ans.privacy["errors"].append('{"detail":[{"input":"Ann Example xxxx"}]}')
    with pytest.raises(AssertionError, match="echoes driver data"):
        _privacy(ans, FX13["expect"]["privacy"], 0.1)
    ans.privacy = {"errors": [], "logs": "cover for D-BO"}
    with pytest.raises(AssertionError, match="log names drivers"):
        _privacy(ans, FX13["expect"]["privacy"], 0.1)
