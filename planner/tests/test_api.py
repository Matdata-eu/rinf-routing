from fastapi.testclient import TestClient

from rinf_routing.main import app


def test_meta_and_openapi():
    with TestClient(app) as c:
        assert c.get("/api/meta").status_code == 200
        spec = c.get("/api/openapi.json").json()
        schemas = spec["components"]["schemas"]
        assert {"Plan", "JourneyRequest", "JourneyResponse", "Finding"} <= set(schemas)
        assert "/api/journeys" in spec["paths"]


def test_health_degraded_without_tripletrail():
    with TestClient(app) as c:
        body = c.get("/api/health").json()
        assert body["status"] in ("ok", "degraded")


async def test_tripletrail_urls():
    import httpx

    from rinf_routing.config import Settings
    from rinf_routing.tripletrail import TripleTrail

    seen: list[tuple[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.method, str(request.url)))
        if request.url.path.endswith("/query"):
            return httpx.Response(200, json={"results": {"bindings": [{"x": {"value": "1"}}]}})
        return httpx.Response(200 if request.url.path.endswith("/ready") else 204)

    for base in ("http://tt:7878", "http://tt:7878/"):
        seen.clear()
        tt = TripleTrail(Settings(tripletrail_url=base), httpx.AsyncClient(transport=httpx.MockTransport(handler)))
        assert await tt.select("prod", "SELECT * {}") == [{"x": "1"}]
        await tt.update("routing", "INSERT DATA {}")
        await tt.update("net-prod", "MOVE <urn:a> TO DEFAULT", timeout=900)
        assert await tt.healthy()
        # every call asks TripleTrail for its own timeout: the planner's 30 s, or a build's 900 (#340)
        assert seen == [
            ("POST", "http://tt:7878/prod/query?timeout=30"),
            ("POST", "http://tt:7878/routing/update?timeout=30"),
            ("POST", "http://tt:7878/net-prod/update?timeout=900"),
            ("GET", "http://tt:7878/$/ready"),
        ]


def test_meta_gives_describe_url_per_environment(monkeypatch):
    monkeypatch.setenv("RR_ENVS", "prod,uat")
    monkeypatch.setenv("RR_DESCRIBE_URL_PROD", "https://describe.example.org/prod")
    monkeypatch.setenv("RR_DESCRIBE_URL_UAT", " ")
    with TestClient(app) as c:
        envs = {e["id"]: e for e in c.get("/api/meta").json()["environments"]}
    assert envs["prod"]["describe_url"] == "https://describe.example.org/prod"
    assert envs["uat"]["describe_url"] is None


def test_meta_gives_routebook_url(monkeypatch):
    monkeypatch.setenv("RR_ENVS", "prod,uat")
    monkeypatch.setenv("RR_ROUTEBOOK_URL", "https://routebook.example.org/")
    monkeypatch.setenv("RR_ROUTEBOOK_URL_UAT", "javascript:alert(1)")
    with TestClient(app) as c:
        envs = {e["id"]: e for e in c.get("/api/meta").json()["environments"]}
    assert envs["prod"]["routebook_url"] == "https://routebook.example.org/"
    assert envs["uat"]["routebook_url"] is None  # only http(s) reaches an href
    monkeypatch.delenv("RR_ROUTEBOOK_URL")
    monkeypatch.delenv("RR_ROUTEBOOK_URL_UAT")
    with TestClient(app) as c:
        assert all(e["routebook_url"] is None for e in c.get("/api/meta").json()["environments"])
