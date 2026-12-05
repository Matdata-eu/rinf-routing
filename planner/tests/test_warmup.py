"""Warm-up (#394): resolves place names, plans each journey, never raises, stays in its time."""

import asyncio
import json

from rinf_routing import warmup
from rinf_routing.models import Place

TRAIN = {"id": "t", "label": "T", "vehicles": [], "groups": [], "values": {}}


def _entries(tmp_path, *rows):
    p = tmp_path / "warm.json"
    p.write_text(json.dumps([{"env": e, "origin": o, "destination": d, "train": TRAIN} for e, o, d in rows]))
    return warmup.read(p)


def _search(places):
    async def search(env, name):
        return [Place(iri=f"urn:{env}:{label}", label=label) for label in places.get(name, [])]

    return search


def test_a_missing_file_is_no_warm_up(tmp_path):
    assert warmup.read(tmp_path / "none.json") == []


def test_plans_each_journey_on_a_built_environment_with_the_exact_place(tmp_path):
    entries = _entries(tmp_path, ("prod", "Oslo S", "Bergen"), ("uat", "Oslo S", "Bergen"))
    asked = []

    async def journey(req):
        asked.append((req.env, req.origin.iri, req.destination.iri, req.trains[0].id))

    out = asyncio.run(
        warmup.run(
            entries, {"prod"}, _search({"Oslo S": ["Oslo Sentrum", "Oslo S"], "Bergen": ["Bergen"]}), journey, 10
        )
    )
    assert asked == [("prod", "urn:prod:Oslo S", "urn:prod:Bergen", "t")]  # uat has no network yet
    assert [r["ok"] for r in out] == [True]


def test_a_failure_is_reported_and_the_next_journey_still_runs(tmp_path):
    entries = _entries(tmp_path, ("prod", "Nowhere", "Bergen"), ("prod", "Oslo S", "Bergen"))
    asked = []

    async def journey(req):
        asked.append(req.origin.iri)

    out = asyncio.run(warmup.run(entries, {"prod"}, _search({"Oslo S": ["Oslo S"], "Bergen": ["Bergen"]}), journey, 10))
    assert [r["ok"] for r in out] == [False, True]
    assert "Nowhere" in out[0]["error"]
    assert asked == ["urn:prod:Oslo S"]


def test_stops_at_the_timeout(tmp_path):
    entries = _entries(tmp_path, ("prod", "Oslo S", "Bergen"), ("prod", "Oslo S", "Bergen"))

    async def journey(req):
        await asyncio.sleep(5)

    out = asyncio.run(
        warmup.run(entries, {"prod"}, _search({"Oslo S": ["Oslo S"], "Bergen": ["Bergen"]}), journey, 0.05)
    )
    assert out == [{"ok": False, "error": "warm-up stopped after 0.05 s"}]


def test_the_shipped_warm_up_file_reads():
    from pathlib import Path

    entries = warmup.read(Path(__file__).parents[2] / "data" / "warmup.json")
    assert entries and all(e.env == "prod" for e in entries)


def test_the_planner_warms_up_before_it_takes_requests(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from rinf_routing import main
    from rinf_routing.models import NetworkReady

    entries = tmp_path / "warm.json"
    entries.write_text(json.dumps([{"env": "prod", "origin": "Oslo S", "destination": "Bergen", "train": TRAIN}]))
    monkeypatch.setenv("RR_WARMUP_PATH", str(entries))
    monkeypatch.setenv("RR_NETWORK_WATCH_S", "0")
    events = []

    async def networks(fresh=False):
        return [NetworkReady(env="prod", built=True, built_at="2026-12-05T20:00:00Z")]

    async def places(tt, env, q, limit=10, day=None):
        return [Place(iri=f"urn:{q}", label=q)]

    async def search(req, *engine, **kw):
        events.append(("journey", req.origin.iri, req.destination.iri))

    monkeypatch.setattr(main, "_networks", networks)
    monkeypatch.setattr(main.places, "search", places)
    monkeypatch.setattr(main.search, "search", search)
    monkeypatch.setattr(main, "_engine", lambda: (None, None, None))
    monkeypatch.setattr(main, "_staging", lambda: None)
    with TestClient(main.app) as c:
        events.append(("request", c.get("/healthz").status_code))
        assert c.app.state.warm == {"prod": "2026-12-05T20:00:00Z"}
    assert events == [("journey", "urn:Oslo S", "urn:Bergen"), ("request", 200)]
