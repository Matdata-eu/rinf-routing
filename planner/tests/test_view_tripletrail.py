"""The Network view (#158) on Fixtureland, built on a real TripleTrail.

Runs only when RR_TEST_TRIPLETRAIL_URL is set, with the datasets of test_network_tripletrail.py.
"""

from pathlib import Path

from test_router_tripletrail import DS, ERA, FX, G1435, pytestmark, tt  # noqa: F401

from rinf_routing.engine.tt_router import TripleTrailRouter
from rinf_routing.models import GroupKind, Train, Vehicle, VehicleGroup, VehicleRole
from rinf_routing.network import view

AC10 = ERA + "concepts/energy-supply-systems/AC10"  # 25 kV 50 Hz, as Fixtureland states it (#182)
RULES = Path(__file__).resolve().parents[2] / "rules" / "rules.ttl"
BOX = [-20.0, 30.0, 40.0, 80.0]


def electric_1435() -> Train:
    """A 500 m electric 1435 mm train of gauging GC: Fixtureland's sections give it each level."""
    values = {
        "wheelSetGauge": [G1435],
        "energySupplySystem": [AC10],
        "gaugingProfile": [ERA + "concepts/gaugings/30"],
        "trainLength": 500.0,
    }
    loco = Vehicle(id="v", label="Electric 1435", values=values)
    roles = [VehicleRole.LEADING_CAB, VehicleRole.PANTOGRAPH_RAISED]
    return Train(
        id="t", label="T", vehicles=[loco], groups=[VehicleGroup(vehicle="v", kind=GroupKind.TRACTION, roles=roles)]
    )


async def test_tracks_get_the_level_of_the_first_tier_they_pass(tt):  # noqa: F811
    view._levels.clear()
    profile = await TripleTrailRouter(tt, RULES.read_text()).vehicle(DS, electric_1435(), 2)
    out = await view.levels(tt, DS, profile, BOX, "2026-12-05")
    by_track = {}
    for f in out["features"]:
        by_track.setdefault(f["properties"]["track"], set()).add(f["properties"]["level"])
        assert f["geometry"]["type"] == "LineString"
    level = {t.removeprefix(FX + "track-"): "".join(sorted(v)) for t, v in by_track.items()}
    assert level == {
        "A-B": "A", "A-G": "A", "G-F": "A",
        "B-C": "B",  # gauging profile not yet available
        "A-I": "B",  # no contact line data
        "B-D": "C",  # maximum train length 400 m
        "B-E": "D",  # only GA
        "B-F": "E", "U1-U2": "E", "U1-U4": "E",  # 1520 mm
        "B-H": "E", "U2-U3": "E", "U4-U3": "E",  # not electrified
    }  # fmt: skip
    assert not out["truncated"] and sum(out["levels"].values()) == len(out["features"])


async def test_without_a_train_edges_have_no_level(tt):  # noqa: F811
    out = await view.levels(tt, DS, None, BOX, "2026-12-05", limit=3)
    assert out["truncated"] and len(out["features"]) == 3
    assert {f["properties"]["level"] for f in out["features"]} == {None}
