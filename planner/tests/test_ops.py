"""Operations (#288): liveness, readiness, metrics and JSON logs that carry no user data."""

import json

import httpx
from fastapi.testclient import TestClient
from test_search import FakeReporter, FakeRouter, FakeSnapper, request

from rinf_routing import main, ops
from rinf_routing.config import Settings
from rinf_routing.models import Train, Vehicle, VehicleGroup
from rinf_routing.network.build import SCHEMA_VERSION
from rinf_routing.tripletrail import TripleTrail

# What a user sends that must never reach a log line or a metric
SECRETS = ("Secret-Train-Label", "secret-train-id", "Secret-Vehicle-Label", "secret-vehicle-id")


def _journey_body() -> dict:
    loco = Vehicle(id="secret-vehicle-id", label="Secret-Vehicle-Label")
    req = request()
    req.trains = [
        Train(
            id="secret-train-id", label="Secret-Train-Label", vehicles=[loco], groups=[VehicleGroup(vehicle=loco.id)]
        ),
        Train(id="other", label="Other", vehicles=[loco], groups=[VehicleGroup(vehicle=loco.id)]),
    ]
    return req.model_dump(mode="json")


def _fake_app(monkeypatch):
    async def none(*a, **k):
        return []

    async def no_graphs(*a, **k):
        return {}

    monkeypatch.setattr(main, "_engine", lambda: (FakeSnapper(), FakeRouter(), FakeReporter()))
    monkeypatch.setattr(main, "_staging", lambda: None)
    monkeypatch.setattr(main.datasets, "used", none)
    monkeypatch.setattr(main.datasets, "of_elements", no_graphs)


def test_logs_and_metrics_carry_no_train_vehicle_or_place(monkeypatch, capsys):
    """Every log line is JSON with the request id; no train or vehicle field shows in logs or metrics,
    even at DEBUG and when validation fails (#237)."""
    _fake_app(monkeypatch)
    monkeypatch.setenv("RR_LOG_LEVEL", "DEBUG")
    with TestClient(main.app) as c:
        r = c.post("/api/journeys", json=_journey_body(), headers={"X-Request-ID": "abc-123"})
        bad = c.post("/api/journeys", json=_journey_body() | {"trains": "Secret-Train-Label"})
        metrics = c.get("/metrics").text
    assert r.status_code == 200, r.text
    assert r.headers["X-Request-ID"] == "abc-123"
    assert bad.status_code == 422 and len(bad.headers["X-Request-ID"]) == 32  # a new id
    logged = capsys.readouterr().err
    lines = [json.loads(line) for line in logged.splitlines() if line.strip()]
    access = [x for x in lines if x["logger"] == "rinf_routing.access"]
    assert {"request_id": "abc-123", "route": "/api/journeys", "status": 200, "method": "POST"}.items() <= access[
        0
    ].items()
    for secret in SECRETS:
        assert secret not in logged
        assert secret not in metrics
    assert 'rr_http_requests_total{method="POST",route="/api/journeys",status="200"}' in metrics
    assert 'rr_search_stage_seconds_count{stage="report"}' in metrics
    assert "train_" not in metrics


def test_a_request_id_that_is_not_a_plain_token_is_replaced(monkeypatch):
    with TestClient(main.app) as c:
        r = c.get("/healthz", headers={"X-Request-ID": "x" * 65})
    assert r.json()["status"] == "ok"
    assert r.headers["X-Request-ID"] != "x" * 65


def _tripletrail(built: dict[str, dict] | None, up: bool = True, rejected: dict[str, dict] | None = None):
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/$/ready"):
            return httpx.Response(200 if up else 503)
        query = httpx.QueryParams(request.content.decode())["query"]
        rows = [
            {k: {"value": v} for k, v in row.items()}
            for env, row in (built or {}).items()
            if f"urn:rr:network:{env}" in query
        ] + [
            {k: {"value": v} for k, v in row.items()}
            for env, row in (rejected or {}).items()
            if f"urn:rr:network-rejected:{env}" in query
        ]
        return httpx.Response(200, json={"results": {"bindings": rows}})

    return TripleTrail(Settings(), httpx.AsyncClient(transport=httpx.MockTransport(handler)))


def test_ready_when_tripletrail_answers_and_every_network_is_built(monkeypatch):
    monkeypatch.setenv("RR_ENVS", "prod,uat")
    built = {
        "prod": {
            "v": "v1",
            "s": str(SCHEMA_VERSION),
            "at": "2026-12-05T08:00:00+00:00",
            "report": json.dumps({"seconds": 612.5}),
        }
    }
    with TestClient(main.app) as c:
        main.app.state.tt = _tripletrail(built)
        half = c.get("/readyz")
        main.app.state.tt = _tripletrail(built | {"uat": {"v": "v2", "s": "1"}})
        ready = c.get("/readyz")
        main.app.state.tt = _tripletrail(built, up=False)
        down = c.get("/readyz")
        main.app.state.networks_read = 0.0
        main.app.state.tt = _tripletrail(built)
        metrics = c.get("/metrics").text
    assert half.status_code == 503 and half.json()["networks"][1] == {
        "env": "uat",
        "built": False,
        "data_version": None,
        "schema_version": None,
        "current_schema": False,
        "built_at": None,
        "build_seconds": None,
        "up_to_date": None,
        "last_rejected": None,
    }
    assert ready.status_code == 200 and ready.json()["status"] == "ready"
    prod, uat = ready.json()["networks"]
    assert (prod["data_version"], prod["current_schema"], prod["build_seconds"]) == ("v1", True, 612.5)
    assert uat["current_schema"] is False  # built by an older planner: a rebuild is due, still ready
    assert down.status_code == 503 and down.json()["tripletrail"] is False
    assert 'rr_network_build_seconds{env="prod"} 612.5' in metrics
    assert 'rr_network_built_timestamp_seconds{env="prod"} 1.7964576e+09' in metrics


def test_fresh_readiness_waits_for_a_network_built_from_the_current_data(monkeypatch):
    """#299: staging ran its scenarios while net-prod was still the old schema's build."""
    monkeypatch.setenv("RR_ENVS", "prod,uat")
    data = {"prod": "v1", "uat": "v2"}

    async def data_version(tt, atlas_dataset, env):
        return data[env]

    monkeypatch.setattr(main.sync, "data_version", data_version)
    new = {"v": "v1", "s": str(SCHEMA_VERSION)}
    with TestClient(main.app) as c:
        main.app.state.tt = _tripletrail({"prod": new, "uat": {"v": "v2", "s": "1"}})
        old_schema = c.get("/readyz?fresh=true")
        plain = c.get("/readyz")
        main.app.state.tt = _tripletrail({"prod": new, "uat": {"v": "v1", "s": str(SCHEMA_VERSION)}})
        old_data = c.get("/readyz?fresh=true")
        main.app.state.tt = _tripletrail({"prod": new, "uat": {"v": "v2", "s": str(SCHEMA_VERSION)}})
        current = c.get("/readyz?fresh=true")
    assert old_schema.status_code == 503
    assert [n["up_to_date"] for n in old_schema.json()["networks"]] == [True, False]
    assert plain.status_code == 200 and plain.json()["networks"][1]["up_to_date"] is None
    assert old_data.status_code == 503 and old_data.json()["networks"][1]["up_to_date"] is False
    assert current.status_code == 200 and current.json()["status"] == "ready"


async def test_tripletrail_requests_are_timed():
    tt = _tripletrail({})
    before = ops.TT_SECONDS.labels("query", "ok")._sum.get()
    await tt.select("prod", "SELECT * {}")
    assert ops.TT_SECONDS.labels("query", "ok")._sum.get() > before


def test_ready_shows_the_last_rejected_build_and_the_rejected_metric(monkeypatch):
    """#431: a rejected build keeps the network in use, so /readyz stays ready and names it."""
    monkeypatch.setenv("RR_ENVS", "prod")
    built = {"prod": {"v": "v1", "s": str(SCHEMA_VERSION), "at": "2026-12-05T08:00:00+00:00"}}
    report = {"data_version": "v2", "schema_version": SCHEMA_VERSION, "started_at": "2026-12-05T09:00:00+00:00"}
    rejected = {"prod": {"report": json.dumps(report | {"rejected": ["graph g is gone"]})}}
    older = {"prod": {"report": json.dumps(report | {"started_at": "2026-12-04T09:00:00+00:00"})}}
    with TestClient(main.app) as c:
        main.app.state.tt = _tripletrail(built, rejected=rejected)
        now = c.get("/readyz")
        main.app.state.networks_read = 0.0
        metrics = c.get("/metrics").text
        main.app.state.tt = _tripletrail(built, rejected=older)
        before = c.get("/readyz")
    assert now.status_code == 200
    assert now.json()["networks"][0]["last_rejected"] == {
        "data_version": "v2",
        "schema_version": SCHEMA_VERSION,
        "started_at": "2026-12-05T09:00:00+00:00",
        "reasons": ["graph g is gone"],
        "latest": True,
    }
    assert 'rr_network_build_rejected{env="prod"} 1.0' in metrics
    assert before.json()["networks"][0]["last_rejected"]["latest"] is False  # a later build was accepted
