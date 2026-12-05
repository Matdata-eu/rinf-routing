"""Static checks on the scenario files: run on every PR, no planner needed."""
from __future__ import annotations

import re
from pathlib import Path

import pytest
from loader import load_scenarios, load_trains

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "tests" / "fixtures" / "fixtureland"
SCENARIOS = load_scenarios()
MILESTONES = {"M1", "M2", "M3", "M4", "M5"}


def fixture_text() -> str:
    return (FIXTURE / "network.ttl").read_text()


def walk(obj):
    if isinstance(obj, dict):
        for v in obj.values():
            yield from walk(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from walk(v)
    else:
        yield obj


@pytest.mark.parametrize("s", SCENARIOS, ids=[s["_file"] for s in SCENARIOS])
def test_scenario_is_well_formed(s):
    assert re.fullmatch(r"(FX|RINF)-\d\d", s["id"]), s["id"]
    assert s.get("title"), "every scenario has a title"
    assert s.get("milestone") in MILESTONES, s.get("milestone")
    assert "expect" in s or "cases" in s or "repeat_of" in s


def test_ids_are_unique():
    ids = [s["id"] for s in SCENARIOS]
    assert len(ids) == len(set(ids)), sorted(i for i in ids if ids.count(i) > 1)


@pytest.mark.parametrize("s", [s for s in SCENARIOS if s["data"] == "fixture"], ids=lambda s: s["id"])
def test_fixture_scenarios_name_real_places_and_trains(s):
    ops = set(re.findall(r'era:uopid "(FX\w+)"', fixture_text()))
    trains = load_trains()["fixture"]
    for v in walk(s):
        if isinstance(v, str) and re.fullmatch(r"FX[A-Z]\d?", v):
            assert v in ops, f"{v} is not an operational point of Fixtureland"
    reqs = [c["request"] for c in s.get("cases", [])] + ([s["request"]] if "request" in s else [])
    for r in reqs:
        for t in [r.get("train"), *r.get("trains", []), *r.get("alternatives", [])]:
            if t:
                assert t in trains, f"train {t} is not in trains.yaml"


def test_fixture_trains_use_fixture_vehicles():
    vehicles = set(re.findall(r"fx:vt-([\w-]+) a era:VehicleType", (FIXTURE / "vehicles.ttl").read_text()))
    for tid, t in load_trains()["fixture"].items():
        for g in t["groups"]:
            assert g["vehicle"] in vehicles, f"{tid}: {g['vehicle']} not in vehicles.ttl"


def test_every_level_has_a_fixture_scenario():
    text = str([s for s in SCENARIOS if s["data"] == "fixture"])
    for level in "ABCDE":
        assert f"'level': '{level}'" in text, f"no fixture scenario expects level {level}"


def test_fixtureland_is_generated():
    import subprocess
    import sys
    r = subprocess.run([sys.executable, str(FIXTURE / "build.py"), "--check"], check=False, capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr


@pytest.mark.parametrize("s", [s for s in SCENARIOS if s.get("milestone") == "M1"], ids=lambda s: s["id"])
def test_m1_expectations_are_all_checked_by_the_runner(s):
    """An M1 expectation the runner cannot check fails the scenario on the night it counts."""
    from test_scenarios import CHECKS, cases

    for _, _, exp in cases(s):
        unknown = set(exp) - set(CHECKS)
        assert not unknown, f"{s['id']}: the runner does not check {sorted(unknown)}"
