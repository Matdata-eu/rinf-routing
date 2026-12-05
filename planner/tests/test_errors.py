"""Errors a client tells apart by reason, and the meta fields of a public instance (#411)."""

from fastapi.testclient import TestClient

from rinf_routing import main
from rinf_routing.models import NetworkReady
from rinf_routing.network import places

JOURNEY = {
    "origin": {"iri": "http://example.org/A"},
    "destination": {"iri": "http://example.org/B"},
    "trains": [{"id": "t", "label": "T", "vehicles": [], "groups": []}],
}


def _no_snap(monkeypatch, built: bool):
    class Snapper:
        async def snap(self, env, ref, day=None):
            raise places.NotSnappable("A is not on the routing network of prod")

    async def any_network(tt, env):
        return built

    monkeypatch.setattr(main, "_engine", lambda: (Snapper(), None, None))
    monkeypatch.setattr(main, "_staging", lambda: None)
    monkeypatch.setattr(main.build, "any_network", any_network)


def test_a_journey_before_the_first_build_is_503_not_built(monkeypatch):
    _no_snap(monkeypatch, built=False)
    with TestClient(main.app) as c:
        r = c.post("/api/journeys", json=JOURNEY)
    assert r.status_code == 503 and r.headers["Retry-After"] == "60"
    assert r.json() == {"detail": "the routing network of prod is not built yet", "reason": "not_built"}


def test_a_place_off_a_built_network_is_still_404(monkeypatch):
    _no_snap(monkeypatch, built=True)
    with TestClient(main.app) as c:
        r = c.post("/api/journeys", json=JOURNEY)
    assert r.status_code == 404 and "reason" not in r.json()


def test_tripletrail_down_is_503_tripletrail():
    err = main._tripletrail_down()
    assert (err.status_code, err.reason, err.headers) == (503, "tripletrail", {"Retry-After": "10"})


def test_meta_says_demo_and_which_networks_are_rebuilding(monkeypatch):
    monkeypatch.setenv("RR_ENVS", "prod,uat")
    monkeypatch.setenv("RR_DEMO", "1")

    async def networks(fresh=False):
        assert fresh
        return [
            NetworkReady(env="prod", built=True, up_to_date=True),
            NetworkReady(env="uat", built=True, up_to_date=False),
        ]

    monkeypatch.setattr(main, "_networks", networks)
    with TestClient(main.app) as c:
        c.app.state.rebuilding = None
        meta = c.get("/api/meta").json()
    assert meta["demo"] is True
    assert {e["id"]: e["rebuilding"] for e in meta["environments"]} == {"prod": False, "uat": True}
