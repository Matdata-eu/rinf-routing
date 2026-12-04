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


def test_tripletrail_urls_tolerate_slashes():
    from rinf_routing.config import Settings
    from rinf_routing.tripletrail import TripleTrail

    tt = TripleTrail(Settings(tripletrail_url="http://tt:7878/", tripletrail_base_path="/tt/"))
    assert tt._url("prod", "/query") == "http://tt:7878/tt/prod/query"
    assert tt._base() + "/health" == "http://tt:7878/tt/health"
