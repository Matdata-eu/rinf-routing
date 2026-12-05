"""Limits and abuse protection (#289)."""

import asyncio

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from test_ops import _fake_app, _journey_body

from rinf_routing import limits, main
from rinf_routing.config import Settings
from rinf_routing.tripletrail import TripleTrail


def test_a_body_over_the_limit_is_refused_before_it_is_read(monkeypatch):
    monkeypatch.setenv("RR_MAX_BODY_BYTES", "2000")
    _fake_app(monkeypatch)
    big = b'{"x": "' + b"a" * 3000 + b'"}'

    def chunked():
        yield big[:1500]
        yield big[1500:]

    with TestClient(main.app) as c:
        declared = c.post("/api/journeys", content=big, headers={"content-type": "application/json"})
        streamed = c.post("/api/journeys", content=chunked(), headers={"content-type": "application/json"})
        small = c.post("/api/journeys", json=_journey_body())
        cover = c.post("/api/drivers/cover", content=big, headers={"content-type": "application/json"})
    assert declared.status_code == 413 and streamed.status_code == 413
    assert small.status_code == 200, small.text
    assert cover.status_code == 422  # a cover carries a whole plan: its own, larger limit


@pytest.mark.parametrize(
    "change",
    [
        lambda b: b | {"via": [{"iri": f"http://example.org/op-{i}"} for i in range(11)]},
        lambda b: b | {"avoid": [{"iri": f"http://example.org/op-{i}"} for i in range(51)]},
        lambda b: b | {"trains": b["trains"] * 5},  # 10 trains
        lambda b: b | {"origin": {"lon": 200, "lat": 50}},
        lambda b: b | {"origin": {"iri": "http://example.org/" + "x" * 2000}},
        lambda b: b | {"trains": [b["trains"][0] | {"label": "x" * 201}]},
        lambda b: (
            b
            | {
                "trains": [
                    b["trains"][0]
                    | {"vehicles": [b["trains"][0]["vehicles"][0] | {"values": {str(i): 1 for i in range(301)}}]}
                ]
            }
        ),
        lambda b: (
            b
            | {
                "trains": [
                    b["trains"][0] | {"vehicles": [b["trains"][0]["vehicles"][0] | {"values": {"k": ["a"] * 101}}]}
                ]
            }
        ),
        lambda b: b | {"trains": [b["trains"][0] | {"groups": b["trains"][0]["groups"] * 101}]},
    ],
)
def test_requests_past_a_bound_are_refused(monkeypatch, change):
    _fake_app(monkeypatch)
    with TestClient(main.app) as c:
        assert c.post("/api/journeys", json=change(_journey_body())).status_code == 422


def test_the_network_view_takes_a_real_bbox():
    with TestClient(main.app) as c:
        for bbox in ([5, 50, 4, 51], [5, 51, 6, 50], [-181, 50, 6, 51], [5, 50, 6, 91]):
            assert c.post("/api/network/levels", json={"bbox": bbox}).status_code == 422


def test_rate_limit_is_off_by_default_and_answers_429_with_retry_after(monkeypatch):
    with TestClient(main.app) as c:
        assert all(c.get("/api/health").status_code == 200 for _ in range(30))
    monkeypatch.setenv("RR_RATE_LIMIT_PER_MIN", "6")
    monkeypatch.setenv("RR_RATE_LIMIT_BURST", "2")
    with TestClient(main.app) as c:
        codes = [c.get("/api/health").status_code for _ in range(3)]
        refused = c.get("/api/health")
        probe = c.get("/healthz")  # probes and metrics are outside /api/
    assert codes[:2] == [200, 200] and 429 in (codes[2], refused.status_code)
    assert refused.status_code == 429 and refused.headers["Retry-After"] == "10"
    assert refused.json() == {"detail": "too many requests", "reason": "rate_limited"}
    assert probe.status_code == 200


def test_buckets_refill_and_forget_old_clients():
    b = limits.Buckets(per_minute=60, burst=2, clients=2)
    assert [b.take("a", 0.0), b.take("a", 0.0)] == [0, 0]
    assert b.take("a", 0.0) == pytest.approx(1.0)
    assert b.take("a", 1.0) == 0  # one token back after a second
    b.take("b", 1.0)
    b.take("c", 1.0)
    assert "a" not in b.buckets


async def test_heavy_requests_wait_for_a_slot_then_get_503():
    gate = limits.Heavy(slots=1, wait_s=0.05)
    await gate.acquire()
    with pytest.raises(HTTPException) as e:
        await gate.acquire()
    assert e.value.status_code == 503 and e.value.headers == {"Retry-After": "1"}
    assert e.value.reason == "busy"  # answered as {"detail", "reason"} (#411)
    gate.release()
    await asyncio.wait_for(gate.acquire(), 1)


def test_heavy_endpoints_hold_a_slot():
    heavy = {
        r.path for r in main.app.routes if any(d.dependency is limits.heavy for d in getattr(r, "dependencies", []))
    }
    assert heavy == {
        "/api/journeys",
        "/api/journeys/compare",
        "/api/journeys/diagnose",
        "/api/network/levels",
        "/api/network/edge",
        "/api/drivers/cover",
    }


def test_tripletrail_calls_have_timeouts_and_a_connection_cap(monkeypatch):
    monkeypatch.setenv("RR_TIMEOUT_S", "12")
    monkeypatch.setenv("RR_TRIPLETRAIL_MAX_CONNECTIONS", "7")
    client = TripleTrail(Settings())._client
    assert client.timeout.read == 12 and client.timeout.connect == 5
    assert client._transport._pool._max_connections == 7


def test_rate_limit_buckets_follow_the_forwarded_client_address(monkeypatch):
    """#289 review: behind nginx each client gets its own bucket, from the address nginx appends
    to X-Forwarded-For; an address the client puts first does not choose the bucket."""
    from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

    monkeypatch.setenv("RR_RATE_LIMIT_PER_MIN", "6")
    monkeypatch.setenv("RR_RATE_LIMIT_BURST", "1")
    behind_nginx = ProxyHeadersMiddleware(main.app, trusted_hosts="testclient")  # TestClient's address
    with TestClient(main.app), TestClient(behind_nginx) as c:

        def get(xff: str) -> int:
            return c.get("/api/health", headers={"X-Forwarded-For": xff}).status_code

        assert [get("198.51.100.1"), get("198.51.100.2")] == [200, 200]
        assert get("198.51.100.1") == 429
        assert get("203.0.113.9, 198.51.100.2") == 429  # spoofed first entry: still client .2
        assert get("198.51.100.3") == 200
