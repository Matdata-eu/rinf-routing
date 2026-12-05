import re
from pathlib import Path

from rinf_routing.config import Settings

ROOT = Path(__file__).resolve().parents[2]


def test_envs_tolerate_spaces_and_case(monkeypatch):
    monkeypatch.setenv("RR_ENVS", "prod, UAT ,")
    assert Settings().environments == ("prod", "uat")


def test_compose_pins_the_atlas_worker():
    # A `latest` cached from Atlas 1.x waits forever for Postgres ("db"); pin a release instead.
    compose = (ROOT / "docker-compose.yml").read_text()
    image = re.search(r"image: (ghcr.io/matdata-eu/rinf-atlas-worker:\S+)", compose).group(1)
    assert image.endswith(":-2.1.0}") or re.search(r":-\d+\.\d+\.\d+}$", image), image
