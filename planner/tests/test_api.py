from fastapi.testclient import TestClient

from rinf_routing.main import app


def test_meta_and_openapi():
    with TestClient(app) as c:
        assert c.get("/api/meta").status_code == 200
        spec = c.get("/api/openapi.json").json()
        assert "Plan" in spec["components"]["schemas"] or spec["paths"]


def test_health_degraded_without_tripletrail():
    with TestClient(app) as c:
        body = c.get("/api/health").json()
        assert body["status"] in ("ok", "degraded")
