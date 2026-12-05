"""Load test of the planner on PROD data (#323): the mix one demo user makes.

Run by tests/load/run.sh at 1, 5, 10 and 25 users, against a planner whose PROD network is
built (GET /readyz?fresh=true). Every user waits 1 to 3 s between requests (think time). The mix,
by weight:

- place search (GET /api/places), 6
- a network view tile with a train's levels (POST /api/network/levels), 3
- one train, Oslo S to Bergen (electric or diesel) or Antwerp to Milan (POST /api/journeys), 4
- compare three trains, Oslo S to Bergen (POST /api/journeys/compare), 1
- the staged grain train, Hrubieszów to Koper with transloading (POST /api/journeys), 1

The journeys reuse the trains of tests/acceptance/trains.yaml and its adapter, so they are the
requests the real-data scenarios send. Place names are resolved once, at the start.
"""

from __future__ import annotations

import logging
import random
import sys
from pathlib import Path

import yaml
from locust import HttpUser, between, events, task

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "acceptance"))
from adapter import to_request, train  # noqa: E402

TRAINS = yaml.safe_load((Path(__file__).resolve().parents[1] / "acceptance" / "trains.yaml").read_text())["rinf"]
PLACES = ["Oslo S", "Bergen", "Antwerpen-Noord", "Milano Smistamento", "Hrubieszów", "Koper"]
SEARCHES = ["Oslo", "Berg", "Antw", "Milano", "Drammen", "Basel", "Hamburg", "Koper", "Wien", "Lyon", "Gent", "Brennero"]
# [west, south, east, north]: a city-sized view, as the map asks for at zoom 10 to 11
TILES = [[10.5, 59.8, 10.9, 60.0], [4.2, 51.1, 4.6, 51.3], [8.4, 45.3, 9.4, 45.6], [5.2, 60.3, 5.5, 60.45]]
IRIS: dict[str, str] = {}
BODIES: dict[str, dict] = {}


SETUP_FAILED = 3  # run.sh stops on this exit code: no stage can run without the places


@events.test_start.add_listener
def resolve_places(environment, **_):
    """Turn the place names into IRIs once, with the planner's own search (as the scenarios do).
    If that fails, stop the run with SETUP_FAILED instead of sending requests without bodies."""
    try:
        _resolve(environment.host)
    except Exception as e:  # noqa: BLE001 - any failure here makes the stage meaningless
        logging.error("load test setup failed: %s", e)
        environment.process_exit_code = SETUP_FAILED
        if environment.runner is not None:
            environment.runner.quit()


def _resolve(host: str) -> None:
    import httpx

    with httpx.Client(base_url=host, timeout=60) as c:
        for name in PLACES:
            hits = c.get("/api/places", params={"q": name, "env": "prod"}).raise_for_status().json()
            if not hits:
                raise LookupError(f"no place called {name!r} on PROD")
            exact = [h for h in hits if h.get("label", "").casefold() == name.casefold()]
            IRIS[name] = (exact or hits)[0]["iri"]
    resolve = IRIS.__getitem__
    req = lambda **kw: to_request(kw, TRAINS, "rinf-prod", resolve)  # noqa: E731
    BODIES["oslo-bergen-electric"] = req(origin="Oslo S", destination="Bergen", train="emu-norway-15kv")
    BODIES["oslo-bergen-diesel"] = req(origin="Oslo S", destination="Bergen", train="diesel-norway")
    BODIES["antwerp-milan"] = req(origin="Antwerpen-Noord", destination="Milano Smistamento", train="freight-multisystem-600")
    BODIES["compare-3"] = req(
        origin="Oslo S", destination="Bergen", mode="matrix",
        trains=["emu-norway-15kv", "diesel-norway", "freight-multisystem-600"],
    )
    BODIES["staged-grain"] = req(
        origin="Hrubieszów", destination="Koper", train="grain-ua-m62", alternatives=["grain-eu-1435"],
        options={"allowTransloading": True, "maxHandovers": 1},
    )


class Planner(HttpUser):
    wait_time = between(1, 3)

    @task(6)
    def places(self):
        self.client.get("/api/places", params={"q": random.choice(SEARCHES), "env": "prod"}, name="places")

    @task(3)
    def tile(self):
        body = {"env": "prod", "bbox": random.choice(TILES), "train": train("emu-norway-15kv", TRAINS, "rinf-prod")}
        self.client.post("/api/network/levels", json=body, name="network levels")

    @task(4)
    def journey(self):
        key = random.choice(["oslo-bergen-electric", "oslo-bergen-diesel", "antwerp-milan"])
        self.client.post("/api/journeys", json=BODIES[key], name=f"journey {key}")

    @task(1)
    def compare(self):
        self.client.post("/api/journeys/compare", json=BODIES["compare-3"], name="compare 3 trains")

    @task(1)
    def staged(self):
        self.client.post("/api/journeys", json=BODIES["staged-grain"], name="staged grain train")
