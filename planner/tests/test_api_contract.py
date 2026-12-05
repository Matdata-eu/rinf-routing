"""The API contract (#404): its version, and a stability level for every endpoint."""

from rinf_routing import api
from rinf_routing.main import app
from rinf_routing.models import Meta


def test_every_path_has_a_stability_level():
    """A new endpoint must be classed in api.STABILITY: stable, experimental or internal."""
    paths = set(app.openapi()["paths"])
    assert paths == set(api.STABILITY), (paths - set(api.STABILITY), set(api.STABILITY) - paths)


def test_the_document_carries_the_contract_version_and_levels():
    doc = app.openapi()
    assert doc["info"]["version"] == api.API_VERSION
    assert doc["paths"]["/api/journeys"]["post"]["x-stability-level"] == "stable"
    assert "x-internal" not in doc["paths"]["/api/journeys"]["post"]
    assert doc["paths"]["/api/journeys/diagnose"]["post"]["x-stability-level"] == "alpha"
    assert doc["paths"]["/api/eratv/types"]["get"]["x-stability-level"] == "draft"
    assert doc["paths"]["/api/eratv/types"]["get"]["x-internal"] is True


def test_meta_reports_the_api_version():
    assert "api_version" in Meta.model_fields
    assert Meta(version="1", api_version=api.API_VERSION, environments=[], rules=[]).api_version == "1.0.0"
