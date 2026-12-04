"""Read the scenario and train files."""
from __future__ import annotations

from functools import cache
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent


@cache
def load_trains() -> dict:
    return yaml.safe_load((HERE / "trains.yaml").read_text())


def load_scenarios() -> list[dict]:
    out = []
    for p in sorted((HERE / "scenarios").glob("*/*.yaml")):
        s = yaml.safe_load(p.read_text())
        s["_file"] = str(p.relative_to(HERE))
        s.setdefault("data", "fixture" if p.parent.name == "fixture" else "rinf-prod")
        out.append(s)
    return out
