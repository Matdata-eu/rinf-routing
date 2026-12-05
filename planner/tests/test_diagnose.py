"""Diagnosis (issue #63): where and why the network is cut, stopgap until tripletrail#945."""

from rinf_routing.engine.stopgap import diagnoser as dg
from rinf_routing.engine.tt_router import geometry
from rinf_routing.journeys import search
from rinf_routing.models import Finding, JourneyOptions, RuleCategory, RuleResult

OP = "http://example.org/op-"


def finding(key: str, result=RuleResult.FAIL, category=RuleCategory.TECHNICAL, derogable=False) -> Finding:
    return Finding(
        rule=f"http://example.org/rule#{key}",
        key=key,
        result=result,
        category=category,
        derogable=derogable,
        message=f"The {key} does not fit.",
    )


def test_the_accepted_tier_follows_the_options():
    assert search.accepted_tier(JourneyOptions(accept_missing_data=False)) == 1
    assert search.accepted_tier(JourneyOptions()) == 2
    assert search.accepted_tier(JourneyOptions(accept_operational=True)) == 3
    assert search.accepted_tier(JourneyOptions(accept_exceptional_transport=True)) == 4


def test_reach_blocks_filter_only_with_a_vehicle():
    q = dg.reach([OP + "A#dep", OP + "A"], "urn:net", "urn:rr:profile:1", "urn:rules", True, "f")
    assert 'pgr:start_vid "http://example.org/op-A#dep" ; pgr:start_vid "http://example.org/op-A"' in q
    assert "pgr:vehicle <urn:rr:profile:1> ; pgr:rules <urn:rules>" in q and "pgr:node ?f" in q
    assert "pgr:directed true" in q
    bare = dg.reach([OP + "B"], "urn:net", None, None, False, "d")
    assert "pgr:vehicle" not in bare and "pgr:directed false" in bare


def test_queries_take_the_dated_network_and_both_directions():
    q = dg.between_query("{F}", "{D}", "2026-12-05")
    assert "rr:source ?d ; rr:target ?f ; rr:reverseCost ?rc" in q
    assert '"2026-12-05"^^<http://www.w3.org/2001/XMLSchema#date>' in q
    assert "MINUS { {D2} }" in dg.leaving_query("{F}", "{D2}", "2026-12-05")


def test_a_finding_blocks_when_the_tier_leaves_its_level_out():
    unknown, operational = finding("g", RuleResult.UNKNOWN), finding("len", category=RuleCategory.OPERATIONAL)
    derogable, hard = finding("gp", derogable=True), finding("gauge")
    fs = [unknown, operational, derogable, hard, finding("x", RuleResult.NOT_CHECKED), finding("y", RuleResult.PASS)]
    assert dg.blocking(fs, 1) == [unknown, operational, derogable, hard]
    assert dg.blocking(fs, 2) == [operational, derogable, hard]
    assert dg.blocking(fs, 3) == [derogable, hard]
    assert dg.blocking(fs, 4) == [hard]


def test_cuts_group_by_rule_with_the_origin_side_points():
    rows = [
        {"e": "e1", "f": OP + "U2", "d": OP + "U3", "track": "t1", "geom": "LINESTRING(1 1, 2 2)"},
        {"e": "e2", "f": OP + "U4", "d": OP + "U3", "track": "t2", "geom": "LINESTRING(5 5, 6 6)"},
        {
            "e": "e3",
            "f": "http://example.org/ne-9#fwd",
            "d": "http://example.org/ne-8#fwd",
            "track": "t3",
            "ops": OP + "V",
        },
        {"e": "e4", "f": OP + "Z", "d": OP + "Q"},  # no track: the edge id is the element, no findings
    ]
    gauge, length = finding("gauge"), finding("length", category=RuleCategory.OPERATIONAL)
    findings = {"t1": {"t1": [gauge, length]}, "t2": {"t2": [gauge]}, "t3": {"t3": [length]}}
    groups = dg.group_cuts(rows, findings, 2)
    assert [(g["finding"].key, g["edges"], g["places"], g["elements"]) for g in groups] == [
        ("gauge", 2, [OP + "U2", OP + "U4"], ["t1", "t2"]),
        ("length", 2, [OP + "U2", OP + "V"], ["t1", "t3"]),
    ]
    assert geometry(groups[0]["geoms"]) == {
        "type": "MultiLineString",
        "coordinates": [[[1, 1], [2, 2]], [[5, 5], [6, 6]]],
    }
    assert geometry(groups[1]["geoms"]) == {"type": "LineString", "coordinates": [[1, 1], [2, 2]]}  # e3 has no line


def test_an_area_is_the_hull_of_the_reach_tree():
    """#173: the reach block names each vertex's tree edge, joined to its line by rr:edgeId."""
    part = dg.reach([OP + "A"], "urn:net", None, None, True, "n", edge="x")
    assert "pgr:node ?n ; pgr:edge ?x ." in part
    q = dg.area_query(part)
    assert "geof:aggConcaveHull(?p)" in q and "st:ST_SimplifyPreserveTopology" in q
    assert "?e rr:edgeId ?x ; rr:geom ?g" in q and "PREFIX pgr:" in q
    assert "SELECT DISTINCT ?p" in q and "st:ST_SnapToGrid" in q  # hull over grid cells, not every point


def test_area_coordinates_are_rounded():
    poly = {"type": "Polygon", "coordinates": [[[3.1500000000000004, 55.85], [3, 56.150000000000006], [3.15, 55.85]]]}
    assert dg.rounded(poly)["coordinates"] == [[[3.15, 55.85], [3, 56.15], [3.15, 55.85]]]


def test_endpoint_diagnoses_at_the_accepted_tier(monkeypatch):
    from fastapi.testclient import TestClient
    from test_search import FakeSnapper, request

    from rinf_routing import main
    from rinf_routing.models import Diagnosis, DiagnosisKind

    seen = {}

    class Fake:
        async def diagnose(self, env, stops, train, tier, date, avoid=None):
            seen.update(stops=[s.place_iri for s in stops], tier=tier, train=train.id)
            return Diagnosis(kind=DiagnosisKind.CONNECTED, tier=tier, message="ok")

    monkeypatch.setattr(main, "_diagnoser", lambda: (FakeSnapper(), Fake()))
    body = request(accept_operational=True).model_dump(mode="json")
    with TestClient(main.app) as c:
        r = c.post("/api/journeys/diagnose", json=body)
    assert r.status_code == 200 and r.json()["kind"] == "connected" and "total" in r.json()["timings_ms"]
    assert seen == {"stops": [OP + "A", OP + "F"], "tier": 3, "train": "t"}


def test_endpoint_a_train_value_a_rule_cannot_take_is_422(monkeypatch):
    """#149 review: the diagnoser runs the Reporter, so TrainValueError is the request's fault."""
    from fastapi.testclient import TestClient
    from test_search import FakeSnapper, request

    from rinf_routing import main
    from rinf_routing.engine.stopgap.reporter import TrainValueError

    class Fake:
        async def diagnose(self, env, stops, train, tier, date, avoid=None):
            raise TrainValueError("a braking deceleration of 0")

    monkeypatch.setattr(main, "_diagnoser", lambda: (FakeSnapper(), Fake()))
    with TestClient(main.app) as c:
        r = c.post("/api/journeys/diagnose", json=request().model_dump(mode="json"))
    assert r.status_code == 422 and "deceleration" in r.json()["detail"]


async def test_a_failing_area_query_leaves_the_outline_out_not_the_cuts(monkeypatch):
    """#219 review: the outlines are a nice-to-have; an error or a timeout must not lose the cuts."""
    import httpx
    from test_search import FakeReporter, FakeSnapper, request

    from rinf_routing.models import DiagnosisKind, PlaceRef
    from rinf_routing.network import build, places
    from rinf_routing.tripletrail import TripleTrailError

    class FakeTT:
        def __init__(self, error):
            self.error, self.areas = error, 0

        async def select(self, ds, q, timeout=None):
            if "aggConcaveHull" in q:
                self.areas += 1
                assert timeout == dg.AREA_TIMEOUT_S
                raise self.error
            return [
                {"e": "e1", "f": OP + "B", "d": OP + "F", "track": OP + "track-B-F", "geom": "LINESTRING(1 1, 2 2)"}
            ]

    class Router:
        async def routes(self, env, a, b, via, train, tier, k, date, avoid=None):
            return ["a route"] if tier == 5 else []

        async def vehicle(self, env, train, tier):
            return "urn:rr:profile:1"

    async def network_for(tt, env, day):
        return "urn:net"

    async def details(tt, env, op):
        return None

    monkeypatch.setattr(build, "network_for", network_for)
    monkeypatch.setattr(places, "details", details)
    snapper, req = FakeSnapper(), request()
    stops = [await snapper.snap("prod", PlaceRef(iri=OP + x)) for x in ("A", "F")]
    for error in (TripleTrailError("500: hull failed", 500), httpx.ReadTimeout("slow")):
        tt = FakeTT(error)
        d = await dg.StopgapDiagnoser(tt, Router(), FakeReporter()).diagnose("prod", stops, req.trains[0], 2, None)
        assert d.kind is DiagnosisKind.CUT_BY_RULE and d.cuts[0].key == "wheelSetGauge"
        assert d.cuts[0].geometry == {"type": "LineString", "coordinates": [[1, 1], [2, 2]]}
        assert d.origin_area is None and d.destination_area is None
        assert tt.areas == 2 and d.timings_ms["areas_failed"] == 2


async def test_a_gauge_cut_says_when_no_facility_could_bridge_it(monkeypatch):
    """#307 (FX-20): with alternatives and transloading allowed, a gauge break at a place
    without a transloading or gauge change facility says so."""
    from rinf_routing.models import Diagnosis, DiagnosisKind, Place

    listed = [{"place": {"iri": "urn:op:far"}, "kinds": ["transloading"]}]

    async def fake_listed(tt, env):
        return listed

    monkeypatch.setattr(search.facilities, "listed", fake_listed)

    def req(**options):
        from types import SimpleNamespace

        return SimpleNamespace(env="prod", trains=["a", "b"], options=JourneyOptions.model_validate(options))

    def cut():
        return Diagnosis(
            kind=DiagnosisKind.CUT_BY_RULE,
            tier=2,
            rule="wheelSetGauge",
            message="The gauge differs (at Oscar).",
            frontier=[Place(iri="urn:op:o", label="Oscar")],
        )

    d = cut()
    await search._missing_facility(None, req(allow_transloading=True, max_handovers=1), d)
    assert d.message.endswith(
        "No transloading or gauge change facility is listed at Oscar, so the trains cannot hand over there."
    )
    d = cut()
    await search._missing_facility(None, req(allow_transloading=False), d)
    assert d.message == "The gauge differs (at Oscar)."
    listed.append({"place": {"iri": "urn:op:o"}, "kinds": ["gauge_change"]})
    d = cut()
    await search._missing_facility(None, req(allow_transloading=True, max_handovers=1), d)
    assert d.message == "The gauge differs (at Oscar)."
