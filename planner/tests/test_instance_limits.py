"""What a limited instance offers (#361): RR_LIMIT_*, RR_DRIVERS, RR_EXPORTS."""

from fastapi.testclient import TestClient
from test_ops import _fake_app, _journey_body

from rinf_routing import main
from rinf_routing.config import Settings


def test_by_default_everything_is_offered(monkeypatch):
    for name in ("RR_LIMIT_MAX_HANDOVERS", "RR_LIMIT_COMPARE_TRAINS", "RR_DRIVERS", "RR_EXPORTS"):
        monkeypatch.delenv(name, raising=False)
    s = Settings()
    assert (s.limit_max_handovers, s.limit_compare_trains, s.drivers_enabled, s.exports_enabled) == (4, 5, True, True)


def test_a_journey_past_the_handover_limit_is_refused(monkeypatch):
    monkeypatch.setenv("RR_LIMIT_MAX_HANDOVERS", "1")
    _fake_app(monkeypatch)
    body = _journey_body()
    with TestClient(main.app) as c:
        over = c.post("/api/journeys", json=body | {"options": body["options"] | {"max_handovers": 2}})
        within = c.post("/api/journeys", json=body | {"options": body["options"] | {"max_handovers": 1}})
        diagnose = c.post("/api/journeys/diagnose", json=body | {"options": body["options"] | {"max_handovers": 3}})
    assert over.status_code == 403 and "at most 1 handover" in over.json()["detail"]
    assert within.status_code == 200, within.text
    assert diagnose.status_code == 403


def test_compare_takes_at_most_the_limit_of_trains(monkeypatch):
    monkeypatch.setenv("RR_LIMIT_COMPARE_TRAINS", "1")
    _fake_app(monkeypatch)
    with TestClient(main.app) as c:
        r = c.post("/api/journeys/compare", json=_journey_body())  # two trains
    assert r.status_code == 403 and "at most 1 trains" in r.json()["detail"]


def test_the_driver_analysis_can_be_switched_off(monkeypatch):
    monkeypatch.setenv("RR_DRIVERS", "0")
    _fake_app(monkeypatch)
    with TestClient(main.app) as c:
        r = c.post("/api/drivers/cover", json={})
    # refused before the body is validated, so nothing about drivers is even parsed
    assert r.status_code == 403
