"""The web's fixture responses must stay valid against the contract (ADR 0008)."""

import json
from pathlib import Path

import pytest

from rinf_routing.models import JourneyResponse

FIXTURES = sorted((Path(__file__).parents[2] / "web" / "src" / "api" / "fixtures").glob("journey-*.json"))


@pytest.mark.parametrize("path", FIXTURES, ids=lambda p: p.name)
def test_fixture_is_valid(path):
    JourneyResponse.model_validate(json.loads(path.read_text()))
