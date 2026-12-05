"""Combining a train's vehicles (issue #23). Ported from RINF Atlas worker/tests/test_train.py and
api/tests/test_app2_compat.py (test_combine) at commit 46923b5, with the rules written in the
rr: vocabulary instead of Atlas's shapes."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from rdflib import Graph

from rinf_routing.models import Train
from rinf_routing.rules import load_rules, parse_rules
from rinf_routing.train import NO_COMMON, TrainError, combine

ROOT = Path(__file__).resolve().parents[2]
AC25 = "http://data.europa.eu/949/concepts/energy-supply-systems/AC10"
STD = "http://data.europa.eu/949/concepts/nominal-track-gauges/30"

RULES = """
PREFIX compat: <http://w3id.org/tripletrail/compat#>
PREFIX sh: <http://www.w3.org/ns/shacl#>
PREFIX rr: <http://w3id.org/rinf-routing/ns#>
PREFIX r: <http://ex/rule#>
r:len a compat:Rule ; rr:key "trainLength" ; compat:constraint sh:minInclusive ;
    rr:scope rr:AllVehicles ; rr:combineBy rr:Sum ; rr:category rr:Operational .
r:speed a compat:Rule ; rr:key "maxSpeed" ; compat:constraint sh:maxInclusive ;
    rr:scope rr:AllVehicles ; rr:category rr:Operational .
r:axle a compat:Rule ; rr:key "axleLoad" ; compat:constraint sh:minInclusive ;
    rr:scope rr:AllVehicles ; rr:category rr:Technical ; rr:derogable true .
r:current a compat:Rule ; rr:key "maxTrainCurrent" ; compat:constraint sh:minInclusive ;
    rr:scope rr:RaisedPantographs ; rr:combineBy rr:Sum ; rr:category rr:Operational .
r:energy a compat:Rule ; rr:key "energySupplySystem" ; compat:constraint sh:hasValue ;
    rr:scope rr:RaisedPantographs ; rr:category rr:Technical ; rr:derogable false .
r:tail a compat:Rule ; rr:key "redTailLights" ; compat:constraint compat:requires ;
    rr:scope rr:TailVehicle ; rr:category rr:Operational .
r:brake a compat:Rule ; rr:key "magneticBrake" ; compat:constraint sh:in ;
    rr:scope rr:AllVehicles ; rr:combineBy rr:Union ; rr:category rr:Operational .
r:decel a compat:Rule ; rr:key "brakingDeceleration" ; compat:constraint sh:minInclusive ;
    rr:scope rr:WholeTrain ; rr:category rr:Operational .
r:panto a compat:Rule ; rr:key "raisedPantographs" ; compat:constraint sh:minInclusive ;
    rr:scope rr:RaisedPantographs ; rr:combineBy rr:Sum ; rr:vehicleDefault 1 ; rr:category rr:Operational .
r:spacing a compat:Rule ; rr:key "pantographSpacing" ; compat:constraint sh:maxInclusive ;
    rr:scope rr:RaisedPantographs ; rr:combineBy rr:PantographSpacing ; rr:lengthFrom "trainLength" ;
    rr:category rr:Operational .
r:etcs a compat:Rule ; rr:key "etcsLevel" ; compat:constraint sh:hasValue ;
    rr:scope rr:LeadingCab ; rr:category rr:Technical ; rr:derogable false .
r:diesel a compat:Rule ; rr:key "fuel" ; compat:constraint sh:hasValue ;
    rr:scope rr:TractionUnits ; rr:category rr:Technical ; rr:derogable false .
"""
LOCO = {
    "id": "loco",
    "label": "Loco",
    "values": {
        "trainLength": 19,
        "maxSpeed": 140,
        "axleLoad": 22,
        "maxTrainCurrent": 800,
        "energySupplySystem": [AC25],
        "redTailLights": True,
        "magneticBrake": ["NotFitted"],
        "etcsLevel": ["L2"],
        "fuel": ["electric"],
    },
}
WAGON = {
    "id": "wagon",
    "label": "Wagon",
    "values": {
        "trainLength": 15,
        "maxSpeed": 100,
        "axleLoad": 20,
        "redTailLights": False,
        "magneticBrake": ["EmergencyOnly"],
    },
}
LOCO_G = {"vehicle": "loco", "kind": "traction", "roles": ["leading_cab", "pantograph_raised"]}


@pytest.fixture(scope="module")
def rules():
    return parse_rules(Graph().parse(data=RULES, format="turtle"))


def _train(vehicles, groups, values=None) -> Train:
    return Train(id="t", label="T", vehicles=vehicles, groups=groups, values=values or {})


def _by_key(c):
    return {v.key: v for v in c.values}


def test_combine_a_freight_train(rules):
    t = _train([LOCO, WAGON], [LOCO_G, {"vehicle": "wagon", "count": 20}], {"brakingDeceleration": 0.6})
    p = _by_key(combine(rules, t))
    assert p["trainLength"].value == 19 + 20 * 15 and p["trainLength"].set_by == ["loco", "wagon"]
    assert p["maxSpeed"].value == 100 and p["maxSpeed"].set_by == ["wagon"]
    assert p["axleLoad"].value == 22 and p["axleLoad"].set_by == ["loco"]
    assert p["maxTrainCurrent"].value == 800  # only the unit with a raised pantograph
    assert p["energySupplySystem"].value == [AC25]
    assert p["redTailLights"].value is False and p["redTailLights"].set_by == ["wagon"]  # the tail
    assert p["magneticBrake"].value == ["EmergencyOnly", "NotFitted"]
    assert p["brakingDeceleration"].value == 0.6 and p["brakingDeceleration"].set_by == []
    assert p["etcsLevel"].value == ["L2"] and p["etcsLevel"].set_by == ["loco"]
    assert p["fuel"].value == ["electric"]  # traction units only: the wagons have none
    # a single pantograph unit left empty raises one (rr:vehicleDefault, #154)
    assert p["raisedPantographs"].value == 1 and p["raisedPantographs"].set_by == ["loco"]


def test_combine_two_units(rules):
    t = _train([LOCO], [LOCO_G, {"vehicle": "loco", "kind": "traction", "roles": ["pantograph_raised"]}])
    p = _by_key(combine(rules, t))
    assert p["maxTrainCurrent"].value == 1600 and p["raisedPantographs"].value == 2  # one each by default
    assert p["pantographSpacing"].value == 19  # centres of two 19 m units
    assert p["axleLoad"].set_by == ["loco"]  # tied, and the same vehicle


def test_counted_group_spacing(rules):
    t = _train([LOCO], [{**LOCO_G, "count": 3}])
    p = _by_key(combine(rules, t))
    assert p["pantographSpacing"].value == 19 and p["raisedPantographs"].value == 3


def test_a_vehicle_without_a_value_makes_the_train_unknown(rules):
    wagon = {**WAGON, "values": {k: v for k, v in WAGON["values"].items() if k != "axleLoad"}}
    p = _by_key(combine(rules, _train([LOCO, wagon], [LOCO_G, {"vehicle": "wagon"}])))
    assert p["axleLoad"].value is None and p["axleLoad"].set_by == []


def test_an_entered_train_value_wins(rules):
    t = _train([LOCO, WAGON], [LOCO_G, {"vehicle": "wagon"}], {"trainLength": 400})
    assert _by_key(combine(rules, t))["trainLength"].value == 400


def test_intersection_without_common_value(rules):
    other = {**LOCO, "id": "other", "values": {**LOCO["values"], "energySupplySystem": ["http://dc3"]}}
    t = _train([LOCO, other], [LOCO_G, {"vehicle": "other", "roles": ["pantograph_raised"]}])
    assert _by_key(combine(rules, t))["energySupplySystem"].value == [NO_COMMON]


def test_no_leading_cab_role_takes_the_first_group(rules):
    t = _train([WAGON, LOCO], [{"vehicle": "wagon"}, {"vehicle": "loco"}])
    assert _by_key(combine(rules, t))["etcsLevel"].value is None  # the wagon has no ETCS


def test_bad_trains(rules):
    with pytest.raises(TrainError, match="nope"):
        combine(rules, _train([LOCO], [{"vehicle": "nope"}]))
    bad = {**LOCO, "values": {"axleLoad": "heavy"}}
    with pytest.raises(TrainError, match="axleLoad"):
        combine(rules, _train([bad], [{"vehicle": "loco"}]))


def test_rule_file_loads():
    rules = load_rules(str(ROOT / "rules" / "rules.ttl"))
    gauge = next(r for r in rules if r.key == "wheelSetGauge")
    assert gauge.kind == "terms" and gauge.scope == "all" and not gauge.derogable
    assert gauge.mitigation[0].value == "other_route"


def test_endpoint(monkeypatch):
    monkeypatch.setenv("RR_RULES_PATH", str(ROOT / "rules" / "rules.ttl"))
    from rinf_routing.main import app

    train = {
        "id": "t",
        "label": "T",
        "vehicles": [
            {"id": "a", "label": "A", "values": {"wheelSetGauge": [STD]}},
            {"id": "b", "label": "B", "values": {"wheelSetGauge": [STD, "http://ex/1520"]}},
        ],
        "groups": [{"vehicle": "a"}, {"vehicle": "b", "count": 2}],
    }
    with TestClient(app) as c:
        r = c.post("/api/trains/combine", json=train)
        assert r.status_code == 200, r.text
        got = {v["key"]: v for v in r.json()["values"]}
        assert got["wheelSetGauge"]["value"] == [STD]
        assert got["energySupplySystem"]["value"] is None
        bad = c.post("/api/trains/combine", json={**train, "groups": [{"vehicle": "zz"}]})
        assert bad.status_code == 422 and "zz" in bad.json()["detail"]


def test_shipped_record_rules_combine_numbers_and_categories():
    shipped = load_rules(str(Path(__file__).resolve().parents[2] / "rules" / "rules.ttl"))
    lc = "http://data.europa.eu/949/concepts/load-capability-line-categories/"
    train = _train(
        [
            {
                "id": "a",
                "label": "A",
                "values": {"axleLoad": 20, "lineCategory": [lc + "40", lc + "50"], "wheelSetGauge": 1435},
            },
            {"id": "b", "label": "B", "values": {"axleLoad": 22.5, "lineCategory": [lc + "50"], "wheelSetGauge": 1435}},
        ],
        [{"vehicle": "a"}, {"vehicle": "b"}],
    )
    got = _by_key(combine(shipped, train))
    assert got["axleLoad"].value == 22.5 and got["axleLoad"].set_by == ["b"]
    assert got["lineCategory"].value == [lc + "50"]
    assert got["wheelSetGauge"].value == [1435]


def test_max_speed_is_an_input_the_slowest_vehicle_sets():
    shipped = load_rules(str(Path(__file__).resolve().parents[2] / "rules" / "rules.ttl"))
    speed = next(r for r in shipped if r.key == "maxSpeed")
    assert speed.is_input and speed.kind == "number"
    train = _train(
        [
            {"id": "a", "label": "A", "values": {"maxSpeed": 160}},
            {"id": "b", "label": "B", "values": {"maxSpeed": 100}},
        ],
        [{"vehicle": "a"}, {"vehicle": "b"}],
    )
    got = _by_key(combine(shipped, train))["maxSpeed"]
    assert got.value == 100 and got.set_by == ["b"]
    entered = _train(train.model_dump()["vehicles"], [{"vehicle": "a"}, {"vehicle": "b"}], {"maxSpeed": 80})
    assert _by_key(combine(shipped, entered))["maxSpeed"].value == 80


def _t(id: str, *groups: tuple[str, str, int]) -> Train:
    """A train from (vehicle, kind, count) groups, front to back."""
    ids = list(dict.fromkeys(v for v, _, _ in groups))
    return Train.model_validate(
        {
            "id": id,
            "label": id,
            "vehicles": [{"id": v, "label": v} for v in ids],
            "groups": [{"vehicle": v, "kind": k, "count": n} for v, k, n in groups],
        }
    )


def test_handover_kinds_from_the_groups():
    """#210, ADR 0015: same load behind other traction, another load, or no load at all."""
    from rinf_routing.models import HandoverKind
    from rinf_routing.train import classify

    broad = _t("broad", ("m62", "traction", 1), ("hopper-1520", "load", 20))
    std_loco = _t("std-loco", ("class66", "traction", 1), ("hopper-1520", "load", 20))
    std = _t("std", ("class66", "traction", 1), ("hopper-1435", "load", 20))
    assert classify(broad, std_loco) is HandoverKind.TRACTION_CHANGE
    assert classify(broad, std) is HandoverKind.TRANSLOADING
    assert classify(broad, _t("x", ("m62", "traction", 1), ("hopper-1520", "load", 10))) is HandoverKind.TRANSLOADING
    # the order of the load counts: other wagons in another order are another load
    mixed = _t("m", ("m62", "traction", 1), ("a", "load", 5), ("b", "load", 5))
    assert classify(mixed, _t("n", ("class66", "traction", 1), ("b", "load", 5), ("a", "load", 5))) is (
        HandoverKind.TRANSLOADING
    )
    # 10 + 10 wagons are the same load as 20; a second locomotive is other traction
    split = _t("split", ("class66", "traction", 1), ("hopper-1520", "load", 10), ("hopper-1520", "load", 10))
    assert classify(broad, split) is HandoverKind.TRACTION_CHANGE
    double = _t("double", ("m62", "traction", 2), ("hopper-1520", "load", 20))
    assert classify(broad, double) is HandoverKind.TRACTION_CHANGE
    # nothing changes
    assert classify(broad, broad) is None
    assert classify(broad, _t("same", ("m62", "traction", 1), ("hopper-1520", "load", 20))) is None
    # passenger trains (no load groups) change trains; a light engine onto a loaded train is transloading
    assert (
        classify(_t("ice", ("ice", "traction", 1)), _t("tgv", ("tgv", "traction", 1))) is HandoverKind.CHANGE_OF_TRAINS
    )
    assert classify(_t("ice", ("ice", "traction", 1)), _t("ice", ("ice", "traction", 1))) is None
    assert classify(_t("light", ("m62", "traction", 1)), broad) is HandoverKind.TRANSLOADING


GAUGING = """
PREFIX compat: <http://w3id.org/tripletrail/compat#>
PREFIX sh: <http://www.w3.org/ns/shacl#>
PREFIX rr: <http://w3id.org/rinf-routing/ns#>
PREFIX g: <http://ex/gauge/>
<http://ex/rule#gauging> a compat:Rule ; rr:key "gaugingProfile" ; compat:constraint sh:hasValue ;
    rr:scope rr:AllVehicles ; rr:category rr:Technical ; rr:derogable true ;
    rr:alsoFits [ rr:value g:GA ; rr:fits g:GB ] , [ rr:value g:GB ; rr:fits g:GC ] .
"""


def _gauging(loco: list[str], wagon: list[str]) -> tuple:
    rules = parse_rules(Graph().parse(data=GAUGING, format="turtle"))
    train = Train.model_validate(
        {
            "id": "t",
            "label": "t",
            "vehicles": [
                {"id": "loco", "label": "Loco", "values": {"gaugingProfile": loco}},
                {"id": "wagon", "label": "Wagon", "values": {"gaugingProfile": wagon}},
            ],
            "groups": [{"vehicle": "loco", "kind": "traction"}, {"vehicle": "wagon", "count": 10}],
        }
    )
    (v,) = combine(rules, train).values
    return v.value, v.set_by


def test_also_fits_is_closed_under_itself():
    (rule,) = parse_rules(Graph().parse(data=GAUGING, format="turtle"))
    assert dict(rule.also_fits) == {
        "http://ex/gauge/GA": ("http://ex/gauge/GB", "http://ex/gauge/GC"),
        "http://ex/gauge/GB": ("http://ex/gauge/GC",),
    }


def test_a_gc_loco_with_ga_wagons_fits_gc():
    """#229: a GA wagon also fits GB and GC, so the train is not left without a common profile."""
    g = "http://ex/gauge/"
    assert _gauging([g + "GC"], [g + "GA"]) == ([g + "GC"], ["loco"])
    assert _gauging([g + "GB"], [g + "GA"]) == ([g + "GB", g + "GC"], ["loco"])
    # a profile the table does not name stays as it is
    assert _gauging([g + "DE3"], [g + "GA"])[0] == [NO_COMMON]


def test_the_gauging_rule_nests_g1_ga_gb_gc():
    """#229, with ERA's gaugings concepts (/40 G1, /10 GA, /20 GB, /30 GC; UIC 506, EN 15273)."""
    era = "http://data.europa.eu/949/concepts/gaugings/"
    (rule,) = [r for r in load_rules(ROOT / "rules" / "rules.ttl") if r.key == "gaugingProfile"]
    fits = dict(rule.also_fits)
    assert fits[era + "40"] == (era + "10", era + "20", era + "30")
    assert fits[era + "10"] == (era + "20", era + "30")
    assert fits[era + "20"] == (era + "30",)
    assert era + "60" not in fits  # G2 is not inside GA
    train = Train.model_validate(
        {
            "id": "t",
            "label": "t",
            "vehicles": [
                {"id": "loco", "label": "Loco", "values": {"gaugingProfile": [era + "30"]}},
                {"id": "wagon", "label": "Wagon", "values": {"gaugingProfile": [era + "10"]}},
            ],
            "groups": [{"vehicle": "loco", "kind": "traction"}, {"vehicle": "wagon", "count": 10}],
        }
    )
    (v,) = [c for c in combine([rule], train).values]
    assert v.value == [era + "30"]


def test_the_braked_mass_percentage_is_worked_out_from_every_vehicle():
    """#349 (architect): λ = Σ braked mass / Σ mass, a vehicle's mass from its ERATV 4.7.6 braked
    mass and percentage; empty when a vehicle lacks either, never a partial sum; an entered
    value wins."""
    rules = [
        r for r in load_rules(str(ROOT / "rules" / "rules.ttl")) if r.key in ("brakedMass", "brakedMassPercentage")
    ]
    loco = {"id": "loco", "label": "Loco", "values": {"brakedMass": 140, "brakedMassPercentage": 68}}  # 205.9 t
    wagon = {"id": "wagon", "label": "Wagon", "values": {"brakedMass": 58.5, "brakedMassPercentage": 65}}  # 90 t
    t = _train([loco, wagon], [LOCO_G, {"vehicle": "wagon", "count": 10}])
    p = _by_key(combine(rules, t))
    assert p["brakedMass"].value == 140 + 585
    # (140 + 585) / (205.9 + 900) = 65.6 %
    assert p["brakedMassPercentage"].value == 65.6 and p["brakedMassPercentage"].set_by == ["loco", "wagon"]
    bare = {"id": "bare", "label": "Bare", "values": {"brakedMassPercentage": 100}}
    t = _train([loco, bare], [LOCO_G, {"vehicle": "bare"}])
    p = _by_key(combine(rules, t))
    assert p["brakedMassPercentage"].value is None and p["brakedMassPercentage"].set_by == []
    t = _train([loco, bare], [LOCO_G, {"vehicle": "bare"}], {"brakedMassPercentage": 80})
    assert _by_key(combine(rules, t))["brakedMassPercentage"].value == 80
